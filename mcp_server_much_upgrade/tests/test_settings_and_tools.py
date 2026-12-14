from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.mcp_enabled_model import PARAM_PREFIX


@tagged("post_install", "-at_install")
class TestSettingsAndTools(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Messages comparés en anglais, quelle que soit la langue de l'administrateur
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.params = cls.env["ir.config_parameter"].sudo()
        cls.gates = cls.env["mcp.enabled.model"].sudo()
        cls.tools = cls.env["mcp.mixin"]
        cls.partner = cls.env["res.partner"].create({"name": "MCP upgrade test"})

    def _set(self, **vals):
        settings = self.env["res.config.settings"].create(vals)
        settings.execute()
        return settings

    def test_hardened_defaults_after_install(self):
        self.assertEqual(self.params.get_param("mcp_server.enable_oauth"), "False")
        self.assertEqual(
            self.params.get_param("mcp_server.enable_rate_limiting"), "True"
        )
        defaults = self.env["res.config.settings"].default_get(
            ["mcp_enable_oauth", "mcp_enable_rate_limiting"]
        )
        self.assertFalse(defaults["mcp_enable_oauth"])
        self.assertTrue(defaults["mcp_enable_rate_limiting"])

    def test_new_settings_defaults(self):
        self.assertTrue(self.gates._mcp_dcr_allowed())
        self.assertFalse(self.gates._mcp_external_chatter_allowed())
        self.assertTrue(self.gates._mcp_download_links_allowed())

    def test_settings_written_explicitly(self):
        self._set(
            mcp_allow_oauth_dcr=False,
            mcp_allow_external_chatter_messages=True,
            mcp_allow_attachment_download_links=False,
        )
        self.assertEqual(
            self.params.get_param(PARAM_PREFIX + "allow_oauth_dcr"), "False"
        )
        self.assertEqual(
            self.params.get_param(PARAM_PREFIX + "allow_attachment_download_links"),
            "False",
        )
        self.assertFalse(self.gates._mcp_dcr_allowed())
        self.assertTrue(self.gates._mcp_external_chatter_allowed())
        self.assertFalse(self.gates._mcp_download_links_allowed())
        values = self.env["res.config.settings"].create({})
        self.assertFalse(values.mcp_allow_oauth_dcr)
        self.assertTrue(values.mcp_allow_external_chatter_messages)
        self.assertFalse(values.mcp_allow_attachment_download_links)

    def test_post_message_refuses_comments_and_recipients(self):
        with self.assertRaisesRegex(UserError, "internal note"):
            self.tools.post_message(
                "res.partner", self.partner.id, "Hello", subtype="comment"
            )
        with self.assertRaisesRegex(UserError, "partner_ids"):
            self.tools.post_message(
                "res.partner", self.partner.id, "Hello", partner_ids=[self.partner.id]
            )

    def test_post_message_comment_allowed_by_setting(self):
        self._set(mcp_allow_external_chatter_messages=True)
        # Le contrôle ajouté laisse passer : l'erreur éventuelle vient du module
        # d'origine (pas de requête HTTP en test, donc MCP vu comme désactivé).
        try:
            self.tools.post_message(
                "res.partner", self.partner.id, "Hello", subtype="comment"
            )
        except Exception as error:  # noqa: BLE001
            self.assertNotIn("not allowed through MCP", str(error))

    def test_download_links_disabled(self):
        self._set(mcp_allow_attachment_download_links=False)
        link = self.tools._attachment_download_link(
            {"attachment": None, "record": self.partner, "field": "image_1920"}
        )
        self.assertIsNone(link["download_url"])
        self.assertNotIn("access_token", link["download_path"])
        with self.assertRaisesRegex(UserError, "Download links are disabled"):
            self.tools._attachment_link_result(
                {"attachment": None, "record": self.partner, "field": "image_1920"}
            )

    def test_download_links_allowed(self):
        link = self.tools._attachment_download_link(
            {"attachment": None, "record": self.partner, "field": "image_1920"}
        )
        self.assertIn("access_token", link["download_path"])
