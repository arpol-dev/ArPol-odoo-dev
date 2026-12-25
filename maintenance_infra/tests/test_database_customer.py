from odoo.tests import tagged

from .common import InfraCase


@tagged("post_install", "-at_install")
class TestDatabaseCustomer(InfraCase):

    def setUp(self):
        super().setUp()
        self.database = self.Database.search([("name", "=", "arpol")], limit=1)
        self.container = self.database.equipment_id
        self.other_customer = self.env["res.partner"].create({"name": "Autre client test"})

    def test_database_inherits_server_customer(self):
        self.assertEqual(self.database.customer_id, self.customer)

    def test_two_databases_of_one_server_can_have_two_customers(self):
        second = self.Database.create({"name": "second-base", "equipment_id": self.container.id})
        second.customer_id = self.other_customer
        self.assertEqual(second.customer_id, self.other_customer)
        self.assertEqual(self.database.customer_id, self.customer)

    def test_database_without_customer_is_accepted(self):
        orphan = self.Database.create({
            "name": "lemoineauchanteur.fr", "equipment_id": self.container.id,
        })
        orphan.customer_id = False
        link = self.Link.create({
            "project_task_id": self.env["project.task"].create({"name": "Lien sans client"}).id,
            "target": f"maintenance.odoo.database,{orphan.id}",
        })
        self.assertFalse(link.customer_id)

    def test_link_on_database_uses_database_customer(self):
        second = self.Database.create({"name": "second-base", "equipment_id": self.container.id})
        second.customer_id = self.other_customer
        link = self.Link.create({
            "helpdesk_ticket_id": self.env["helpdesk.ticket"].create({"name": "Ticket base"}).id,
            "target": f"maintenance.odoo.database,{second.id}",
        })
        self.assertEqual(link.customer_id, self.other_customer)
