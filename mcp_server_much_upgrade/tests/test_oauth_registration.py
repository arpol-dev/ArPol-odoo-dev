import json

from odoo.tests import HttpCase, tagged

from ..models.mcp_enabled_model import PARAM_PREFIX


@tagged("post_install", "-at_install")
class TestOAuthRegistration(HttpCase):
    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("mcp_server.enabled", "True")
        params.set_param("mcp_server.enable_oauth", "True")
        self.params = params

    def _set_dcr(self, allowed):
        self.params.set_param(PARAM_PREFIX + "allow_oauth_dcr", str(allowed))
        self.env.registry.clear_cache()

    def _metadata(self):
        response = self.url_open("/.well-known/oauth-authorization-server")
        self.assertEqual(response.status_code, 200)
        return json.loads(response.content)

    def _register(self):
        return self.url_open(
            "/mcp/oauth/register",
            data=json.dumps(
                {
                    "client_name": "Test client",
                    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                    "token_endpoint_auth_method": "none",
                }
            ),
            headers={"Content-Type": "application/json"},
        )

    def test_registration_disabled(self):
        self._set_dcr(False)
        self.assertNotIn("registration_endpoint", self._metadata())
        self.assertEqual(self._register().status_code, 404)

    def test_registration_enabled(self):
        self._set_dcr(True)
        metadata = self._metadata()
        self.assertTrue(
            metadata["registration_endpoint"].endswith("/mcp/oauth/register")
        )
        self.assertNotEqual(self._register().status_code, 404)
