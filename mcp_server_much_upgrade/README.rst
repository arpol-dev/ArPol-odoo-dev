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

Rules per user
==============

* A configuration has a **Users** field. Empty: the rule applies to everyone (as before).
  Filled: only those users get these rights. There are no user groups, users are chosen
  one by one.
* A model can have **several rules**: one for everyone (at most one active) and any number
  of rules for chosen users. For a user, the rights of all the rules that apply to him
  **add up**: an operation is allowed if one of those rules allows it.
* **No Access always wins**: if a blocking rule applies to a user, nothing else can
  reopen the model for him. A blocking rule with chosen users blocks only them; a
  blocking rule for everyone (such as those created at installation) cannot be
  lifted by a rule for one user.
* A user to whom no rule applies falls back to the default: read only, within the Odoo
  access rights. A model whose only rules concern other users is therefore read only for
  him.
* Each person connects with their own OAuth login or API key, so the MCP rights follow
  the Odoo user who is calling. The rules never extend the Odoo access rights and record
  rules of the user: they only decide what MCP may do within them.
* Deleting the last user of a rule archives the rule, so that it does not turn into a rule
  for everyone. Archived rules are ignored.
* The rules are ordinary records (MCP > Models), not code: they can be reviewed and
  changed without a deployment.

Translation tools
=================

Two tools give MCP clients the native Odoo 18 translation methods, which
``update_record`` (writes in one language, the source one by default) and
``call_model_method`` (refuses the generic ORM methods) cannot reach:

* ``get_record_translations(model, record_id, field, langs)`` wraps
  ``get_field_translations``. Gated by the **read** right of the model.
* ``update_record_translations(model, record_id, field, translations)`` wraps
  ``update_field_translations``. Gated by the **write** right of the model, so it follows
  the model configuration and the rules per user. A read-only OAuth session does not see it.

The format depends on the field. Simple fields (``mail.template.subject`` and
``body_html``, translated as a whole): ``{"fr_FR": "text"}``, ``null`` removes the
translation. Fields translated by terms (most other HTML fields): ``{"fr_FR": {"original
term": "translated term"}}``; ``get_record_translations`` returns the terms
(``terms_based``).

* **The source language is never written**: ``en_US`` (and the base language of the record)
  is refused with an explicit error, and a translation of an empty original text is refused.
  Use ``update_record`` to change the original text.
* The languages must be installed. Odoo's access rights and record rules apply to the
  calling user. ``allow_method_calls`` is not needed and does not open
  ``update_field_translations`` in ``call_model_method``: only these two tools do.

Credits
=======

* ArPol – Armand Polmard (https://arpol.fr)
* Security defaults inspired by the hardening published by MPI GmbH; reimplemented, no
  code reused.
