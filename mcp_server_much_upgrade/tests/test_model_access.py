from odoo.tests import TransactionCase, new_test_user, tagged

from ..models.mcp_enabled_model import BLOCKED_MODELS, SEEDED_PARAM


@tagged("post_install", "-at_install")
class TestModelAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gates = cls.env["mcp.enabled.model"].sudo()
        # Modèle de test sans configuration MCP
        cls.gates.with_context(active_test=False).search(
            [("model_name", "in", ("res.partner", "res.country"))]
        ).unlink()
        cls.partner_model = cls.env["ir.model"]._get("res.partner")

    def _configure(self, **vals):
        values = {"model_id": self.partner_model.id}
        values.update(vals)
        return self.gates.create(values)

    def test_unconfigured_model_is_read_only(self):
        self.assertTrue(self.gates.is_model_enabled("res.partner"))
        self.assertTrue(self.gates.check_model_operation_enabled("res.partner", "read"))
        for operation in ("write", "create", "unlink"):
            self.assertFalse(
                self.gates.check_model_operation_enabled("res.partner", operation)
            )
        self.assertFalse(self.gates.is_method_call_enabled("res.partner"))

    def test_unconfigured_excluded_models(self):
        # Assistant (transitoire), modèle abstrait, modèles internes MCP, modèle inconnu
        for model_name in (
            "res.config.settings",
            "mail.thread",
            "mcp.log",
            "mcp.oauth.token",
            "no.such.model",
        ):
            self.assertFalse(self.gates.is_model_enabled(model_name), model_name)
            self.assertFalse(
                self.gates.check_model_operation_enabled(model_name, "read"), model_name
            )

    def test_no_access_blocks_everything(self):
        self._configure(
            no_access=True, allow_read=True, allow_write=True, allow_method_calls=True
        )
        self.assertFalse(self.gates.is_model_enabled("res.partner"))
        for operation in ("read", "write", "create", "unlink"):
            self.assertFalse(
                self.gates.check_model_operation_enabled("res.partner", operation)
            )
        self.assertFalse(self.gates.is_method_call_enabled("res.partner"))
        self.assertEqual(self.gates._mcp_operations("res.partner"), {})

    def test_configuration_grants_operations(self):
        self._configure(
            allow_read=True,
            allow_write=True,
            allow_create=False,
            allow_method_calls=True,
        )
        self.assertTrue(
            self.gates.check_model_operation_enabled("res.partner", "write")
        )
        self.assertFalse(
            self.gates.check_model_operation_enabled("res.partner", "create")
        )
        self.assertTrue(self.gates.is_method_call_enabled("res.partner"))

    def test_configuration_can_remove_read(self):
        self._configure(allow_read=False)
        self.assertTrue(self.gates.is_model_enabled("res.partner"))
        self.assertFalse(
            self.gates.check_model_operation_enabled("res.partner", "read")
        )

    def test_archived_configuration_falls_back_to_default(self):
        config = self._configure(no_access=True)
        config.active = False
        self.assertTrue(self.gates.check_model_operation_enabled("res.partner", "read"))

    def test_onchange_no_access_clears_operations(self):
        config = self.gates.new(
            {"model_id": self.partner_model.id, "allow_read": True, "allow_write": True}
        )
        config.no_access = True
        config._onchange_no_access()
        self.assertFalse(
            config.allow_read or config.allow_write or config.allow_method_calls
        )

    def test_blocked_models_seeded(self):
        seeded = set(
            (
                self.env["ir.config_parameter"].sudo().get_param(SEEDED_PARAM) or ""
            ).split(",")
        )
        installed = [name for name in BLOCKED_MODELS if name in self.env]
        self.assertIn("ir.config_parameter", installed)
        for model_name in installed:
            self.assertIn(model_name, seeded)
            self.assertFalse(self.gates.is_model_enabled(model_name), model_name)

    def test_seed_respects_administrator_changes(self):
        config = self.gates.search([("model_name", "=", "ir.mail_server")])
        self.assertTrue(config.no_access)
        config.unlink()
        self.gates._mcp_seed_blocked_models()
        self.assertFalse(self.gates.search([("model_name", "=", "ir.mail_server")]))
        self.assertTrue(self.gates.is_model_enabled("ir.mail_server"))

    def test_effective_models_follow_user_rights(self):
        user = new_test_user(
            self.env, login="mcp_upgrade_user", groups="base.group_user"
        )
        user_env = self.env(user=user)
        entries = {
            entry["model"]: entry
            for entry in self.gates._mcp_effective_models(user_env)
        }
        self.assertEqual(
            entries["res.partner"]["operations"],
            {"read": True, "create": False, "write": False, "unlink": False},
        )
        self.assertNotIn("ir.config_parameter", entries)
        self.assertNotIn("mcp.log", entries)
        self.assertNotIn("res.config.settings", entries)
        for model_name in (
            "res.partner",
            "ir.cron",
            "ir.rule",
            "res.users.log",
            "ir.model.access",
        ):
            if model_name in entries or not self.gates._mcp_is_default_readable(
                model_name
            ):
                continue
            self.assertFalse(user_env[model_name].has_access("read"), model_name)
        for model_name in entries:
            if not self.gates._mcp_get_configs(model_name):
                self.assertTrue(user_env[model_name].has_access("read"), model_name)

    def test_effective_models_list_configured_and_blocked(self):
        self._configure(allow_read=True, allow_write=True)
        country = self.env["ir.model"]._get("res.country")
        self.gates.create({"model_id": country.id, "no_access": True})
        entries = {
            entry["model"]: entry
            for entry in self.gates._mcp_effective_models(self.env)
        }
        self.assertTrue(entries["res.partner"]["operations"]["write"])
        self.assertNotIn("res.country", entries)
