# mcp_server_much_upgrade/__manifest__.py
# @author: Armand Polmard (contact@arpol.fr)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "MCP Server – Security and Access Upgrade",
    "version": "18.0.1.2.0",
    "summary": "Hardened defaults and read-by-default model access for MCP Server",
    "description": """
MCP Server – Security and Access Upgrade
========================================

Extends the "MCP Server" add-on (technical name mcp_server, much. Consulting) without
modifying it:

* OAuth 2.1 login is off and rate limiting is on after installation;
* new settings: dynamic client registration, chatter comments to partners, attachment
  download links;
* model access: a model without MCP configuration is readable (Odoo access rights still
  apply), a configuration can block a model ("No Access") or grant read, write, create
  and delete;
* rules per user: a model configuration can be limited to selected users (no user
  means everyone); the rights of all the rules that apply to a user add up, except
  No Access which always wins;
* translation tools: get_record_translations and update_record_translations wrap the
  native Odoo translation methods, follow the read and write rights of the model and
  never write the source language;
* models holding secrets or credentials are blocked at installation.
""",
    "author": "ArPol",
    "website": "https://arpol.fr",
    "category": "Productivity",
    "license": "LGPL-3",
    "depends": ["mcp_server"],
    "data": [
        "data/mcp_blocked_models.xml",
        "views/mcp_enabled_model_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "auto_install": True,
    "installable": True,
}
