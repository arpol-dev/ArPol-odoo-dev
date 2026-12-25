from odoo import api, fields, models


class MaintenanceOdooDatabase(models.Model):
    _inherit = "maintenance.odoo.database"

    customer_id = fields.Many2one(
        "res.partner",
        string="Customer",
        compute="_compute_customer_id",
        store=True,
        readonly=False,
        index=True,
        help="Inherited from the server unless set here: two databases of one server can "
        "belong to different customers. Empty when the customer is not known yet.",
    )

    @api.depends("equipment_id.customer_id")
    def _compute_customer_id(self):
        for database in self:
            database.customer_id = database.equipment_id.customer_id
