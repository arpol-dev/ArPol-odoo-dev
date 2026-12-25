from datetime import timedelta

from odoo import api, fields, models

DEFAULT_RETENTION_DAYS = 90
RETENTION_PARAM = "maintenance_infra.push_log_retention_days"
RESULTS = [
    ("accepted", "Accepted"),
    ("refused", "Refused"),
    ("error", "Error"),
]


class MaintenanceInfraPushLog(models.Model):
    """One record per push received by the endpoint: what came in, and what became of it.

    The token is never stored: the Authorization header is not kept, only the body. The body
    of a request with an unknown token is not kept either (it comes from no enrolled server).
    """

    _name = "maintenance.infra.push.log"
    _description = "Infrastructure Push Received"
    _order = "received_at desc, id desc"

    received_at = fields.Datetime(string="Received", required=True, default=fields.Datetime.now,
                                  readonly=True, index=True)
    equipment_id = fields.Many2one(
        "maintenance.equipment", string="Server", readonly=True, index=True, ondelete="set null",
        help="Server enrolled with the token; empty when the token is unknown.",
    )
    remote_address = fields.Char(string="Source Address", readonly=True)
    http_status = fields.Integer(string="HTTP Status", readonly=True)
    result = fields.Selection(RESULTS, required=True, readonly=True, index=True)
    message = fields.Char(readonly=True)
    payload_json = fields.Text(string="Raw Payload", readonly=True)
    payload_size = fields.Integer(string="Size (bytes)", compute="_compute_payload_size")

    @api.depends("payload_json")
    def _compute_payload_size(self):
        for log in self:
            log.payload_size = len((log.payload_json or "").encode())

    @api.model
    def record(self, equipment, remote_address, raw, http_status, result, message=""):
        """Keep one push. The raw body is kept only for an enrolled server."""
        return self.sudo().create({
            "equipment_id": equipment.id or False,
            "remote_address": (remote_address or "")[:64],
            "http_status": http_status,
            "result": result,
            "message": (message or "")[:500],
            "payload_json": raw if equipment else False,
        })

    @api.model
    def _retention_days(self):
        """Days kept before the purge (parameter maintenance_infra.push_log_retention_days,
        90 by default; an invalid or non-positive value gives the default)."""
        value = self.env["ir.config_parameter"].sudo().get_param(RETENTION_PARAM)
        try:
            days = int(value)
        except (TypeError, ValueError):
            days = 0
        return days if days > 0 else DEFAULT_RETENTION_DAYS

    @api.model
    def _cron_purge(self):
        cutoff = fields.Datetime.now() - timedelta(days=self._retention_days())
        self.sudo().search([("received_at", "<", cutoff)]).unlink()
