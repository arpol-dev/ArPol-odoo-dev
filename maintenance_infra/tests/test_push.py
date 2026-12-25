from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import InfraCase


@tagged("post_install", "-at_install")
class TestInfraPush(InfraCase):

    def test_push_updates_inventory_and_date(self):
        result = self.Push.receive(self.server, self.payload())
        self.assertEqual(result["equipment_id"], self.server.id)
        self.assertTrue(self.server.infra_last_push)
        self.assertEqual(len(result["services"]), 2)
        self.assertEqual(result["services_in_error"], 0)
        self.assertEqual(result["name"], self.server.name)
        self.assertEqual(self.server.infra_push_state, "ok")

    def test_push_refused_for_another_machine(self):
        other = self.reference()
        other["sections"]["machine"]["data"]["machine_id"] = "0" * 32
        with self.assertRaises(UserError):
            self.Push.receive(self.server, self.payload(inventory=other))

    def test_push_never_creates_a_server(self):
        other = self.reference()
        other["sections"]["machine"]["data"]["machine_id"] = "f" * 32
        count = self.env["maintenance.equipment"].with_context(active_test=False).search_count([])
        with self.assertRaises(UserError):
            self.Push.receive(self.server, self.payload(inventory=other))
        self.assertEqual(
            self.env["maintenance.equipment"].with_context(active_test=False).search_count([]), count
        )

    def test_service_states(self):
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "nginx", "state": "active"},
            {"kind": "systemd", "name": "postgresql", "state": "failed"},
            {"kind": "systemd", "name": "docker", "state": "activating"},
            {"kind": "docker", "name": "myc_odoo-v18_1", "state": "running"},
            {"kind": "docker", "name": "myc_odoo_1", "state": "restarting"},
        ]))
        states = {s.name: s.state for s in self.server.infra_service_ids}
        self.assertEqual(states, {
            "nginx": "ok", "postgresql": "error", "docker": "warning",
            "myc_odoo-v18_1": "ok", "myc_odoo_1": "error",
        })
        self.assertEqual(self.server.infra_service_error_count, 2)

    def test_services_replaced_by_last_push(self):
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "nginx", "state": "active"},
            {"kind": "systemd", "name": "old", "state": "failed"},
        ]))
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "nginx", "state": "inactive"},
        ]))
        self.assertEqual([(s.name, s.state) for s in self.server.infra_service_ids],
                         [("nginx", "error")])

    def test_invalid_service_refused(self):
        with self.assertRaises(UserError):
            self.Push.receive(self.server, self.payload(services=[{"kind": "cron", "name": "x"}]))
        with self.assertRaises(UserError):
            self.Push.receive(self.server, self.payload(services=[{"kind": "systemd", "name": " "}]))

    def test_push_state_late_after_silence(self):
        self.server.infra_last_push = "2020-01-01 00:00:00"
        self.server.invalidate_recordset(["infra_push_state"])
        self.assertEqual(self.server.infra_push_state, "late")

    def test_push_state_follows_silence_delay(self):
        now = fields.Datetime.now()
        self.server.infra_last_push = fields.Datetime.subtract(now, hours=4)
        self.assertEqual(self.server.infra_push_state, "ok")
        self.server.infra_last_push = fields.Datetime.subtract(now, hours=6)
        self.assertEqual(self.server.infra_push_state, "late")
