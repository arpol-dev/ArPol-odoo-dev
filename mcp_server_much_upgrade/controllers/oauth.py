import json

from odoo import http
from odoo.http import Response, request

from odoo.addons.mcp_server.controllers.oauth_server import (
    OAuthFlowController,
    OAuthMetadataController,
)


def _dcr_allowed():
    return request.env["mcp.enabled.model"].sudo()._mcp_dcr_allowed()


class OAuthMetadataControllerUpgrade(OAuthMetadataController):
    @http.route()
    def authorization_server_metadata(self, **kwargs):
        response = super().authorization_server_metadata(**kwargs)
        # Inscription dynamique désactivée : l'adresse n'est plus annoncée aux clients.
        if response.status_code == 200 and not _dcr_allowed():
            metadata = json.loads(response.get_data())
            metadata.pop("registration_endpoint", None)
            response.set_data(json.dumps(metadata))
        return response


class OAuthFlowControllerUpgrade(OAuthFlowController):
    @http.route()
    def register(self, **kwargs):
        if not _dcr_allowed():
            return Response(status=404)
        return super().register(**kwargs)
