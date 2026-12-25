import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.addons.maintenance_sw_discovery.models import discovery_tools as tools

SERVICE_KINDS = ("systemd", "docker")
SUMMARY_SERVICE = "[infra] Service in error: %s"


class MaintenanceInfraPush(models.AbstractModel):
    """Receives the nightly push of a server: its discover.sh inventory and its services.

    The payload is ``{"inventory": <discover.sh JSON object>, "services": [...]}``. The
    inventory goes through the discovery importer, so it is applied exactly like a manual
    import, but only for a server already imported (the machine identity of the payload must be
    the discovery key of the server enrolled by the token). Nothing is created by a push.
    """

    _name = "maintenance.infra.push"
    _description = "Infrastructure Push"

    @api.model
    def receive(self, equipment, payload):
        if not isinstance(payload, dict):
            raise UserError(_("The payload must be a JSON object."))
        inventory = payload.get("inventory")
        services = payload.get("services") or []
        if not isinstance(services, list):
            raise UserError(_("The services must be a list."))
        Importer = self.env["maintenance.discovery.importer"]
        data = Importer._load(inventory)
        _mid, _hostname, root_key = tools.machine_ids(data)
        if not equipment.discovery_key or root_key != equipment.discovery_key:
            raise UserError(_(
                "The machine identity of the inventory is not the one of this server."
            ))
        services = [self._check_service(item) for item in services]
        with self.env.cr.savepoint():
            root = Importer._apply(json.dumps(data), host=equipment.physical_host_id,
                                   customer=equipment.customer_id)
            root = root.sudo()
            self._sync_services(root, services)
            root.infra_last_push = fields.Datetime.now()
            root._infra_check_alerts()
        return self._server_summary(root)

    @api.model
    def _server_summary(self, root):
        """What the server gets back: its state, its Odoo versions, images and databases.
        A database without a customer is reported with an empty customer."""
        inside = self.env["maintenance.equipment"].search([("id", "child_of", root.id)])
        databases = self.env["maintenance.odoo.database"].search([("equipment_id", "in", inside.ids)])
        services = root.infra_service_ids
        return {
            "equipment_id": root.id,
            "name": root.name,
            "services": [
                {"kind": s.kind, "name": s.name, "state": s.state, "raw_state": s.raw_state}
                for s in services
            ],
            "services_in_error": len(services.filtered(lambda s: s.state == "error")),
            "odoo_versions": sorted({
                e.software_version_id.display_name for e in inside
                if e.software_version_id and e.software_version_id.product_id.name == "Odoo"
            }),
            "images": sorted({e.docker_image_id.display_name for e in inside if e.docker_image_id}),
            "databases": [{
                "name": database.name,
                "equipment": database.equipment_id.name,
                "customer": database.customer_id.name or "",
                "modules": database.module_count,
            } for database in databases.sorted("name")],
        }

    @api.model
    def _check_service(self, item):
        if not isinstance(item, dict):
            raise UserError(_("Each service must be a JSON object."))
        kind = item.get("kind")
        name = (item.get("name") or "").strip()
        if kind not in SERVICE_KINDS or not name:
            raise UserError(_("A service needs a kind (systemd or docker) and a name."))
        raw_state = str(item.get("state") or "")
        return {
            "kind": kind,
            "name": name,
            "raw_state": raw_state,
            "detail": str(item.get("detail") or "")[:250],
            "state": self.env["maintenance.infra.service"].service_state(kind, raw_state),
        }

    @api.model
    def _sync_services(self, equipment, services):
        """Services of the server are replaced by the reported ones; the ones that disappeared
        leave with their alert."""
        Service = self.env["maintenance.infra.service"].sudo()
        now = fields.Datetime.now()
        reported = {(s["kind"], s["name"]) for s in services}
        for existing in equipment.infra_service_ids:
            if (existing.kind, existing.name) not in reported:
                equipment._infra_resolve_alert(SUMMARY_SERVICE % existing.name)
                existing.unlink()
        for service in services:
            record = equipment.infra_service_ids.filtered(
                lambda s, k=service["kind"], n=service["name"]: s.kind == k and s.name == n
            )
            values = dict(service, last_check=now)
            values.pop("kind")
            values.pop("name")
            if record:
                record.write(values)
            else:
                Service.create(dict(service, equipment_id=equipment.id, last_check=now))
