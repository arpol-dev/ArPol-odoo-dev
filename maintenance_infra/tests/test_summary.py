from odoo.tests import tagged

from .common import InfraCase


@tagged("post_install", "-at_install")
class TestServerSummary(InfraCase):

    def test_summary_lists_active_databases_with_their_customer(self):
        result = self.Push.receive(self.server, self.payload())
        by_name = {d["name"]: d for d in result["databases"]}
        self.assertIn("arpol", by_name)
        self.assertEqual(by_name["arpol"]["customer"], self.customer.name)
        self.assertGreaterEqual(by_name["arpol"]["modules"], 0)

    def test_database_without_customer_is_reported_with_empty_customer(self):
        database = self.Database.search([("name", "=", "arpol_test")], limit=1)
        database.customer_id = False
        result = self.Push.receive(self.server, self.payload())
        by_name = {d["name"]: d for d in result["databases"]}
        self.assertEqual(by_name["arpol_test"]["customer"], "")

    def test_database_absent_from_inventory_is_not_listed(self):
        container = self.Database.search([("name", "=", "arpol")], limit=1).equipment_id
        self.Database.create({"name": "lemoineauchanteur.fr", "equipment_id": container.id})
        result = self.Push.receive(self.server, self.payload())
        self.assertNotIn("lemoineauchanteur.fr", [d["name"] for d in result["databases"]])

    def test_summary_is_json_serialisable(self):
        import json
        result = self.Push.receive(self.server, self.payload())
        json.dumps(result)
        self.assertIsInstance(result["odoo_versions"], list)
        self.assertIsInstance(result["images"], list)
