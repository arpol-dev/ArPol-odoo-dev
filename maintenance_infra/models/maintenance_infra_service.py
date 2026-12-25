from odoo import api, fields, models

SERVICE_STATES = [("ok", "OK"), ("warning", "Warning"), ("error", "Error")]
SERVICE_KINDS = [("systemd", "Service"), ("docker", "Container")]
# systemd ActiveState values that are not an error yet
SYSTEMD_WARNING = ("activating", "reloading", "deactivating")
# docker State values that are not an error yet
DOCKER_WARNING = ("created", "paused")


class MaintenanceInfraService(models.Model):
    _name = "maintenance.infra.service"
    _description = "Server Service State"
    _order = "equipment_id, kind, name"

    equipment_id = fields.Many2one(
        "maintenance.equipment", string="Server", required=True, ondelete="cascade", index=True
    )
    name = fields.Char(required=True)
    kind = fields.Selection(SERVICE_KINDS, required=True, default="systemd")
    raw_state = fields.Char(string="Reported State", readonly=True)
    state = fields.Selection(SERVICE_STATES, readonly=True, required=True, default="ok")
    detail = fields.Char(readonly=True)
    last_check = fields.Datetime(readonly=True)

    _sql_constraints = [
        ("equipment_kind_name_uniq", "unique(equipment_id, kind, name)",
         "This service is already reported for this server."),
    ]

    @api.model
    def service_state(self, kind, raw_state):
        """State shown for what the script reported (systemd ActiveState, docker State)."""
        raw_state = (raw_state or "").strip().lower()
        if kind == "docker":
            if raw_state == "running":
                return "ok"
            return "warning" if raw_state in DOCKER_WARNING else "error"
        if raw_state == "active":
            return "ok"
        return "warning" if raw_state in SYSTEMD_WARNING else "error"
