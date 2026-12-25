from odoo import fields, models


class ProjectTask(models.Model):
    _inherit = "project.task"

    infra_link_ids = fields.One2many(
        "maintenance.infra.link", "project_task_id", string="Infrastructure"
    )
