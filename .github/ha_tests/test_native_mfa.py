"""Native Home Assistant MFA module tests against Core's auth manager."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.passkey_fido2_auth.const import (
    DATA_MFA_MODULE,
    DATA_REPOSITORY,
    DOMAIN,
)
from custom_components.passkey_fido2_auth.domain import StoredPasskeyCredential


def _entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Passkey Auth (ha.example.com)",
        data={
            "rp_id": "ha.example.com",
            "rp_name": "Home Assistant",
            "allowed_origins": "https://ha.example.com",
            "require_user_verification": False,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def _setup_integration(hass) -> None:
    from homeassistant.setup import async_setup_component

    for component in ("http", "auth"):
        components = hass.config.components
        for attr in ("_all_components", "_top_level_components"):
            tracked = getattr(components, attr, None)
            if isinstance(tracked, set):
                set.discard(tracked, component)
        if isinstance(components, set):
            set.discard(components, component)
        else:
            components.discard(component)
        assert await async_setup_component(hass, component, {})

    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)


def _stored_credential(
    user, credential_id: str = "bWZhLXRlc3QtY3JlZGVudGlhbA"
) -> StoredPasskeyCredential:
    return StoredPasskeyCredential(
        credential_id=credential_id,
        public_key="dGVzdC1wdWJsaWMta2V5",
        user_id=user.id,
        username=user.name or "MFA test user",
        label="MFA test key",
    )


async def test_native_mfa_module_is_registered_and_can_be_enabled(hass) -> None:
    await _setup_integration(hass)

    module = hass.data[DOMAIN][DATA_MFA_MODULE]
    assert module is not None, "Native MFA must load on every supported Core release"
    assert module is hass.auth.get_auth_mfa_module(DOMAIN)
    assert module in hass.auth.auth_mfa_modules

    user = await hass.auth.async_create_user("Passkey MFA user")
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    await repository.async_add(_stored_credential(user))

    await hass.auth.async_enable_user_mfa(user, DOMAIN, {})

    assert await module.async_is_user_setup(user.id)
    assert await hass.auth.async_get_enabled_mfa(user) == {DOMAIN: "Passkey / WebAuthn"}

    first_credential = _stored_credential(user)
    assert (
        await module.async_remove_credential(first_credential.credential_id, user.id)
        == "protected"
    )
    second_credential = _stored_credential(user, "second-mfa-test-credential")
    await repository.async_add(second_credential)
    assert (
        await module.async_remove_credential(first_credential.credential_id, user.id)
        == "removed"
    )
    assert (
        await module.async_remove_credential(second_credential.credential_id, user.id)
        == "protected"
    )

    await hass.auth.async_disable_user_mfa(user, DOMAIN)
    assert not await module.async_is_user_setup(user.id)


async def test_homeassistant_password_login_uses_passkey_as_native_second_factor(
    hass, monkeypatch
) -> None:
    await _setup_integration(hass)

    user = await hass.auth.async_create_user("Passkey MFA flow user")
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    await repository.async_add(_stored_credential(user))

    module = hass.auth.get_auth_mfa_module(DOMAIN)
    passkey_provider = hass.auth.get_auth_provider(DOMAIN, None)
    password_provider = hass.auth.get_auth_provider("homeassistant", None)
    assert module is not None
    assert passkey_provider is not None
    if password_provider is None:
        from homeassistant.auth.providers import auth_provider_from_config

        password_provider = await auth_provider_from_config(
            hass, hass.auth._store, {"type": "homeassistant"}
        )
        hass.auth._providers[(password_provider.type, password_provider.id)] = (
            password_provider
        )
    assert password_provider is not None

    await password_provider.async_add_auth("mfa-flow-user", "correct horse")
    password_credentials = await password_provider.async_get_or_create_credentials(
        {"username": "mfa-flow-user"}
    )
    await hass.auth.async_link_user(user, password_credentials)
    await hass.auth.async_enable_user_mfa(user, DOMAIN, {})
    try:
        monkeypatch.setattr(
            passkey_provider,
            "async_verify_assertion",
            AsyncMock(return_value=user.id),
        )

        flow_result = await hass.auth.login_flow.async_init(
            ("homeassistant", None),
            context={"redirect_uri": "https://ha.example.com/?auth_callback=1"},
        )
        flow_result = await hass.auth.login_flow.async_configure(
            flow_result["flow_id"],
            {"username": "mfa-flow-user", "password": "correct horse"},
        )

        assert flow_result["type"] == "form"
        assert flow_result["step_id"] == "mfa"
        assert flow_result["description_placeholders"]["mfa_module_id"] == DOMAIN

        payload = json.dumps(
            {
                "challenge_id": "challenge-from-the-browser",
                "assertion": {"id": "bWZhLXRlc3QtY3JlZGVudGlhbA"},
            }
        )
        flow_result = await hass.auth.login_flow.async_configure(
            flow_result["flow_id"], {"passkey_response": payload}
        )

        assert flow_result["type"] == "create_entry"
        assert await module.async_validate(user.id, {"passkey_response": payload})
        assert not await module.async_validate(
            "another-user", {"passkey_response": payload}
        )
    finally:
        await hass.auth.async_disable_user_mfa(user, DOMAIN)


async def test_native_mfa_rejects_malformed_assertions_and_wrong_users(
    hass, monkeypatch
) -> None:
    """Malformed and cross-account assertions fail closed before MFA succeeds."""
    await _setup_integration(hass)
    module = hass.data[DOMAIN][DATA_MFA_MODULE]
    assert module is not None
    user = await hass.auth.async_create_user("Passkey MFA boundary user")

    verifier = AsyncMock(return_value=user.id)
    monkeypatch.setattr(module._auth_provider, "async_verify_assertion", verifier)
    malformed_payloads = [
        "not-json",
        "[]",
        "null",
        "{}",
        json.dumps({"assertion": {"id": "credential"}}),
        json.dumps({"challenge_id": "challenge"}),
        json.dumps({"challenge_id": 1, "assertion": {"id": "credential"}}),
        json.dumps({"challenge_id": "challenge", "assertion": []}),
        json.dumps({"challenge_id": "challenge", "assertion": {}}),
        json.dumps({"challenge_id": " ", "assertion": {"id": "credential"}}),
    ]

    assert not await module.async_validate(user.id, {})
    assert not await module.async_validate(user.id, {"passkey_response": None})
    for payload in malformed_payloads:
        assert not await module.async_validate(user.id, {"passkey_response": payload})
    verifier.assert_not_awaited()

    valid_payload = json.dumps(
        {
            "challenge_id": "challenge-id",
            "assertion": {"id": "credential"},
        }
    )
    assert await module.async_validate(user.id, {"passkey_response": valid_payload})
    verifier.assert_awaited_once_with("challenge-id", '{"id":"credential"}')

    verifier.return_value = "another-user"
    assert not await module.async_validate(user.id, {"passkey_response": valid_payload})
    verifier.return_value = None
    assert not await module.async_validate(user.id, {"passkey_response": valid_payload})


async def test_native_mfa_setup_requires_a_registered_passkey(hass) -> None:
    """Users cannot enable passkey MFA until a credential is present."""
    await _setup_integration(hass)
    module = hass.data[DOMAIN][DATA_MFA_MODULE]
    assert module is not None
    user = await hass.auth.async_create_user("Passkey MFA setup boundary")

    with pytest.raises(HomeAssistantError, match="Register a passkey"):
        await module.async_setup_user(user.id, {})

    assert not await module.async_is_user_setup(user.id)


async def test_native_mfa_state_survives_module_recreation(hass) -> None:
    """Enabled users remain enabled after reloading the integration module."""
    await _setup_integration(hass)
    module = hass.data[DOMAIN][DATA_MFA_MODULE]
    assert module is not None
    user = await hass.auth.async_create_user("Passkey MFA persistent user")
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    await repository.async_add(_stored_credential(user))
    await module.async_setup_user(user.id, {})

    from custom_components.passkey_fido2_auth.mfa_provider import (
        PasskeyMfaAuthModule,
    )

    reloaded = PasskeyMfaAuthModule(
        hass,
        {"type": DOMAIN, "name": "Passkey / WebAuthn"},
        repository,
        hass.auth.get_auth_provider(DOMAIN, None),
    )
    assert await reloaded.async_is_user_setup(user.id)


async def test_native_mfa_ignores_corrupted_persisted_user_data(
    hass, monkeypatch
) -> None:
    """Unexpected persisted shapes do not enable bogus or empty user IDs."""
    await _setup_integration(hass)
    module = hass.data[DOMAIN][DATA_MFA_MODULE]
    assert module is not None
    monkeypatch.setattr(
        module._store,
        "async_load",
        AsyncMock(return_value={"enabled_users": ["valid-user", "", None, 42]}),
    )
    assert await module.async_is_user_setup("valid-user")
    assert not await module.async_is_user_setup("42")
