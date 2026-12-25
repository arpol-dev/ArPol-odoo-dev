import json
import logging

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

_logger = logging.getLogger(__name__)


class MaintenanceInfraController(http.Controller):

    @http.route("/maintenance_infra/push", type="http", auth="none", methods=["POST"], csrf=False,
                readonly=False)
    def push(self, **kwargs):
        env = request.env(su=True)
        Log = env["maintenance.infra.push.log"]
        raw = request.httprequest.get_data(as_text=True)
        source = request.httprequest.remote_addr
        scheme, _sep, token = request.httprequest.headers.get("Authorization", "").partition(" ")
        equipment = env["maintenance.equipment"].find_by_infra_token(token.strip()) \
            if scheme == "Bearer" else env["maintenance.equipment"]
        if not equipment:
            Log.record(equipment, source, raw, 401, "refused", "Unknown or missing push token.")
            return self._reply(401, {"error": "Unknown or missing push token."})
        try:
            payload = json.loads(raw)
        except ValueError:
            message = "The body is not valid JSON."
            Log.record(equipment, source, raw, 400, "refused", message)
            return self._reply(400, {"error": message})
        try:
            result = env["maintenance.infra.push"].receive(equipment, payload)
        except UserError as error:
            message = str(error.args[0]) if error.args else "Refused."
            Log.record(equipment, source, raw, 422, "refused", message)
            return self._reply(422, {"error": message})
        except Exception:
            _logger.exception("Infrastructure push failed for equipment %s", equipment.id)
            message = "Internal error, see the server log."
            Log.record(equipment, source, raw, 500, "error", message)
            return self._reply(500, {"error": message})
        Log.record(equipment, source, raw, 200, "accepted",
                   f"{len(result['services'])} services, {result['services_in_error']} in error.")
        return self._reply(200, dict(result, ok=True))

    @staticmethod
    def _reply(status, body):
        return request.make_json_response(body, status=status)
