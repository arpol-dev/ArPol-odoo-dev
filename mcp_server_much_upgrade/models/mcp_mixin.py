from odoo import _, api, models
from odoo.exceptions import UserError


class McpMixin(models.AbstractModel):
    _inherit = "mcp.mixin"

    # Les surcharges ci-dessous ne portent pas le décorateur ``mcp_tool`` : l'index
    # des outils du module d'origine retrouve la définition décorée plus haut dans le
    # MRO, et l'appel ``getattr`` aboutit à la méthode la plus dérivée, c'est-à-dire
    # ici. Le contrôle est fait avant tout traitement du module d'origine.

    def _mcp_gates(self):
        return self.env["mcp.enabled.model"].sudo()

    @api.model
    def post_message(
        self,
        model,
        record_id,
        body,
        subject=None,
        subtype="note",
        message_type="comment",
        partner_ids=None,
        attachment_ids=None,
        body_is_html=False,
    ):
        if not self._mcp_gates()._mcp_external_chatter_allowed():
            if subtype == "comment":
                raise UserError(
                    _(
                        "Chatter comments that notify followers are not allowed "
                        "through MCP: post an internal note (subtype 'note') "
                        "instead. An administrator can allow them in the MCP "
                        "Server settings."
                    )
                )
            if partner_ids:
                raise UserError(
                    _(
                        "Notifying contacts (partner_ids) is not allowed through MCP: "
                        "post the note without recipients. An administrator can allow "
                        "it in the MCP Server settings."
                    )
                )
        return super().post_message(
            model,
            record_id,
            body,
            subject=subject,
            subtype=subtype,
            message_type=message_type,
            partner_ids=partner_ids,
            attachment_ids=attachment_ids,
            body_is_html=body_is_html,
        )

    def _attachment_link_result(self, target, notice=None):
        if not self._mcp_gates()._mcp_download_links_allowed():
            raise UserError(
                _(
                    "Download links are disabled in the MCP Server settings: this "
                    "attachment can only be read inline."
                )
            )
        return super()._attachment_link_result(target, notice=notice)

    def _attachment_download_link(self, target):
        # Texte tronqué : le module d'origine ajoute un lien vers le fichier complet ;
        # quand les liens sont désactivés, aucun jeton n'est créé et le texte l'indique.
        if not self._mcp_gates()._mcp_download_links_allowed():
            return {
                "download_path": _(
                    "no link, download links are disabled in the MCP settings"
                ),
                "download_url": None,
                "expires_at": "-",
            }
        return super()._attachment_download_link(target)
