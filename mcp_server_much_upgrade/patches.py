"""Listes de modèles du module d'origine, alignées sur la règle « lecture par défaut ».

Les fonctions ``get_enabled_models`` et ``get_model_allowed_operations`` de
``mcp_server.controllers.utils`` lisent directement les enregistrements de configuration
au lieu de passer par les méthodes du modèle ``mcp.enabled.model`` : elles ignoreraient
les modèles lisibles par défaut (outil ``list_models``, routes REST ``/mcp/models``).
Elles sont donc enveloppées au chargement du module. L'enveloppe ne change rien pour une
base où ce module n'est pas installé (même serveur, plusieurs bases).
"""

import logging

from odoo.addons.mcp_server.controllers import utils as mcp_utils

_logger = logging.getLogger(__name__)


def _upgrade_installed(env):
    try:
        return "no_access" in env["mcp.enabled.model"]._fields
    except KeyError:
        return False


def _wrap_get_enabled_models(original):
    def get_enabled_models(env):
        if not _upgrade_installed(env):
            return original(env)
        if not mcp_utils.is_mcp_enabled():
            return []
        try:
            return env["mcp.enabled.model"].sudo()._mcp_effective_models(env)
        except Exception:
            _logger.exception("MCP: unable to list the accessible models")
            return []

    get_enabled_models._mcp_much_upgrade = True
    return get_enabled_models


def _wrap_get_model_allowed_operations(original):
    def get_model_allowed_operations(env, model_name):
        if not _upgrade_installed(env):
            return original(env, model_name)
        if not mcp_utils.is_mcp_enabled():
            return {}
        try:
            model_name = mcp_utils.sanitize_model_name(model_name)
        except ValueError:
            return {}
        return env["mcp.enabled.model"].sudo()._mcp_operations(model_name)

    get_model_allowed_operations._mcp_much_upgrade = True
    return get_model_allowed_operations


if not getattr(mcp_utils.get_enabled_models, "_mcp_much_upgrade", False):
    mcp_utils.get_enabled_models = _wrap_get_enabled_models(
        mcp_utils.get_enabled_models
    )
if not getattr(mcp_utils.get_model_allowed_operations, "_mcp_much_upgrade", False):
    mcp_utils.get_model_allowed_operations = _wrap_get_model_allowed_operations(
        mcp_utils.get_model_allowed_operations
    )
