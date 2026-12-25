from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import InfraCase


@tagged("post_install", "-at_install")
class TestInfraLink(InfraCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ticket = cls.env["helpdesk.ticket"].create({"name": "Test ticket infra"})
        cls.task = cls.env["project.task"].create({"name": "Test task infra"})
        cls.database = cls.env["maintenance.odoo.database"].with_context(active_test=False).search(
            [("equipment_id", "=", cls.server.id)], limit=1
        )
        cls.image = cls.env["docker.image"].search([("container_ids", "!=", False)], limit=1)

    def test_customer_read_from_server(self):
        link = self.Link.create({
            "helpdesk_ticket_id": self.ticket.id,
            "target": f"maintenance.equipment,{self.server.id}",
        })
        self.assertEqual(link.customer_id, self.customer)
        self.assertEqual(link.target_kind, "Equipment")

    def test_customer_of_database_and_module_follows_server(self):
        if not self.database:
            self.skipTest("reference discovery has no Odoo database")
        database_link = self.Link.create({
            "project_task_id": self.task.id,
            "target": f"maintenance.odoo.database,{self.database.id}",
        })
        self.assertEqual(database_link.customer_id, self.customer)
        module = self.database.module_ids[:1]
        if module:
            module_link = self.Link.create({
                "project_task_id": self.task.id,
                "target": f"maintenance.odoo.module,{module.id}",
            })
            self.assertEqual(module_link.customer_id, self.customer)

    def test_customer_of_image_follows_its_containers(self):
        if not self.image:
            self.skipTest("reference discovery has no container image")
        link = self.Link.create({
            "helpdesk_ticket_id": self.ticket.id,
            "target": f"docker.image,{self.image.id}",
        })
        self.assertEqual(link.customer_id, self.customer)

    def test_several_targets_on_one_ticket(self):
        self.Link.create({
            "helpdesk_ticket_id": self.ticket.id,
            "target": f"maintenance.equipment,{self.server.id}",
        })
        if self.image:
            self.Link.create({
                "helpdesk_ticket_id": self.ticket.id,
                "target": f"docker.image,{self.image.id}",
            })
        self.assertEqual(len(self.ticket.infra_link_ids), 2 if self.image else 1)

    def test_one_owner_only(self):
        with self.assertRaises(ValidationError):
            self.Link.create({
                "helpdesk_ticket_id": self.ticket.id,
                "project_task_id": self.task.id,
                "target": f"maintenance.equipment,{self.server.id}",
            })

    def test_no_duplicate_target(self):
        self.Link.create({
            "project_task_id": self.task.id,
            "target": f"maintenance.equipment,{self.server.id}",
        })
        with self.assertRaises(ValidationError):
            self.Link.create({
                "project_task_id": self.task.id,
                "target": f"maintenance.equipment,{self.server.id}",
            })
