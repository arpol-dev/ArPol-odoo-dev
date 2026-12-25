from odoo import fields, models


class HelpdeskTicket(models.Model):
    _inherit = "helpdesk.ticket"

    infra_link_ids = fields.One2many(
        "maintenance.infra.link", "helpdesk_ticket_id", string="Infrastructure"
    )
