import hashlib
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

DEFAULT_SILENCE_HOURS = 5
SILENCE_PARAM = "maintenance_infra.silence_hours"
ALERT_USER_PARAM = "maintenance_infra.alert_user_id"
SUMMARY_SILENT = "[infra] Server no longer reports"
SUMMARY_SERVICE = "[infra] Service in error: %s"


class MaintenanceEquipment(models.Model):
    _inherit = "maintenance.equipment"

    infra_token_hash = fields.Char(
        string="Push Token (hash)", index=True, copy=False,
        groups="maintenance.group_equipment_manager",
    )
    infra_token_hint = fields.Char(string="Push Token", readonly=True, copy=False)
    infra_token_date = fields.Datetime(string="Push Token Created", readonly=True, copy=False)
    infra_last_push = fields.Datetime(string="Last Push", readonly=True, copy=False)
    infra_push_state = fields.Selection(
        [("none", "No Push Token"), ("never", "Never Pushed"),
         ("late", "Silent"), ("ok", "Up To Date")],
        compute="_compute_infra_push_state", string="Push Status",
    )
    infra_service_ids = fields.One2many(
        "maintenance.infra.service", "equipment_id", string="Services"
    )
    infra_service_error_count = fields.Integer(
        compute="_compute_infra_service_error_count", string="Services in Error"
    )

    @api.model
    def _infra_silence_delay(self):
        """Delay without a push after which a server is reported silent (parameter
        maintenance_infra.silence_hours, 5 hours by default)."""
        value = self.env["ir.config_parameter"].sudo().get_param(SILENCE_PARAM)
        try:
            hours = float(value)
        except (TypeError, ValueError):
            hours = 0
        return timedelta(hours=hours if hours > 0 else DEFAULT_SILENCE_HOURS)

    @api.depends("infra_token_hash", "infra_last_push")
    def _compute_infra_push_state(self):
        now = fields.Datetime.now()
        silence = self._infra_silence_delay()
        for equipment in self:
            if not equipment.infra_token_hash:
                equipment.infra_push_state = "none"
            elif not equipment.infra_last_push:
                equipment.infra_push_state = "never"
            elif now - equipment.infra_last_push > silence:
                equipment.infra_push_state = "late"
            else:
                equipment.infra_push_state = "ok"

    @api.depends("infra_service_ids.state")
    def _compute_infra_service_error_count(self):
        for equipment in self:
            equipment.infra_service_error_count = len(
                equipment.infra_service_ids.filtered(lambda s: s.state == "error")
            )

    @api.model
    def _hash_infra_token(self, token):
        return hashlib.sha256(token.encode()).hexdigest()

    @api.model
    def find_by_infra_token(self, token):
        """Server enrolled with this push token, or an empty recordset."""
        if not token:
            return self.browse()
        return self.sudo().search([("infra_token_hash", "=", self._hash_infra_token(token))], limit=1)

    def action_generate_push_token(self):
        self.ensure_one()
        if not self.env.user.has_group("maintenance.group_equipment_manager"):
            raise UserError(_("Only equipment managers can create a push token."))
        if not self.discovery_key:
            raise UserError(_("Import the server with the discovery file before creating a token."))
        token = secrets.token_urlsafe(32)
        self.write({
            "infra_token_hash": self._hash_infra_token(token),
            "infra_token_hint": token[-4:],
            "infra_token_date": fields.Datetime.now(),
        })
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Push token for %s", self.name),
                "message": _("Copy it now, it will not be shown again: %s", token),
                "type": "warning",
                "sticky": True,
            },
        }

    def action_view_push_logs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Received Pushes"),
            "res_model": "maintenance.infra.push.log",
            "view_mode": "list,form",
            "domain": [("equipment_id", "=", self.id)],
        }

    def _infra_alert_user(self):
        user_id = int(self.env["ir.config_parameter"].sudo().get_param(ALERT_USER_PARAM) or 0)
        return self.env["res.users"].browse(user_id).exists() or self.env.ref("base.user_admin")

    def _infra_open_alerts(self, summary):
        """Open activities of the infrastructure alerts with this summary, on this record."""
        return self.env["mail.activity"].search([
            ("res_model", "=", self._name), ("res_id", "=", self.id), ("summary", "=", summary),
        ])

    def _infra_alert(self, summary, note):
        self.ensure_one()
        if self._infra_open_alerts(summary):
            return
        self.activity_schedule(
            "mail.mail_activity_data_todo", summary=summary, note=note,
            user_id=self._infra_alert_user().id,
        )

    def _infra_resolve_alert(self, summary):
        self.ensure_one()
        alerts = self._infra_open_alerts(summary)
        if alerts:
            alerts.action_feedback(feedback=_("Back to normal."))

    def _infra_check_alerts(self):
        """Alerts for silent servers and services in error. Each condition is raised once and
        closed when it clears."""
        now = fields.Datetime.now()
        silence = self._infra_silence_delay()
        for equipment in self.filtered("infra_token_hash"):
            if equipment.infra_last_push:
                silent = now - equipment.infra_last_push > silence
            else:
                silent = now - (equipment.infra_token_date or now) > silence
            if silent:
                equipment._infra_alert(
                    SUMMARY_SILENT,
                    _("No inventory received since %s. Check the server and its "
                      "arpol-infra-push cron.", equipment.infra_last_push or _("the token creation")),
                )
            else:
                equipment._infra_resolve_alert(SUMMARY_SILENT)
            for service in equipment.infra_service_ids:
                summary = SUMMARY_SERVICE % service.name
                if service.state == "error":
                    equipment._infra_alert(
                        summary, _("%(kind)s %(name)s: %(state)s (%(detail)s)",
                                   kind=service.kind, name=service.name,
                                   state=service.raw_state, detail=service.detail or "-"),
                    )
                else:
                    equipment._infra_resolve_alert(summary)

    @api.model
    def _cron_infra_check(self):
        self.search([("infra_token_hash", "!=", False)])._infra_check_alerts()
