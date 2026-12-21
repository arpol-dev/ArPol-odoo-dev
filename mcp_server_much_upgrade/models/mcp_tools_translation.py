import json

from odoo import _, api, models
from odoo.exceptions import UserError

from odoo.addons.mcp_server.models.mcp_mixin import mcp_tool


def _result(text, structured):
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": structured,
    }


class McpToolsTranslation(models.AbstractModel):
    """Outils de lecture et d'ajout de traductions (méthodes natives d'Odoo 18).

    ``update_record`` écrit dans la langue de l'utilisateur et ``call_model_method``
    refuse ``update_field_translations`` (méthode générique de l'ORM). Ces outils
    enveloppent les méthodes natives ``get_field_translations`` et
    ``update_field_translations`` sans ouvrir le reste de l'API : ils suivent les
    droits de lecture et d'écriture du modèle (donc les règles par utilisateur) et
    ne touchent jamais à la langue source.
    """

    _inherit = "mcp.mixin"

    # ------------------------------------------------------------------
    # Contrôles communs
    # ------------------------------------------------------------------
    @api.model
    def _translation_target(self, model, record_id, field, operation):
        """Enregistrement et champ visés, après les contrôles MCP de ``operation``."""
        model_rs = self._resolve_model(model)
        self._check_op(model, operation)
        record = self._browse_record_or_raise(model, model_rs, record_id)
        if not isinstance(field, str) or field not in record._fields:
            raise UserError(
                _(
                    "Invalid field '%(field)s' on model '%(model)s'",
                    field=field,
                    model=model,
                )
            )
        if not record._fields[field].translate:
            raise UserError(
                _(
                    "Field '%(field)s' of model '%(model)s' is not translatable.",
                    field=field,
                    model=model,
                )
            )
        return record

    @api.model
    def _translation_json_arg(self, value, name):
        """Les clients envoient parfois un objet ou une liste sous forme de texte."""
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError as err:
                raise UserError(_("'%s' must be valid JSON.", name)) from err
        return value

    # ------------------------------------------------------------------
    # get_record_translations
    # ------------------------------------------------------------------
    @mcp_tool(
        name="get_record_translations",
        title="Get Record Translations",
        description=(
            "List the translations of a translatable field of a record, in every "
            "installed language (or only 'langs'). Each entry has 'lang', 'source' "
            "(the original text) and 'value' (its translation; for a simple field, "
            "the original text while it is not translated, for a field translated "
            "by terms, empty). Fields translated by terms (most HTML fields) list "
            "one term of the original text per entry: use these terms as keys in "
            "update_record_translations. Otherwise 'source' is the whole original "
            "value. Runs as the calling "
            "user, so Odoo's access rights and record rules apply."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "model": {
                    "type": "string",
                    "description": "Technical model name (e.g. 'mail.template').",
                },
                "record_id": {
                    "type": "integer",
                    "description": "The record ID.",
                },
                "field": {
                    "type": "string",
                    "description": "Translatable field name (e.g. 'subject').",
                },
                "langs": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Language codes to list (e.g. ['fr_FR']). "
                    "Default: every installed language.",
                },
            },
            "required": ["model", "record_id", "field"],
            "additionalProperties": False,
        },
        operation="read",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
    @api.model
    def get_record_translations(self, model, record_id, field, langs=None):
        """Traductions d'un champ, telles que les renvoie ``get_field_translations``."""
        record = self._translation_target(model, record_id, field, "read")
        langs = self._translation_json_arg(langs, "langs")
        if langs is not None and (
            not isinstance(langs, list)
            or not all(isinstance(code, str) for code in langs)
        ):
            raise UserError(_("'langs' must be a list of language codes."))
        record.check_access("read")
        record.check_field_access_rights("read", [field])
        translations, context = record.get_field_translations(field, langs or None)
        message = _(
            "%(count)s translation entries for %(model)s %(id)s, field '%(field)s'",
            count=len(translations),
            model=model,
            id=record.id,
            field=field,
        )
        structured = {
            "model": model,
            "record_id": record.id,
            "field": field,
            "terms_based": bool(context.get("translation_show_source")),
            "translations": translations,
            "message": message,
        }
        text = "\n".join(
            [message]
            + [
                "[%s] %s => %s" % (entry["lang"], entry["source"], entry["value"])
                for entry in translations
            ]
        )
        return _result(text, structured)

    # ------------------------------------------------------------------
    # update_record_translations
    # ------------------------------------------------------------------
    @api.model
    def _check_translations_payload(self, record, field, translations):
        """Valide ``translations`` ; la langue source n'est jamais acceptée."""
        if not isinstance(translations, dict) or not translations:
            raise UserError(
                _("'translations' must be an object {language code: translation}.")
            )
        source_langs = {"en_US", record._get_base_lang()}
        refused = sorted(source_langs & set(translations))
        if refused:
            raise UserError(
                _(
                    "The source language (%s) cannot be written through the "
                    "translation tools: it would overwrite the original text. "
                    "Use update_record to change the original text.",
                    ", ".join(refused),
                )
            )
        by_terms = callable(record._fields[field].translate)
        for lang, value in translations.items():
            if not isinstance(lang, str) or not lang:
                raise UserError(_("Language codes must be non-empty strings."))
            if by_terms:
                if not isinstance(value, dict) or not value:
                    raise UserError(
                        _(
                            "For this field, the translations of '%s' must be an "
                            "object {original term: translated term}; get the "
                            "terms with get_record_translations.",
                            lang,
                        )
                    )
                for term, translated in value.items():
                    if translated not in (None, False) and not isinstance(
                        translated, str
                    ):
                        raise UserError(
                            _("The translation of a term must be a string: %s", term)
                        )
            elif value not in (None, False) and not isinstance(value, str):
                raise UserError(
                    _("The translation of '%s' must be a string (or null).", lang)
                )
        if (
            not by_terms
            and not record.with_context(lang=record._get_base_lang())[field]
        ):
            raise UserError(
                _(
                    "The original text of field '%s' is empty: write it first, "
                    "a translation needs a source.",
                    field,
                )
            )

    @mcp_tool(
        name="update_record_translations",
        title="Update Record Translations",
        description=(
            "Add or change the translations of a translatable field of a record "
            "without touching the source language (en_US), which is refused. "
            "'translations' is {language code: translation}: for a simple field "
            "the translation is a string (null removes it); for an HTML or text "
            "field it is {original term: translated term}, with the terms given "
            "by get_record_translations (a term must match the original text "
            "exactly). Which form applies is told by get_record_translations "
            "('terms_based'). The languages must be installed. Runs as the calling user, "
            "so Odoo's access rights and record rules apply."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "model": {
                    "type": "string",
                    "description": "Technical model name (e.g. 'mail.template').",
                },
                "record_id": {
                    "type": "integer",
                    "description": "The record ID to update.",
                },
                "field": {
                    "type": "string",
                    "description": "Translatable field name (e.g. 'body_html').",
                },
                "translations": {
                    "type": "object",
                    "description": (
                        'Simple field: {"fr_FR": "Bonjour"}. HTML or text field: '
                        '{"fr_FR": {"Hello": "Bonjour"}}.'
                    ),
                },
            },
            "required": ["model", "record_id", "field", "translations"],
            "additionalProperties": False,
        },
        operation="write",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
    @api.model
    def update_record_translations(self, model, record_id, field, translations):
        """Ajoute des traductions avec la méthode native ``update_field_translations``."""
        record = self._translation_target(model, record_id, field, "write")
        translations = self._translation_json_arg(translations, "translations")
        self._check_translations_payload(record, field, translations)
        # Copie : la méthode native modifie le dictionnaire reçu
        updated = record.update_field_translations(
            field, json.loads(json.dumps(translations))
        )
        if not updated:
            raise UserError(
                _(
                    "Nothing was updated: the field '%(field)s' of '%(model)s' "
                    "cannot be translated on this record.",
                    field=field,
                    model=model,
                )
            )
        message = _(
            "Successfully updated the translations (%(langs)s) of %(model)s %(id)s, "
            "field '%(field)s'",
            langs=", ".join(sorted(translations)),
            model=model,
            id=record.id,
            field=field,
        )
        return _result(
            message,
            {
                "success": True,
                "model": model,
                "record_id": record.id,
                "field": field,
                "languages": sorted(translations),
                "message": message,
            },
        )
