from odoo import _, api, fields, models, tools
from odoo.exceptions import ValidationError

PARAM_PREFIX = "mcp_server_much_upgrade."
SEEDED_PARAM = PARAM_PREFIX + "seeded_blocked_models"
OPERATIONS = ("read", "create", "write", "unlink")

# Modèles qui contiennent des secrets, des identifiants ou des jetons : bloqués à
# l'installation (enregistrement « No Access »), car un administrateur a le droit de
# les lire dans Odoo et pourrait donc les faire lire par une IA.
BLOCKED_MODELS = (
    "ir.config_parameter",
    "ir.mail_server",
    "fetchmail.server",
    "res.users.apikeys",
    "auth_totp.device",
    "auth.passkey.key",
    "iap.account",
    "payment.provider",
    "payment.token",
    "account.online.link",
    "account.online.account",
    "account_edi_proxy_client.user",
    "certificate.certificate",
    "certificate.key",
    "social.account",
)


class McpEnabledModel(models.Model):
    _inherit = "mcp.enabled.model"

    no_access = fields.Boolean(
        string="No Access",
        default=False,
        help="Blocks every MCP access to this model, whatever the other settings. "
        "A model without any MCP configuration is readable by default (the Odoo "
        "access rights of the user still apply).",
    )

    @api.onchange("no_access")
    def _onchange_no_access(self):
        if self.no_access:
            self.update({"allow_" + op: False for op in OPERATIONS})
            self.allow_method_calls = False

    # ------------------------------------------------------------------
    # Règle d'accès : configuration explicite, sinon lecture par défaut
    # ------------------------------------------------------------------
    @api.model
    def _mcp_get_config(self, model_name):
        """Configuration active d'un modèle (vide si aucune)."""
        return self.search(
            [("model_name", "=", model_name), ("active", "=", True)], limit=1
        )

    @api.model
    def _mcp_is_default_readable(self, model_name):
        """Un modèle non configuré est lisible s'il est stocké en base.

        Exclus : modèles inconnus, abstraits, transitoires (assistants) et les
        modèles internes du serveur MCP (``mcp.*`` : jetons, journaux, réglages).
        """
        if (
            not model_name
            or model_name.startswith("mcp.")
            or model_name not in self.env
        ):
            return False
        model = self.env[model_name]
        return not (model._abstract or model._transient)

    @api.model
    @tools.ormcache("model_name")
    def is_model_enabled(self, model_name):
        config = self._mcp_get_config(model_name)
        if config:
            return not config.no_access
        return self._mcp_is_default_readable(model_name)

    @api.model
    @tools.ormcache("model_name", "operation")
    def check_model_operation_enabled(self, model_name, operation):
        if operation not in OPERATIONS:
            raise ValidationError(
                _("Invalid operation: %(operation)s", operation=operation)
            )
        return self._mcp_operations(model_name).get(operation, False)

    @api.model
    @tools.ormcache("model_name")
    def is_method_call_enabled(self, model_name):
        config = self._mcp_get_config(model_name)
        return bool(config and not config.no_access and config.allow_method_calls)

    @api.model
    def _mcp_operations(self, model_name):
        """Opérations permises sur un modèle ; dictionnaire vide si bloqué."""
        config = self._mcp_get_config(model_name)
        if config:
            if config.no_access:
                return {}
            return {op: bool(config["allow_" + op]) for op in OPERATIONS}
        if self._mcp_is_default_readable(model_name):
            return {op: op == "read" for op in OPERATIONS}
        return {}

    @api.model
    def _mcp_effective_models(self, user_env):
        """Modèles accessibles par MCP pour l'utilisateur de ``user_env``.

        Même format que ``controllers.utils.get_enabled_models`` du module d'origine.
        Les modèles configurés (non bloqués) sont toujours listés ; les modèles lus
        par défaut ne le sont que si l'utilisateur a le droit de les lire, pour ne
        pas proposer à l'IA des centaines de modèles inutilisables.
        """
        configs = self.search([("active", "=", True)])
        configured = {config.model_name: config for config in configs}
        entries = {}
        for model_name in self.env.registry:
            config = configured.get(model_name)
            if config:
                if not config.no_access:
                    entries[model_name] = self._mcp_operations(model_name)
            elif self._mcp_is_default_readable(model_name) and self._mcp_user_can_read(
                user_env, model_name
            ):
                entries[model_name] = {op: op == "read" for op in OPERATIONS}
        names = {
            ir_model.model: ir_model.name
            for ir_model in self.env["ir.model"].search(
                [("model", "in", list(entries))]
            )
        }
        return [
            {
                "model": model_name,
                "name": names[model_name],
                "operations": entries[model_name],
            }
            for model_name in sorted(entries)
            if model_name in names
        ]

    @api.model
    def _mcp_user_can_read(self, user_env, model_name):
        try:
            return user_env[model_name].has_access("read")
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Modèles bloqués à l'installation
    # ------------------------------------------------------------------
    @api.model
    def _mcp_seed_blocked_models(self):
        """Crée une configuration « No Access » pour les modèles sensibles installés.

        Appelé à chaque installation ou mise à jour du module : un modèle déjà traité
        (mémorisé dans un paramètre système) n'est plus jamais touché, ce qui respecte
        une configuration modifiée ou supprimée ensuite par un administrateur. Un
        modèle apparu avec une nouvelle application est bloqué à la mise à jour
        suivante.
        """
        params = self.env["ir.config_parameter"].sudo()
        done = {
            name for name in (params.get_param(SEEDED_PARAM) or "").split(",") if name
        }
        for model_name in BLOCKED_MODELS:
            if model_name in done:
                continue
            ir_model = (
                self.env["ir.model"]
                .sudo()
                .search([("model", "=", model_name)], limit=1)
            )
            if not ir_model:
                continue
            exists = (
                self.sudo()
                .with_context(active_test=False)
                .search_count([("model_id", "=", ir_model.id)])
            )
            if not exists:
                vals = {
                    "model_id": ir_model.id,
                    "no_access": True,
                    "notes": _(
                        "Blocked at installation by MCP Server – Security and Access "
                        "Upgrade: this model holds secrets or credentials."
                    ),
                }
                vals.update({"allow_" + op: False for op in OPERATIONS})
                self.sudo().create(vals)
            done.add(model_name)
        params.set_param(SEEDED_PARAM, ",".join(sorted(done)))

    # ------------------------------------------------------------------
    # Réglages ajoutés (paramètres système, mis en cache comme ceux d'origine)
    # ------------------------------------------------------------------
    @api.model
    def _mcp_bool_param(self, key, default):
        value = self.env["ir.config_parameter"].sudo().get_param(PARAM_PREFIX + key)
        if value is False:
            return default
        return value == "True"

    @api.model
    @tools.ormcache()
    def _mcp_dcr_allowed(self):
        return self._mcp_bool_param("allow_oauth_dcr", True)

    @api.model
    @tools.ormcache()
    def _mcp_external_chatter_allowed(self):
        return self._mcp_bool_param("allow_external_chatter_messages", False)

    @api.model
    @tools.ormcache()
    def _mcp_download_links_allowed(self):
        return self._mcp_bool_param("allow_attachment_download_links", True)
