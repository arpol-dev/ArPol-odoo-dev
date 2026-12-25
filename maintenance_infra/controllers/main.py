import json

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request


class MaintenanceInfraController(http.Controller):

    @http.route("/maintenance_infra/push", type="http", auth="none", methods=["POST"], csrf=False,
                readonly=False)
    def push(self, **kwargs):
        env = request.env(su=True)
        scheme, _sep, token = request.httprequest.headers.get("Authorization", "").partition(" ")
        equipment = env["maintenance.equipment"].find_by_infra_token(token.strip()) \
            if scheme == "Bearer" else env["maintenance.equipment"]
        if not equipment:
            return self._reply(401, {"error": "Unknown or missing push token."})
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True))
        except ValueError:
            return self._reply(400, {"error": "The body is not valid JSON."})
        try:
            result = env["maintenance.infra.push"].receive(equipment, payload)
        except UserError as error:
            return self._reply(422, {"error": str(error.args[0]) if error.args else "Refused."})
        return self._reply(200, dict(result, ok=True))

    @staticmethod
    def _reply(status, body):
        return request.make_json_response(body, status=status)
