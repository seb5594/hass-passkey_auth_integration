"""ConfigFlow and OptionsFlow for Passkey / WebAuthn Auth Provider."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers.network import get_url

try:
    from homeassistant.helpers import selector
except ImportError:  # Older Core versions retain the same enum dropdown via vol.In.
    selector = None

from .const import (
    AUTHENTICATOR_MODE_ALL,
    AUTHENTICATOR_MODE_EXTERNAL_KEYS,
    CONF_ALLOWED_ORIGINS,
    CONF_AUTHENTICATOR_MODE,
    CONF_REQUIRE_USER_VERIFICATION,
    CONF_RP_ID,
    CONF_RP_NAME,
    DEFAULT_AUTHENTICATOR_MODE,
    DEFAULT_RP_NAME,
    DOMAIN,
)


def _infer_defaults(hass: Any) -> tuple[str, str]:
    try:
        url = get_url(hass, allow_internal=False, allow_external=True)
    except Exception:  # noqa: BLE001 - try the internal URL fallback if lookup fails
        try:
            url = get_url(hass, allow_internal=True, allow_external=True)
        except Exception:  # noqa: BLE001 - retain a safe local default on any failure
            url = "https://homeassistant.local:8123"
    parsed = urlparse(url)
    rp_id = parsed.hostname or "homeassistant.local"
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else url
    return rp_id, origin


def _authenticator_selector() -> Any:
    """Build the authenticator selector, including on older Core releases."""
    if (
        selector is None
        or not hasattr(selector, "SelectSelector")
        or not hasattr(selector, "SelectSelectorConfig")
        or not hasattr(selector, "SelectSelectorMode")
        or not hasattr(selector.SelectSelectorMode, "DROPDOWN")
    ):
        return vol.In((AUTHENTICATOR_MODE_ALL, AUTHENTICATOR_MODE_EXTERNAL_KEYS))

    options = [AUTHENTICATOR_MODE_ALL, AUTHENTICATOR_MODE_EXTERNAL_KEYS]
    config = {
        "options": options,
        "mode": selector.SelectSelectorMode.DROPDOWN,
        "translation_key": CONF_AUTHENTICATOR_MODE,
    }
    try:
        return selector.SelectSelector(selector.SelectSelectorConfig(**config))
    except (vol.Invalid, TypeError):
        # Older Core versions validate selector options against a schema that
        # predates translation_key. Use explicit labels there; current versions
        # continue to get translated labels from the integration translations.
        legacy_config = {
            "options": [
                {"value": AUTHENTICATOR_MODE_ALL, "label": "Allow all passkeys"},
                {
                    "value": AUTHENTICATOR_MODE_EXTERNAL_KEYS,
                    "label": "External security keys only",
                },
            ],
            "mode": selector.SelectSelectorMode.DROPDOWN,
        }
        return selector.SelectSelector(selector.SelectSelectorConfig(**legacy_config))


def _build_schema(defaults: dict[str, Any]) -> vol.Schema:
    authenticator_mode = _authenticator_selector()
    return vol.Schema(
        {
            vol.Required(CONF_RP_ID, default=defaults.get(CONF_RP_ID, "")): str,
            vol.Required(
                CONF_RP_NAME, default=defaults.get(CONF_RP_NAME, DEFAULT_RP_NAME)
            ): str,
            vol.Required(
                CONF_ALLOWED_ORIGINS, default=defaults.get(CONF_ALLOWED_ORIGINS, "")
            ): str,
            vol.Optional(
                CONF_REQUIRE_USER_VERIFICATION,
                default=defaults.get(CONF_REQUIRE_USER_VERIFICATION, False),
            ): bool,
            vol.Optional(
                CONF_AUTHENTICATOR_MODE,
                default=defaults.get(
                    CONF_AUTHENTICATOR_MODE, DEFAULT_AUTHENTICATOR_MODE
                ),
            ): authenticator_mode,
        }
    )


def _validate_inputs(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    rp_id = user_input[CONF_RP_ID].strip()
    if not rp_id or "://" in rp_id or "/" in rp_id or ":" in rp_id:
        errors[CONF_RP_ID] = "invalid_rp_id"

    origins = [
        o.strip() for o in user_input[CONF_ALLOWED_ORIGINS].split(",") if o.strip()
    ]
    if not origins or not all(
        o.startswith(("https://", "http://localhost")) for o in origins
    ):
        errors[CONF_ALLOWED_ORIGINS] = "invalid_origin"
    return errors


class PasskeyAuthConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle initial setup of Passkey / WebAuthn Auth Provider."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")

        default_rp_id, default_origin = _infer_defaults(self.hass)
        defaults = {
            CONF_RP_ID: default_rp_id,
            CONF_RP_NAME: DEFAULT_RP_NAME,
            CONF_ALLOWED_ORIGINS: default_origin,
            CONF_REQUIRE_USER_VERIFICATION: False,
            CONF_AUTHENTICATOR_MODE: DEFAULT_AUTHENTICATOR_MODE,
        }

        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_inputs(user_input)
            if not errors:
                return self.async_create_entry(
                    title=f"Passkey Auth ({user_input[CONF_RP_ID].strip()})",
                    data={
                        CONF_RP_ID: user_input[CONF_RP_ID].strip(),
                        CONF_RP_NAME: user_input[CONF_RP_NAME].strip(),
                        CONF_ALLOWED_ORIGINS: user_input[CONF_ALLOWED_ORIGINS].strip(),
                        CONF_REQUIRE_USER_VERIFICATION: bool(
                            user_input.get(CONF_REQUIRE_USER_VERIFICATION, False)
                        ),
                        CONF_AUTHENTICATOR_MODE: user_input.get(
                            CONF_AUTHENTICATOR_MODE, DEFAULT_AUTHENTICATOR_MODE
                        ),
                    },
                )
            defaults.update(user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(defaults),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> PasskeyAuthOptionsFlow:
        return PasskeyAuthOptionsFlow(config_entry)


class PasskeyAuthOptionsFlow(config_entries.OptionsFlow):
    """Allow editing Relying Party ID, origins, or UV requirement after setup."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        defaults = {**self._entry.data, **self._entry.options}
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_inputs(user_input)
            if not errors:
                return self.async_create_entry(title="", data=user_input)
            defaults.update(user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(defaults),
            errors=errors,
        )
