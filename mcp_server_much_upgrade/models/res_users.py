import logging

from odoo import models

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = "res.users"

    def unlink(self):
        # Une règle MCP sans utilisateur s'applique à tout le monde. Quand on supprime
        # le dernier utilisateur d'une règle, la liaison disparaît avec lui : la règle
        # deviendrait générale et ouvrirait ses droits à tous. On l'archive avant.
        rules = (
            self.env["mcp.enabled.model"]
            .sudo()
            .with_context(active_test=False)
            .search([("user_ids", "in", self.ids)])
        )
        orphans = rules.filtered(lambda rule: not (rule.user_ids - self))
        if orphans:
            _logger.warning(
                "MCP: archiving the rules %s, whose only users are deleted",
                orphans.ids,
            )
            orphans.write({"active": False})
        return super().unlink()
