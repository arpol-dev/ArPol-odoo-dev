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

    user_ids = fields.Many2many(
        "res.users",
        "mcp_enabled_model_user_rel",
        "config_id",
        "user_id",
        string="Users",
        domain=[("share", "=", False)],
        help="Users this rule applies to. Leave empty to apply the rule to every "
        "user. A model can have several rules: the rights of all the rules that "
        "apply to a user add up (except No Access, which always wins).",
    )

    # Le module d'origine impose une seule configuration par modèle (UNIQUE(model_id)) :
    # impossible alors d'avoir une règle générale et des règles par utilisateur. Une
    # contrainte se remplace par son nom : la définition ci-dessous annule l'unicité
    # (CHECK sans effet, la colonne est déjà obligatoire). L'unicité de la règle
    # « tout le monde » est reprise par ``_check_single_global_rule``.
    _sql_constraints = [
        (
            "unique_model",
            "CHECK(model_id IS NOT NULL)",
            "A model configuration needs a model.",
        )
    ]

    @api.constrains("model_id", "active", "user_ids")
    def _check_single_global_rule(self):
        """Une seule règle active « tout le monde » par modèle, comme avant."""
        for record in self.filtered(lambda rec: rec.active and not rec.user_ids):
            others = self.with_context(active_test=False).search_count(
                [
                    ("id", "!=", record.id),
                    ("model_id", "=", record.model_id.id),
                    ("active", "=", True),
                    ("user_ids", "=", False),
                ]
            )
            if others:
                raise ValidationError(
                    _(
                        "The model '%(name)s' already has a rule for all users. "
                        "Select the users this rule applies to, or edit the "
                        "existing rule.",
                        name=record.model_id.model,
                    )
                )

    @api.onchange("no_access")
    def _onchange_no_access(self):
        if self.no_access:
            self.update({"allow_" + op: False for op in OPERATIONS})
            self.allow_method_calls = False

    # ------------------------------------------------------------------
    # Règle d'accès : configurations de l'utilisateur, sinon lecture par défaut
    #
    # Les contrôles reçoivent l'environnement ``sudo()`` d'un environnement
    # utilisateur : ``sudo()`` garde l'identifiant de l'utilisateur, qui entre donc dans
    # la clé des caches ``ormcache`` (``self.env.uid``).
    # ------------------------------------------------------------------
    @api.model
    def _mcp_get_configs(self, model_name, user_id=None):
        """Configurations actives d'un modèle qui s'appliquent à un utilisateur.

        Une règle sans utilisateur s'applique à tout le monde ; une règle avec des
        utilisateurs ne s'applique qu'à eux. Vide si aucune règle ne concerne
        l'utilisateur (le modèle suit alors la règle par défaut).
        """
        user_id = user_id or self.env.uid
        return self.search(
            [
                ("model_name", "=", model_name),
                ("active", "=", True),
                "|",
                ("user_ids", "=", False),
                ("user_ids", "in", [user_id]),
            ]
        )

    @api.model
    def _mcp_default_rights(self):
        """Droits d'un modèle sans règle applicable : lecture seule."""
        return {op: op == "read" for op in OPERATIONS} | {"method_calls": False}

    @api.model
    def _mcp_combine_configs(self, configs):
        """Droits cumulés de plusieurs règles ; ``None`` si le modèle est bloqué.

        Les droits s'additionnent (un droit accordé par une règle suffit), sauf
        « No Access » : une règle de blocage applicable l'emporte sur toutes les
        autres, pour qu'une règle par utilisateur ne rouvre pas un modèle fermé à tous.
        """
        if any(config.no_access for config in configs):
            return None
        rights = {
            op: any(config["allow_" + op] for config in configs) for op in OPERATIONS
        }
        rights["method_calls"] = any(config.allow_method_calls for config in configs)
        return rights

    @api.model
    def _mcp_get_rights(self, model_name, user_id=None):
        """Droits MCP d'un utilisateur sur un modèle ; ``None`` si le modèle est bloqué.

        Aucune règle applicable : lecture seule si le modèle est lisible par défaut,
        sinon ``None``.
        """
        configs = self._mcp_get_configs(model_name, user_id)
        if configs:
            return self._mcp_combine_configs(configs)
        if self._mcp_is_default_readable(model_name):
            return self._mcp_default_rights()
        return None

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
    @tools.ormcache("model_name", "self.env.uid")
    def is_model_enabled(self, model_name):
        return self._mcp_get_rights(model_name) is not None

    @api.model
    @tools.ormcache("model_name", "operation", "self.env.uid")
    def check_model_operation_enabled(self, model_name, operation):
        if operation not in OPERATIONS:
            raise ValidationError(
                _("Invalid operation: %(operation)s", operation=operation)
            )
        return self._mcp_operations(model_name).get(operation, False)

    @api.model
    @tools.ormcache("model_name", "self.env.uid")
    def is_method_call_enabled(self, model_name):
        rights = self._mcp_get_rights(model_name)
        return bool(rights and rights["method_calls"])

    @api.model
    def _mcp_operations(self, model_name, user_id=None):
        """Opérations permises sur un modèle ; dictionnaire vide si bloqué."""
        rights = self._mcp_get_rights(model_name, user_id)
        if rights is None:
            return {}
        return {op: rights[op] for op in OPERATIONS}

    @api.model
    def _mcp_effective_models(self, user_env):
        """Modèles accessibles par MCP pour l'utilisateur de ``user_env``.

        Même format que ``controllers.utils.get_enabled_models`` du module d'origine.
        Les modèles dont une règle s'applique à l'utilisateur (non bloqués) sont
        toujours listés ; les modèles lus par défaut ne le sont que si l'utilisateur
        a le droit de les lire, pour ne pas proposer à l'IA des centaines de modèles
        inutilisables.
        """
        user_id = user_env.uid
        configured = {}
        for config in self.search([("active", "=", True)]):
            if not config.user_ids or user_id in config.user_ids.ids:
                configured[config.model_name] = (
                    configured.get(config.model_name, self.browse()) | config
                )
        entries = {}
        for model_name in self.env.registry:
            configs = configured.get(model_name)
            if configs:
                rights = self._mcp_combine_configs(configs)
                if rights is not None:
                    entries[model_name] = {op: rights[op] for op in OPERATIONS}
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
