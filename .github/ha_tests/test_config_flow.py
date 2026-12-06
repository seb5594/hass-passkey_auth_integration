"""Config flow checks executed against a genuine Home Assistant core."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.config_entries import SOURCE_USER

from custom_components.passkey_fido2_auth.const import (
    AUTHENTICATOR_MODE_ALL,
    AUTHENTICATOR_MODE_EXTERNAL_KEYS,
    CONF_AUTHENTICATOR_MODE,
    DOMAIN,
)
from custom_components.passkey_fido2_auth.infrastructure.credential_repository import (
    CredentialRepository,
)


async def test_user_flow_creates_entry_with_valid_rp_configuration(hass) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={
            "rp_id": "ha.example.com",
            "rp_name": "Home Assistant",
            "allowed_origins": "https://ha.example.com",
            "require_user_verification": False,
        },
    )

    assert result["type"] == "create_entry"
    assert result["title"] == "Passkey Auth (ha.example.com)"
    assert result["data"]["rp_id"] == "ha.example.com"
    assert result["data"]["allowed_origins"] == "https://ha.example.com"
    assert result["data"][CONF_AUTHENTICATOR_MODE] == AUTHENTICATOR_MODE_ALL


async def test_options_flow_saves_external_security_key_policy(hass) -> None:
    created = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={
            "rp_id": "ha.example.com",
            "rp_name": "Home Assistant",
            "allowed_origins": "https://ha.example.com",
            "require_user_verification": False,
        },
    )
    entry = created["result"]

    options = await hass.config_entries.options.async_init(entry.entry_id)
    assert options["type"] == "form"

    saved = await hass.config_entries.options.async_configure(
        options["flow_id"],
        user_input={
            "rp_id": "ha.example.com",
            "rp_name": "Home Assistant",
            "allowed_origins": "https://ha.example.com",
            "require_user_verification": False,
            CONF_AUTHENTICATOR_MODE: AUTHENTICATOR_MODE_EXTERNAL_KEYS,
        },
    )

    assert saved["type"] == "create_entry"
    assert saved["data"][CONF_AUTHENTICATOR_MODE] == AUTHENTICATOR_MODE_EXTERNAL_KEYS


async def test_user_flow_rejects_origin_without_secure_context(hass) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
        data={
            "rp_id": "ha.example.com",
            "rp_name": "Home Assistant",
            "allowed_origins": "http://ha.example.com",
            "require_user_verification": False,
        },
    )

    assert result["type"] == "form"
    assert result["errors"]["allowed_origins"] == "invalid_origin"


async def test_repository_imports_credentials_from_legacy_domain_store(
    hass, monkeypatch: pytest.MonkeyPatch
) -> None:
    from custom_components.passkey_fido2_auth.infrastructure import (
        credential_repository,
    )

    new_store = Mock()
    new_store.async_load = AsyncMock(return_value=None)
    new_store.async_save = AsyncMock()
    legacy_data = {
        "credentials": [
            {
                "credential_id": "legacy-id",
                "public_key": "legacy-public-key",
                "user_id": "home-assistant-user",
                "username": "sebastian",
                "label": "Existing YubiKey",
            }
        ]
    }
    legacy_store = Mock()
    legacy_store.async_load = AsyncMock(return_value=legacy_data)
    stores = [new_store, legacy_store]
    monkeypatch.setattr(credential_repository, "Store", Mock(side_effect=stores))

    repository = CredentialRepository(hass)
    await repository.async_load()

    credential = repository.get_by_credential_id("legacy-id")
    assert credential is not None
    assert credential.user_id == "home-assistant-user"
    new_store.async_save.assert_awaited_once()
    assert (
        new_store.async_save.await_args.args[0]["credentials"][0]["credential_id"]
        == "legacy-id"
    )
