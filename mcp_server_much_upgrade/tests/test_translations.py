import json
from unittest.mock import patch

from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.mcp_server.controllers import utils as mcp_utils


@tagged("post_install", "-at_install")
class TestTranslationTools(TransactionCase):
    """Outils MCP de lecture et d'ajout de traductions."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Messages comparés en anglais, quelle que soit la langue de l'administrateur
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.gates = cls.env["mcp.enabled.model"].sudo()
        cls.gates.with_context(active_test=False).search(
            [("model_name", "=", "mail.template")]
        ).unlink()
        cls.template_model = cls.env["ir.model"]._get("mail.template")
        for code in ("fr_FR", "de_DE"):
            cls.env["res.lang"]._activate_lang(code)
        cls.template = cls.env["mail.template"].create(
            {
                "name": "MCP translation test",
                "model_id": cls.env["ir.model"]._get("res.partner").id,
                "subject": "Hello {{ object.name }}",
                "body_html": "<p>Dear customer</p><p>Thank you</p>",
            }
        )
        groups = (
            "base.group_user,mcp_server.group_mcp_user,"
            "mail.group_mail_template_editor"
        )
        cls.alice = new_test_user(cls.env, login="mcp_tr_alice", groups=groups)
        cls.bob = new_test_user(cls.env, login="mcp_tr_bob", groups=groups)
        cls.admin = new_test_user(
            cls.env,
            login="mcp_tr_admin",
            groups="base.group_system,mcp_server.group_mcp_user",
        )
        cls.company = cls.env["res.company"].create(
            {
                "name": "MCP translation company",
                "report_footer": "<p>Dear customer</p><p>Thank you</p>",
            }
        )
        cls.company_model = cls.env["ir.model"]._get("res.company")
        cls.plain = new_test_user(
            cls.env,
            login="mcp_tr_plain",
            groups="base.group_user,mcp_server.group_mcp_user",
        )

    def setUp(self):
        super().setUp()
        # Pas de requête HTTP en test : l'interrupteur général est simulé
        patcher = patch.object(mcp_utils, "is_mcp_enabled", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Règle de départ : écriture permise pour tous (les tests de droits la retirent)
        self.base_rule = self._rule(allow_write=True)

    def _rule(self, users=None, **vals):
        values = {
            "model_id": self.template_model.id,
            "user_ids": [(6, 0, [user.id for user in users or []])],
        }
        values.update(vals)
        return self.gates.create(values)

    def _tools(self, user=None):
        return self.env["mcp.mixin"].with_user(user or self.alice)

    def _value(self, field, lang):
        return self.template.with_context(lang=lang)[field]

    def _update_company(self, translations, field="report_footer"):
        return self._tools(self.admin).update_record_translations(
            "res.company", self.company.id, field, translations
        )

    def _company_value(self, lang, field="report_footer"):
        return self.company.with_context(lang=lang)[field]

    def _update(self, field, translations, user=None, **kw):
        return self._tools(user).update_record_translations(
            "mail.template", self.template.id, field, translations, **kw
        )

    # ------------------------------------------------------------------
    # Outils déclarés
    # ------------------------------------------------------------------
    def test_tools_are_registered_with_their_operation(self):
        index = self.env["mcp.mixin"]._get_mcp_tools()
        get_tool = index["get_record_translations"]
        update_tool = index["update_record_translations"]
        self.assertEqual(get_tool["operation"], "read")
        self.assertIs(get_tool["annotations"]["readOnlyHint"], True)
        self.assertEqual(update_tool["operation"], "write")
        # Une session en lecture seule ne voit pas l'outil d'écriture
        self.assertIsNot(update_tool["annotations"]["readOnlyHint"], True)

    # ------------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------------
    def test_get_translations_of_a_simple_field(self):
        self._update("subject", {"fr_FR": "Bonjour {{ object.name }}"})
        result = self._tools().get_record_translations(
            "mail.template", self.template.id, "subject", langs=["fr_FR"]
        )
        structured = result["structuredContent"]
        self.assertFalse(structured["terms_based"])
        self.assertEqual(
            structured["translations"],
            [
                {
                    "lang": "fr_FR",
                    "source": "Hello {{ object.name }}",
                    "value": "Bonjour {{ object.name }}",
                }
            ],
        )

    def test_get_translations_of_a_terms_field_lists_terms(self):
        self.gates.create({"model_id": self.company_model.id})
        result = self._tools(self.admin).get_record_translations(
            "res.company", self.company.id, "report_footer", langs='["fr_FR"]'
        )
        structured = result["structuredContent"]
        self.assertTrue(structured["terms_based"])
        sources = {entry["source"] for entry in structured["translations"]}
        self.assertEqual(sources, {"Dear customer", "Thank you"})

    def test_get_translations_of_a_whole_value_html_field(self):
        # mail.template.body_html n'est pas traduit par termes dans Odoo 18
        result = self._tools().get_record_translations(
            "mail.template", self.template.id, "body_html", langs=["fr_FR"]
        )
        structured = result["structuredContent"]
        self.assertFalse(structured["terms_based"])
        self.assertEqual(
            structured["translations"][0]["source"],
            "<p>Dear customer</p><p>Thank you</p>",
        )

    # ------------------------------------------------------------------
    # Écriture
    # ------------------------------------------------------------------
    def test_update_simple_field_keeps_the_source(self):
        result = self._update("subject", {"fr_FR": "Bonjour", "de_DE": "Hallo"})
        self.assertTrue(result["structuredContent"]["success"])
        self.assertEqual(result["structuredContent"]["languages"], ["de_DE", "fr_FR"])
        self.assertEqual(self._value("subject", "fr_FR"), "Bonjour")
        self.assertEqual(self._value("subject", "de_DE"), "Hallo")
        self.assertEqual(self._value("subject", "en_US"), "Hello {{ object.name }}")

    def test_update_whole_html_value_keeps_the_source(self):
        self._update("body_html", {"fr_FR": "<p>Cher client</p><p>Merci</p>"})
        self.assertEqual(
            self._value("body_html", "fr_FR"), "<p>Cher client</p><p>Merci</p>"
        )
        self.assertEqual(
            self._value("body_html", "en_US"), "<p>Dear customer</p><p>Thank you</p>"
        )

    def test_update_html_terms_keeps_the_source(self):
        self.gates.create({"model_id": self.company_model.id, "allow_write": True})
        self._update_company(
            {"fr_FR": {"Dear customer": "Cher client", "Thank you": "Merci"}}
        )
        self.assertEqual(self._company_value("fr_FR"), "<p>Cher client</p><p>Merci</p>")
        self.assertEqual(
            self._company_value("en_US"), "<p>Dear customer</p><p>Thank you</p>"
        )

    def test_update_html_partial_terms_and_removal(self):
        self.gates.create({"model_id": self.company_model.id, "allow_write": True})
        self._update_company({"fr_FR": {"Dear customer": "Cher client"}})
        self.assertEqual(
            self._company_value("fr_FR"), "<p>Cher client</p><p>Thank you</p>"
        )
        self._update_company({"fr_FR": {"Dear customer": False}})
        self.assertEqual(
            self._company_value("fr_FR"), "<p>Dear customer</p><p>Thank you</p>"
        )

    def test_update_simple_field_null_removes_translation(self):
        self._update("subject", {"fr_FR": "Bonjour"})
        self._update("subject", {"fr_FR": None})
        self.assertEqual(self._value("subject", "fr_FR"), "Hello {{ object.name }}")

    def test_translations_given_as_json_text(self):
        self._update("subject", json.dumps({"fr_FR": "Bonjour"}))
        self.assertEqual(self._value("subject", "fr_FR"), "Bonjour")

    # ------------------------------------------------------------------
    # La langue source n'est jamais écrite
    # ------------------------------------------------------------------
    def test_source_language_is_refused(self):
        with self.assertRaisesRegex(UserError, "source language"):
            self._update("subject", {"en_US": "Overwritten", "fr_FR": "Bonjour"})
        with self.assertRaisesRegex(UserError, "source language"):
            self._update("body_html", {"en_US": "<p>Overwritten</p>"})
        self.gates.create({"model_id": self.company_model.id, "allow_write": True})
        with self.assertRaisesRegex(UserError, "source language"):
            self._update_company({"en_US": {"Dear customer": "Overwritten"}})
        self.assertEqual(
            self._company_value("en_US"), "<p>Dear customer</p><p>Thank you</p>"
        )
        self.assertEqual(self._value("subject", "en_US"), "Hello {{ object.name }}")
        # Rien n'a été écrit, pas même la langue acceptée de la même requête
        self.assertEqual(self._value("subject", "fr_FR"), "Hello {{ object.name }}")
        self.assertEqual(
            self._value("body_html", "en_US"), "<p>Dear customer</p><p>Thank you</p>"
        )

    def test_empty_source_is_refused(self):
        self.template.with_context(lang="en_US").subject = False
        with self.assertRaisesRegex(UserError, "original text"):
            self._update("subject", {"fr_FR": "Bonjour"})
        self.assertFalse(self._value("subject", "en_US"))

    # ------------------------------------------------------------------
    # Entrées invalides
    # ------------------------------------------------------------------
    def test_invalid_requests(self):
        with self.assertRaisesRegex(UserError, "not translatable"):
            self._update("email_from", {"fr_FR": "x"})
        with self.assertRaisesRegex(UserError, "Invalid field"):
            self._update("no_such_field", {"fr_FR": "x"})
        with self.assertRaisesRegex(UserError, "must be an object"):
            self._update("subject", {})
        with self.assertRaisesRegex(UserError, "must be an object"):
            self._update("subject", ["fr_FR"])
        self.gates.create({"model_id": self.company_model.id, "allow_write": True})
        with self.assertRaisesRegex(UserError, "original term"):
            self._update_company({"fr_FR": "Cher client"})
        with self.assertRaisesRegex(UserError, "must be a string"):
            self._update("subject", {"fr_FR": 12})
        with self.assertRaisesRegex(UserError, "valid JSON"):
            self._update("subject", "{not json")

    def test_language_not_installed_is_refused_by_odoo(self):
        with self.assertRaises(UserError):
            self._update("subject", {"xx_XX": "x"})

    # ------------------------------------------------------------------
    # Droits MCP et droits Odoo
    # ------------------------------------------------------------------
    def test_unconfigured_model_is_read_only(self):
        self.base_rule.unlink()
        # Sans règle : lecture permise, écriture de traductions refusée
        result = self._tools().get_record_translations(
            "mail.template", self.template.id, "subject"
        )
        self.assertTrue(result["structuredContent"]["translations"])
        with self.assertRaisesRegex(AccessError, "not allowed on model"):
            self._update("subject", {"fr_FR": "Bonjour"})
        self.assertEqual(self._value("subject", "fr_FR"), "Hello {{ object.name }}")

    def test_write_rule_is_per_user(self):
        self.base_rule.unlink()
        self._rule(users=self.alice, allow_write=True)
        self._update("subject", {"fr_FR": "Bonjour"}, user=self.alice)
        self.assertEqual(self._value("subject", "fr_FR"), "Bonjour")
        with self.assertRaisesRegex(AccessError, "not allowed on model"):
            self._update("subject", {"fr_FR": "Salut"}, user=self.bob)
        self.assertEqual(self._value("subject", "fr_FR"), "Bonjour")

    def test_no_access_blocks_both_tools(self):
        self.base_rule.unlink()
        self._rule(no_access=True)
        with self.assertRaisesRegex(AccessError, "not enabled"):
            self._tools().get_record_translations(
                "mail.template", self.template.id, "subject"
            )
        with self.assertRaisesRegex(AccessError, "not enabled"):
            self._update("subject", {"fr_FR": "Bonjour"})

    def test_read_right_is_enough_to_read_not_to_write(self):
        self.base_rule.unlink()
        self._rule(users=self.bob, allow_read=True, allow_write=False)
        self._tools(self.bob).get_record_translations(
            "mail.template", self.template.id, "subject"
        )
        with self.assertRaises(AccessError):
            self._update("subject", {"fr_FR": "x"}, user=self.bob)

    def test_odoo_access_rights_still_apply(self):
        # Règle MCP permissive (règle de départ), mais pas de droit Odoo d'écrire
        with self.assertRaises(AccessError):
            self._update("subject", {"fr_FR": "Bonjour"}, user=self.plain)
        self.assertEqual(self._value("subject", "fr_FR"), "Hello {{ object.name }}")

    def test_method_calls_do_not_open_the_native_method(self):
        # Le chemin générique reste fermé : seuls les outils dédiés écrivent
        self.base_rule.allow_method_calls = True
        with self.assertRaises(AccessError):
            self._tools().call_model_method(
                "mail.template",
                "update_field_translations",
                record_ids=[self.template.id],
                args=["subject", {"fr_FR": "Bonjour"}],
            )
        self.assertEqual(self._value("subject", "fr_FR"), "Hello {{ object.name }}")
