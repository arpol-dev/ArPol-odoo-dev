from odoo import fields
from odoo.tests import tagged

from .common import InfraCase

SILENT = "[infra] Server no longer reports"


@tagged("post_install", "-at_install")
class TestInfraAlert(InfraCase):

    def activities(self, summary):
        return self.env["mail.activity"].search([
            ("res_model", "=", "maintenance.equipment"), ("res_id", "=", self.server.id),
            ("summary", "=", summary),
        ])

    def test_service_in_error_alerts_once_then_closes(self):
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "postgresql", "state": "failed"},
        ]))
        summary = "[infra] Service in error: postgresql"
        self.assertEqual(len(self.activities(summary)), 1)
        self.server._cron_infra_check()
        self.assertEqual(len(self.activities(summary)), 1)
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "postgresql", "state": "active"},
        ]))
        self.assertFalse(self.activities(summary))

    def test_alert_goes_to_configured_user(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "maintenance_infra.alert_user_id", str(self.env.ref("base.user_admin").id)
        )
        self.Push.receive(self.server, self.payload(services=[
            {"kind": "systemd", "name": "nginx", "state": "failed"},
        ]))
        activity = self.activities("[infra] Service in error: nginx")
        self.assertEqual(activity.user_id, self.env.ref("base.user_admin"))

    def test_silent_server_alert(self):
        self.server.infra_last_push = fields.Datetime.subtract(fields.Datetime.now(), days=3)
        self.server._cron_infra_check()
        self.assertEqual(len(self.activities(SILENT)), 1)
        self.server._cron_infra_check()
        self.assertEqual(len(self.activities(SILENT)), 1)
        self.Push.receive(self.server, self.payload())
        self.assertFalse(self.activities(SILENT))

    def test_no_silence_alert_for_fresh_server(self):
        self.Push.receive(self.server, self.payload())
        self.server._cron_infra_check()
        self.assertFalse(self.activities(SILENT))

    def test_silence_delay_is_five_hours_by_default(self):
        self.assertEqual(self.env["maintenance.equipment"]._infra_silence_delay().total_seconds(),
                         5 * 3600)
        self.server.infra_last_push = fields.Datetime.subtract(fields.Datetime.now(), hours=4)
        self.server._cron_infra_check()
        self.assertFalse(self.activities(SILENT))
        self.server.infra_last_push = fields.Datetime.subtract(fields.Datetime.now(), hours=6)
        self.server._cron_infra_check()
        self.assertEqual(len(self.activities(SILENT)), 1)

    def test_silence_delay_is_configurable(self):
        self.env["ir.config_parameter"].sudo().set_param("maintenance_infra.silence_hours", "1")
        self.server.infra_last_push = fields.Datetime.subtract(fields.Datetime.now(), hours=2)
        self.server._cron_infra_check()
        self.assertEqual(len(self.activities(SILENT)), 1)
        self.assertEqual(self.server.infra_push_state, "late")

    def test_invalid_silence_delay_falls_back_to_five_hours(self):
        self.env["ir.config_parameter"].sudo().set_param("maintenance_infra.silence_hours", "abc")
        self.assertEqual(self.env["maintenance.equipment"]._infra_silence_delay().total_seconds(),
                         5 * 3600)
