from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Elements of the infrastructure a ticket or a task can point to.
TARGET_MODELS = [
    ("maintenance.host", "Host"),
    ("maintenance.equipment", "Equipment"),
    ("maintenance.odoo.database", "Odoo Database"),
    ("maintenance.odoo.module", "Odoo Module"),
    ("docker.image", "Docker Image"),
]


class MaintenanceInfraLink(models.Model):
    _name = "maintenance.infra.link"
    _description = "Infrastructure Link"
    _order = "id"

    helpdesk_ticket_id = fields.Many2one(
        "helpdesk.ticket", ondelete="cascade", index=True
    )
    project_task_id = fields.Many2one("project.task", ondelete="cascade", index=True)
    target = fields.Reference(
        selection="_selection_target", required=True,
        help="The infrastructure element: host, server, Odoo database, Odoo module or Docker image.",
    )
    target_kind = fields.Char(compute="_compute_target_kind", string="Kind")
    customer_id = fields.Many2one(
        "res.partner", string="Customer", compute="_compute_customer_id",
        help="Read from the element: the customer of a server or of a database (a module "
        "takes the customer of its database), or of the server running an image.",
    )

    @api.model
    def _selection_target(self):
        return TARGET_MODELS

    @api.depends("target")
    def _compute_target_kind(self):
        labels = dict(TARGET_MODELS)
        for link in self:
            link.target_kind = labels.get(link.target._name, "") if link.target else ""

    @api.depends("target")
    def _compute_customer_id(self):
        for link in self:
            link.customer_id = link._target_customer()

    def _target_customer(self):
        """Customer of the element: the server it belongs to, or the element itself."""
        self.ensure_one()
        target = self.target
        if not target:
            return self.env["res.partner"]
        if target._name == "maintenance.host":
            return self._host_customer(target)
        if target._name == "maintenance.equipment":
            return target.customer_id
        if target._name == "maintenance.odoo.database":
            return target.customer_id
        if target._name == "maintenance.odoo.module":
            return target.database_id.customer_id
        if target._name == "docker.image":
            return target.container_ids.filtered("customer_id")[:1].customer_id
        return self.env["res.partner"]

    @staticmethod
    def _host_customer(host):
        if host.equipment_id.customer_id:
            return host.equipment_id.customer_id
        return host.software_ids.filtered("customer_id")[:1].customer_id

    @api.constrains("helpdesk_ticket_id", "project_task_id")
    def _check_single_owner(self):
        for link in self:
            if bool(link.helpdesk_ticket_id) == bool(link.project_task_id):
                raise ValidationError(self.env._(
                    "An infrastructure link belongs to one ticket or one task."
                ))

    @api.constrains("target", "helpdesk_ticket_id", "project_task_id")
    def _check_unique_target(self):
        for link in self:
            if not link.target:
                continue
            owner = [("helpdesk_ticket_id", "=", link.helpdesk_ticket_id.id)] if \
                link.helpdesk_ticket_id else [("project_task_id", "=", link.project_task_id.id)]
            duplicates = self.search_count(owner + [
                ("target", "=", f"{link.target._name},{link.target.id}"), ("id", "!=", link.id),
            ])
            if duplicates:
                raise ValidationError(self.env._(
                    "%s is already linked to this record.", link.target.display_name
                ))
