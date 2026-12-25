from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import HttpCase, new_test_user, tagged

from .common import PUSH_TOKEN, InfraCase

URL = "/maintenance_infra/push"
RETENTION_PARAM = "maintenance_infra.push_log_retention_days"


@tagged("post_install", "-at_install")
class TestInfraPushLog(InfraCase, HttpCase):

    def setUp(self):
        super().setUp()
        self.Log = self.env["maintenance.infra.push.log"]
        self.Log.search([]).unlink()

    def post(self, body, token=PUSH_TOKEN):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.url_open(URL, data=body, headers=headers)

    def test_accepted_push_is_logged_with_raw_payload(self):
        body = self.dump(self.payload())
        self.assertEqual(self.post(body).status_code, 200)
        log = self.Log.search([])
        self.assertEqual(len(log), 1)
        self.assertEqual(log.result, "accepted")
        self.assertEqual(log.http_status, 200)
        self.assertEqual(log.equipment_id, self.server)
        self.assertEqual(log.payload_json, body)
        self.assertTrue(log.payload_size)
        self.assertIn("2 services", log.message)

    def test_refused_push_is_logged_with_its_message(self):
        other = self.reference()
        other["sections"]["machine"]["data"]["machine_id"] = "0" * 32
        self.assertEqual(self.post(self.dump(self.payload(inventory=other))).status_code, 422)
        log = self.Log.search([])
        self.assertEqual((log.result, log.http_status, log.equipment_id),
                         ("refused", 422, self.server))
        self.assertTrue(log.message)
        self.assertTrue(log.payload_json)

    def test_invalid_json_is_logged_for_enrolled_server(self):
        self.assertEqual(self.post("{not json").status_code, 400)
        log = self.Log.search([])
        self.assertEqual((log.result, log.http_status), ("refused", 400))
        self.assertEqual(log.payload_json, "{not json")

    def test_unknown_token_is_logged_without_body(self):
        self.assertEqual(self.post(self.dump(self.payload()), token="wrong").status_code, 401)
        log = self.Log.search([])
        self.assertEqual((log.result, log.http_status), ("refused", 401))
        self.assertFalse(log.equipment_id)
        self.assertFalse(log.payload_json)

    def test_token_never_stored(self):
        self.post(self.dump(self.payload()))
        self.post(self.dump(self.payload()), token="wrong")
        self.post("{not json")
        for log in self.Log.search([]):
            for fname in ("message", "remote_address", "payload_json"):
                self.assertNotIn(PUSH_TOKEN, log[fname] or "", fname)
            self.assertNotIn(PUSH_TOKEN, str(log.read()))

    def test_normal_user_reads_but_cannot_change(self):
        log = self.Log.sudo().create({"result": "accepted", "http_status": 200,
                                      "payload_json": "{}"})
        user = new_test_user(self.env, login="infra_log_reader", groups="base.group_user")
        Log = self.Log.with_user(user)
        self.assertIn(log, Log.search([]))
        with self.assertRaises(AccessError):
            Log.create({"result": "accepted", "http_status": 200})
        with self.assertRaises(AccessError):
            log.with_user(user).write({"message": "changed"})
        with self.assertRaises(AccessError):
            log.with_user(user).unlink()

    def test_purge_keeps_recent_logs_only(self):
        now = fields.Datetime.now()
        old = self.Log.sudo().create({"result": "accepted", "http_status": 200,
                                      "received_at": fields.Datetime.subtract(now, days=100)})
        recent = self.Log.sudo().create({"result": "accepted", "http_status": 200,
                                         "received_at": fields.Datetime.subtract(now, days=10)})
        self.Log._cron_purge()
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())

    def test_retention_is_configurable(self):
        now = fields.Datetime.now()
        log = self.Log.sudo().create({"result": "accepted", "http_status": 200,
                                      "received_at": fields.Datetime.subtract(now, days=40)})
        self.env["ir.config_parameter"].sudo().set_param(RETENTION_PARAM, "30")
        self.Log._cron_purge()
        self.assertFalse(log.exists())

    def test_invalid_retention_uses_ninety_days(self):
        now = fields.Datetime.now()
        log = self.Log.sudo().create({"result": "accepted", "http_status": 200,
                                      "received_at": fields.Datetime.subtract(now, days=50)})
        self.env["ir.config_parameter"].sudo().set_param(RETENTION_PARAM, "n/a")
        self.assertEqual(self.Log._retention_days(), 90)
        self.Log._cron_purge()
        self.assertTrue(log.exists())
