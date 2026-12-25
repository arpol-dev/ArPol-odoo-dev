from odoo.tests import HttpCase, tagged

from .common import PUSH_TOKEN, InfraCase

URL = "/maintenance_infra/push"


@tagged("post_install", "-at_install")
class TestInfraController(InfraCase, HttpCase):

    def post(self, body, token=PUSH_TOKEN):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return self.url_open(URL, data=body, headers=headers)

    def test_push_accepted(self):
        response = self.post(self.dump(self.payload()))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["ok"])
        self.assertTrue(self.server.infra_last_push)

    def test_wrong_or_missing_token(self):
        self.assertEqual(self.post(self.dump(self.payload()), token="wrong").status_code, 401)
        self.assertEqual(self.post(self.dump(self.payload()), token=None).status_code, 401)

    def test_invalid_json(self):
        self.assertEqual(self.post("{not json").status_code, 400)

    def test_other_machine_refused_and_nothing_written(self):
        other = self.reference()
        other["sections"]["machine"]["data"]["machine_id"] = "0" * 32
        before = self.server.infra_last_push
        response = self.post(self.dump(self.payload(inventory=other)))
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.server.infra_last_push, before)
