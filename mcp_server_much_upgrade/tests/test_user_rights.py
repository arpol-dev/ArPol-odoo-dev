from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.mcp_server.controllers import utils as mcp_utils

OPERATIONS = ("read", "create", "write", "unlink")


@tagged("post_install", "-at_install")
class TestUserRights(TransactionCase):
    """Droits MCP par modèle et par utilisateur."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gates = cls.env["mcp.enabled.model"].sudo()
        # Modèle de test sans configuration MCP au départ
        cls.gates.with_context(active_test=False).search(
            [("model_name", "in", ("res.partner", "res.country"))]
        ).unlink()
        cls.partner_model = cls.env["ir.model"]._get("res.partner")
        cls.country_model = cls.env["ir.model"]._get("res.country")
        groups = "base.group_user,mcp_server.group_mcp_user"
        cls.alice = new_test_user(cls.env, login="mcp_alice", groups=groups)
        cls.bob = new_test_user(cls.env, login="mcp_bob", groups=groups)
        cls.carol = new_test_user(cls.env, login="mcp_carol", groups=groups)

    def _rule(self, users=None, model=None, **vals):
        values = {
            "model_id": (model or self.partner_model).id,
            "user_ids": [(6, 0, [user.id for user in users or []])],
        }
        values.update(vals)
        return self.gates.create(values)

    def _gates_for(self, user):
        # sudo() garde l'utilisateur : c'est l'environnement vu par les contrôles MCP
        return self.env["mcp.enabled.model"].with_user(user).sudo()

    def _operations(self, user, model_name="res.partner"):
        gates = self._gates_for(user)
        return {
            op: gates.check_model_operation_enabled(model_name, op) for op in OPERATIONS
        }

    # ------------------------------------------------------------------
    # Liste d'utilisateurs vide : comportement d'origine
    # ------------------------------------------------------------------
    def test_rule_without_users_applies_to_everyone(self):
        self._rule(allow_write=True)
        for user in (self.alice, self.bob):
            self.assertEqual(
                self._operations(user),
                {"read": True, "create": False, "write": True, "unlink": False},
            )

    def test_no_rule_keeps_read_only_default(self):
        for user in (self.alice, self.bob):
            self.assertEqual(
                self._operations(user),
                {"read": True, "create": False, "write": False, "unlink": False},
            )
            self.assertFalse(
                self._gates_for(user).is_method_call_enabled("res.partner")
            )

    # ------------------------------------------------------------------
    # Liste renseignée : seuls ces utilisateurs
    # ------------------------------------------------------------------
    def test_rule_with_users_applies_only_to_them(self):
        self._rule(users=self.alice, allow_write=True, allow_create=True)
        self.assertEqual(
            self._operations(self.alice),
            {"read": True, "create": True, "write": True, "unlink": False},
        )
        # Bob n'est visé par aucune règle : lecture seule par défaut
        self.assertEqual(
            self._operations(self.bob),
            {"read": True, "create": False, "write": False, "unlink": False},
        )

    def test_rule_with_users_can_remove_read_for_them_only(self):
        self._rule(users=self.alice, allow_read=False)
        self.assertFalse(self._operations(self.alice)["read"])
        self.assertTrue(self._operations(self.bob)["read"])
        # Le modèle reste « activé » pour Alice : seules ses opérations sont vides
        self.assertTrue(self._gates_for(self.alice).is_model_enabled("res.partner"))

    def test_rule_with_several_users(self):
        self._rule(users=self.alice | self.bob, allow_write=True)
        self.assertTrue(self._operations(self.alice)["write"])
        self.assertTrue(self._operations(self.bob)["write"])
        self.assertFalse(self._operations(self.carol)["write"])

    # ------------------------------------------------------------------
    # Règles qui se chevauchent : les droits s'additionnent
    # ------------------------------------------------------------------
    def test_overlapping_rules_add_up(self):
        self._rule(allow_read=True, allow_create=True)
        self._rule(users=self.alice, allow_write=True)
        self.assertEqual(
            self._operations(self.alice),
            {"read": True, "create": True, "write": True, "unlink": False},
        )
        self.assertEqual(
            self._operations(self.bob),
            {"read": True, "create": True, "write": False, "unlink": False},
        )

    def test_overlapping_rules_add_up_in_both_directions(self):
        # La règle de l'utilisateur ne retire rien à ce que la règle générale accorde
        self._rule(allow_write=True)
        self._rule(users=self.alice, allow_read=True, allow_write=False)
        self.assertTrue(self._operations(self.alice)["write"])

    def test_two_user_rules_add_up(self):
        self._rule(users=self.alice, allow_create=True)
        self._rule(users=self.alice | self.bob, allow_unlink=True)
        self.assertEqual(
            self._operations(self.alice),
            {"read": True, "create": True, "write": False, "unlink": True},
        )
        self.assertEqual(
            self._operations(self.bob),
            {"read": True, "create": False, "write": False, "unlink": True},
        )

    def test_method_calls_per_user(self):
        self._rule(users=self.alice, allow_method_calls=True)
        self.assertTrue(
            self._gates_for(self.alice).is_method_call_enabled("res.partner")
        )
        self.assertFalse(
            self._gates_for(self.bob).is_method_call_enabled("res.partner")
        )
        self._rule(allow_method_calls=True)
        self.assertTrue(self._gates_for(self.bob).is_method_call_enabled("res.partner"))

    # ------------------------------------------------------------------
    # « No Access » l'emporte
    # ------------------------------------------------------------------
    def test_no_access_for_one_user_leaves_others(self):
        self._rule(allow_write=True)
        self._rule(users=self.alice, no_access=True)
        self.assertEqual(self._operations(self.alice), dict.fromkeys(OPERATIONS, False))
        self.assertFalse(self._gates_for(self.alice).is_model_enabled("res.partner"))
        self.assertFalse(
            self._gates_for(self.alice).is_method_call_enabled("res.partner")
        )
        self.assertTrue(self._operations(self.bob)["write"])
        self.assertTrue(self._gates_for(self.bob).is_model_enabled("res.partner"))

    def test_global_no_access_is_not_reopened_by_user_rule(self):
        self._rule(no_access=True)
        self._rule(users=self.alice, allow_read=True, allow_write=True)
        for user in (self.alice, self.bob):
            self.assertFalse(self._gates_for(user).is_model_enabled("res.partner"))
            self.assertEqual(self._operations(user), dict.fromkeys(OPERATIONS, False))
            self.assertEqual(self._gates_for(user)._mcp_operations("res.partner"), {})

    def test_seeded_blocked_model_stays_blocked_for_users(self):
        config = self.gates.search([("model_name", "=", "ir.config_parameter")])
        self.assertTrue(config.no_access)
        self.assertFalse(config.user_ids)
        model = self.env["ir.model"]._get("ir.config_parameter")
        self._rule(users=self.alice, model=model, allow_write=True)
        self.assertFalse(
            self._gates_for(self.alice).is_model_enabled("ir.config_parameter")
        )

    # ------------------------------------------------------------------
    # Contraintes et caches
    # ------------------------------------------------------------------
    def test_several_rules_per_model_allowed_in_database(self):
        self._rule()
        self._rule(users=self.alice)
        self._rule(users=self.bob)
        self.assertEqual(
            self.gates.search_count([("model_name", "=", "res.partner")]), 3
        )

    def test_single_active_rule_for_everyone(self):
        self._rule()
        with self.assertRaises(ValidationError):
            self._rule()

    def test_archived_rule_for_everyone_does_not_conflict(self):
        first = self._rule(allow_write=True)
        first.active = False
        second = self._rule()
        with self.assertRaises(ValidationError):
            first.active = True
        self.assertTrue(second.active)

    def test_emptying_a_user_rule_conflicts_with_global_rule(self):
        self._rule()
        rule = self._rule(users=self.alice)
        with self.assertRaises(ValidationError):
            rule.user_ids = [(5, 0, 0)]

    def test_cache_is_per_user(self):
        self._rule(users=self.alice, allow_write=True)
        # Appels croisés : le résultat d'un utilisateur ne sert pas à l'autre
        self.assertTrue(self._operations(self.alice)["write"])
        self.assertFalse(self._operations(self.bob)["write"])
        self.assertTrue(self._operations(self.alice)["write"])
        self.assertFalse(self._operations(self.bob)["write"])

    def test_cache_cleared_when_users_change(self):
        rule = self._rule(users=self.alice, allow_write=True)
        self.assertFalse(self._operations(self.bob)["write"])
        rule.user_ids = [(4, self.bob.id)]
        self.assertTrue(self._operations(self.bob)["write"])
        rule.user_ids = [(3, self.alice.id)]
        self.assertFalse(self._operations(self.alice)["write"])
        rule.active = False
        self.assertFalse(self._operations(self.bob)["write"])

    def test_invalid_operation_still_refused(self):
        with self.assertRaises(ValidationError):
            self._gates_for(self.alice).check_model_operation_enabled(
                "res.partner", "export"
            )

    # ------------------------------------------------------------------
    # Liste des modèles et fonctions du module d'origine
    # ------------------------------------------------------------------
    def test_effective_models_per_user(self):
        self._rule(users=self.alice, allow_write=True)
        self._rule(model=self.country_model, users=self.bob, no_access=True)
        for user, partner_write, country_listed in (
            (self.alice, True, True),
            (self.bob, False, False),
        ):
            entries = {
                entry["model"]: entry
                for entry in self.gates._mcp_effective_models(self.env(user=user))
            }
            self.assertEqual(
                entries["res.partner"]["operations"]["write"], partner_write, user.login
            )
            self.assertEqual("res.country" in entries, country_listed, user.login)

    def test_original_helpers_follow_the_calling_user(self):
        # Pas de requête HTTP en test : l'interrupteur général est simulé
        patcher = patch.object(mcp_utils, "is_mcp_enabled", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self._rule(users=self.alice, allow_write=True)
        alice_env, bob_env = self.env(user=self.alice), self.env(user=self.bob)
        self.assertTrue(
            mcp_utils.check_model_operation_allowed(alice_env, "res.partner", "write")
        )
        self.assertFalse(
            mcp_utils.check_model_operation_allowed(bob_env, "res.partner", "write")
        )
        self.assertTrue(
            mcp_utils.check_model_operation_allowed(bob_env, "res.partner", "read")
        )
        self.assertTrue(
            mcp_utils.get_model_allowed_operations(alice_env, "res.partner")["write"]
        )
        self.assertFalse(
            mcp_utils.get_model_allowed_operations(bob_env, "res.partner")["write"]
        )
        listed = {m["model"]: m for m in mcp_utils.get_enabled_models(alice_env)}
        self.assertTrue(listed["res.partner"]["operations"]["write"])
        listed = {m["model"]: m for m in mcp_utils.get_enabled_models(bob_env)}
        self.assertFalse(listed["res.partner"]["operations"]["write"])
        self.assertTrue(mcp_utils.check_mcp_access(alice_env, "res.partner", "write"))
        self.assertFalse(mcp_utils.check_mcp_access(bob_env, "res.partner", "write"))

    # ------------------------------------------------------------------
    # Suppression d'un utilisateur
    # ------------------------------------------------------------------
    def test_deleting_last_user_archives_the_rule(self):
        rule = self._rule(users=self.alice, allow_write=True)
        shared = self._rule(users=self.alice | self.bob, allow_unlink=True)
        self.alice.unlink()
        self.assertFalse(rule.active)
        self.assertFalse(rule.user_ids)
        # Une règle qui garde un utilisateur n'est pas touchée
        self.assertTrue(shared.active)
        self.assertEqual(shared.user_ids, self.bob)
        # La règle n'est pas devenue générale : Bob ne reçoit pas le droit d'écriture
        self.assertFalse(self._operations(self.bob)["write"])
        self.assertTrue(self._operations(self.bob)["unlink"])

    # ------------------------------------------------------------------
    # Interface d'administration
    # ------------------------------------------------------------------
    def test_views_expose_the_users(self):
        for view_type in ("form", "list", "search"):
            arch = self.env["mcp.enabled.model"].get_view(view_type=view_type)["arch"]
            self.assertIn('name="user_ids"', arch, view_type)

    def test_users_domain_excludes_portal_users(self):
        portal = new_test_user(self.env, login="mcp_portal", groups="base.group_portal")
        domain = self.env["mcp.enabled.model"]._fields["user_ids"].domain
        self.assertTrue(
            self.env["res.users"].search_count(domain + [("id", "=", self.alice.id)])
        )
        self.assertFalse(
            self.env["res.users"].search_count(domain + [("id", "=", portal.id)])
        )
