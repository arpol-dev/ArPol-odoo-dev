# maintenance_infra/__manifest__.py
# @author: Armand Polmard (contact@arpol.fr)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": "Maintenance - Infrastructure Links and Push",
    "version": "18.0.1.0.0",
    "summary": "Link tickets and tasks to the infrastructure; receive nightly server inventories",
    "description": """
Maintenance - Infrastructure Links and Push
===========================================

- A generic link from helpdesk tickets and project tasks to any infrastructure element (host,
  server, Odoo database, Odoo module, Docker image). The customer is read from the element.
- A receiving endpoint (POST /maintenance_infra/push, bearer token per server): a nightly
  read-only script (scripts/arpol-infra-push.sh) sends the discover.sh inventory and the state of
  the services of the server. The inventory is applied with the discovery importer (only for a
  server already imported once); the date of the last push is kept.
- Alerts (activities for the configured user): a service in error, or a server silent for more
  than 5 hours (parameter maintenance_infra.silence_hours).
""",
    "author": "Armand Polmard",
    "website": "https://arpol.fr",
    "category": "Manufacturing/Maintenance",
    "depends": [
        "maintenance_sw_discovery",
        "maintenance_sw_odoo",
        "maintenance_sw_docker",
        "helpdesk",
        "project",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_config_parameter.xml",
        "data/ir_cron.xml",
        "views/maintenance_infra_link_views.xml",
        "views/maintenance_infra_push_log_views.xml",
        "views/maintenance_equipment_views.xml",
        "views/maintenance_odoo_database_views.xml",
        "views/helpdesk_ticket_views.xml",
        "views/project_task_views.xml",
    ],
    "license": "AGPL-3",
    "installable": True,
    "application": False,
}
