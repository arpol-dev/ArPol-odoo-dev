======================================
MCP Server – Security and Access Upgrade
======================================

Extends the **MCP Server** add-on (``mcp_server``, much. Consulting, Odoo Apps Store,
OPL-1) by inheritance only: the add-on code is neither copied nor modified, so this module
can be published under LGPL-3. The add-on itself must be obtained from the Odoo Apps Store.

Hardened defaults
=================

At installation, if the administrator has not set them yet:

* OAuth 2.1 login is **off** (``mcp_server.enable_oauth``);
* rate limiting is **on** (``mcp_server.enable_rate_limiting``).

New settings (Settings > MCP Server)
====================================

* **Allow Dynamic Client Registration** (on): when off, ``/mcp/oauth/register`` answers
  HTTP 404 and is removed from the OAuth discovery document; only OAuth clients created
  by an administrator can connect.
* **Allow Chatter Comments to Partners** (off): when off, the ``post_message`` tool only
  posts internal notes, without notifying followers or contacts.
* **Allow Attachment Download Links** (on): when off, ``read_attachment`` never creates
  download links usable without an Odoo login.

Model access
============

* A model **without MCP configuration is readable** through MCP. The Odoo access rights,
  record rules and field groups of the user still apply. Write, create, delete and method
  calls stay disabled.
* A configuration has five settings: **No Access**, **Allow Read**, **Allow Create**,
  **Allow Update**, **Allow Delete** (plus the add-on's *Allow Method Calls*). *No Access*
  blocks the model whatever the other settings. An archived configuration is ignored.
* Transient and abstract models, and the add-on's own ``mcp.*`` models, are never readable
  by default.
* Models holding secrets or credentials (system parameters, mail servers, API keys,
  two-factor devices, payment providers and tokens, bank synchronization, certificates…)
  receive a *No Access* configuration at installation, and at the next update for an
  application installed later. A configuration changed or deleted by an administrator is
  never recreated.
* The ``list_models`` tool and the ``/mcp/models`` REST route list the configured models
  and the models readable by default that the user can read.

Credits
=======

* ArPol – Armand Polmard (https://arpol.fr)
* Security defaults inspired by the hardening published by MPI GmbH; reimplemented, no
  code reused.
