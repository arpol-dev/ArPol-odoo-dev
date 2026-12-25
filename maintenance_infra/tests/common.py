import json

from odoo.addons.maintenance_sw_discovery.tests.common import DiscoveryCase

PUSH_TOKEN = "test-push-token-0123456789"


class InfraCase(DiscoveryCase):
    """A server imported from the reference discovery, enrolled with PUSH_TOKEN."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Push = cls.env["maintenance.infra.push"]
        cls.Service = cls.env["maintenance.infra.service"]
        cls.Link = cls.env["maintenance.infra.link"]
        cls.customer = cls.env["res.partner"].create({"name": "Test Client Infra"})
        root = cls.Importer._apply(cls.reference(), customer=cls.customer)
        cls.server = root.sudo()
        cls.server.write({
            "infra_token_hash": cls.Equipment._hash_infra_token(PUSH_TOKEN),
            "infra_token_hint": PUSH_TOKEN[-4:],
        })

    def payload(self, services=None, inventory=None):
        return {
            "inventory": inventory if inventory is not None else self.reference(),
            "services": services if services is not None else [
                {"kind": "systemd", "name": "nginx", "state": "active", "detail": "running"},
                {"kind": "docker", "name": "myc_odoo-v18_1", "state": "running"},
            ],
        }

    @staticmethod
    def dump(payload):
        return json.dumps(payload)
