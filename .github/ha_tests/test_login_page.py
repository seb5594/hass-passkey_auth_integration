"""Unauthenticated passkey login entry points against real Home Assistant Core."""

from __future__ import annotations

from math import ceil
from time import perf_counter
from unittest.mock import AsyncMock, Mock

from homeassistant.auth.models import Credentials
from homeassistant.components import frontend
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.passkey_fido2_auth.const import (
    DATA_REPOSITORY,
    DATA_WEBAUTHN,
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


async def _setup_integration(hass) -> MockConfigEntry:
    """Set up dependencies before registering the public login views."""
    # The matrix harness marks manifest dependencies as loaded. Initialize only
    # the runtime services used by the integration: setting up the full frontend
    # also starts onboarding analytics and unrelated external integrations.
    hass.data.setdefault("frontend_extra_module_url", set())
    components = hass.config.components
    for component in ("http", "auth"):
        # Core's _ComponentSet overrides discard() in some releases. Call the
        # base implementation and keep its bookkeeping sets in sync.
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
    extra_modules = hass.data["frontend_extra_module_url"]
    assert "/passkey_fido2_auth_static/passkey-auth-redirect.js" in extra_modules
    assert "/passkey_fido2_auth_static/passkey-auth-login.js" not in extra_modules
    return entry


async def test_login_page_is_available_before_authentication(hass, hass_client) -> None:
    """The login page is public so a signed-out browser can start WebAuthn."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get("/auth/passkey_fido2_auth")

    assert response.status == 200
    assert "Sign in with a passkey" in await response.text()


async def test_login_page_script_is_available_before_authentication(hass, hass_client) -> None:
    """Browsers can load the WebAuthn client script before starting an HA session."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get(
        "/passkey_fido2_auth_static/passkey-login-page.js"
    )

    assert response.status == 200
    assert "navigator.credentials" in await response.text()


async def test_global_passkey_redirect_script_is_public_and_lightweight(
    hass, hass_client
) -> None:
    """The standard auth page can redirect without loading login helpers globally."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get(
        "/passkey_fido2_auth_static/passkey-auth-redirect.js"
    )

    assert response.status == 200
    script = await response.text()
    assert "pick-auth-provider" in script
    assert "passkey_fido2_auth" in script
    assert len(script.encode("utf-8")) <= 1500


async def test_login_page_uses_the_compatible_home_assistant_flow_request(
    hass, hass_client
) -> None:
    """The login UI must use fields accepted by older Core login-flow endpoints."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get(
        "/passkey_fido2_auth_static/passkey-login-page.js"
    )

    assert response.status == 200
    script = await response.text()
    assert '"/auth/login_flow"' in script
    assert "buildLoginFlowRequest" in script
    assert 'response_type: "code"' not in script


async def test_android_asset_links_are_public_and_include_official_signing_keys(
    hass, hass_client
) -> None:
    """Android Credential Manager can verify the official Companion app on this RP domain."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get("/.well-known/assetlinks.json")

    assert response.status == 200
    assert response.content_type == "application/json"
    statements = await response.json()
    assert {item["target"]["package_name"] for item in statements} == {
        "io.homeassistant.companion.android",
        "io.homeassistant.companion.android.minimal",
    }
    assert all(
        "delegate_permission/common.get_login_creds" in item["relation"]
        for item in statements
    )


async def test_login_options_report_empty_credentials_without_auth(
    hass, hass_client
) -> None:
    """The public options endpoint gives a clear response before any key exists."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.post("/api/passkey_fido2_auth/login/options")

    assert response.status == 404
    assert (await response.json())["error"] == "no_credentials_registered"


async def test_login_options_throttle_when_challenge_capacity_is_full(
    hass, hass_client
) -> None:
    """The public endpoint rejects excess outstanding challenges with HTTP 429."""
    await _setup_integration(hass)
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    credential = StoredPasskeyCredential(
        credential_id="Y3JlZGVudGlhbC1pZA",
        public_key="cHVibGljLWtleQ",
        user_id="benchmark-user",
        username="benchmark-user",
        label="Performance test key",
    )
    await repository.async_add(credential)

    webauthn_service = hass.data[DOMAIN][DATA_WEBAUTHN]
    webauthn_service.challenges._max_pending = 1
    webauthn_service.begin_authentication([credential])

    client = await hass_client()
    response = await client.post("/api/passkey_fido2_auth/login/options")

    assert response.status == 429
    assert (await response.json())["error"] == "too_many_active_challenges"


async def test_auth_provider_starts_a_native_home_assistant_login_flow(
    hass, hass_client
) -> None:
    """The passkey provider must be selectable by HA's public login-flow endpoint."""
    await _setup_integration(hass)
    assert any(provider.type == DOMAIN for provider in hass.auth.auth_providers)

    client = await hass_client()
    client_id = str(client.make_url("/"))
    response = await client.post(
        "/auth/login_flow",
        json={
            "client_id": client_id,
            "redirect_uri": client_id,
            "handler": [DOMAIN, None],
        },
    )

    assert response.status == 200
    flow = await response.json()
    assert flow["type"] == "form"
    assert flow["handler"] == [DOMAIN, None]
    assert {field["name"] for field in flow["data_schema"]} == {
        "challenge_id",
        "assertion",
    }


async def test_auth_provider_reuses_credentials_asynchronously(hass) -> None:
    """Existing provider credentials are awaited before a passkey login completes."""
    await _setup_integration(hass)
    provider = hass.auth.get_auth_provider(DOMAIN, None)
    assert provider is not None

    credential = Credentials(
        auth_provider_type=DOMAIN,
        auth_provider_id=None,
        data={"user_id": "existing-user"},
    )
    provider.async_credentials = AsyncMock(return_value=[credential])
    provider.async_create_credentials = Mock()

    result = await provider.async_get_or_create_credentials(
        {"user_id": "existing-user"}
    )

    assert result is credential
    provider.async_credentials.assert_awaited_once()
    provider.async_create_credentials.assert_not_called()


async def test_setup_and_login_options_meet_performance_budgets(
    hass, hass_client, capsys
) -> None:
    """Guard Core responsiveness against integration setup and options regressions."""
    entry = await _setup_integration(hass)
    asset_url = "/passkey_fido2_auth_static/passkey-auth-redirect.js"
    setup_samples: list[float] = []

    for _ in range(3):
        assert await hass.config_entries.async_unload(entry.entry_id)
        if hasattr(frontend, "remove_extra_js_url"):
            assert asset_url not in hass.data["frontend_extra_module_url"]
        started = perf_counter()
        assert await hass.config_entries.async_setup(entry.entry_id)
        setup_samples.append((perf_counter() - started) * 1000)
        assert asset_url in hass.data["frontend_extra_module_url"]

    setup_p95 = sorted(setup_samples)[ceil(len(setup_samples) * 0.95) - 1]
    assert setup_p95 < 50, f"Passkey config-entry setup p95: {setup_p95:.2f} ms (limit 50 ms)"

    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    await repository.async_add(
        StoredPasskeyCredential(
            credential_id="Y3JlZGVudGlhbC1pZA",
            public_key="cHVibGljLWtleQ",
            user_id="benchmark-user",
            username="benchmark-user",
            label="Performance test key",
            transports=["usb", "nfc"],
        )
    )
    client = await hass_client()
    options_samples: list[float] = []
    for _ in range(30):
        started = perf_counter()
        response = await client.post("/api/passkey_fido2_auth/login/options")
        assert response.status == 200
        await response.json()
        options_samples.append((perf_counter() - started) * 1000)

    options_p95 = sorted(options_samples)[ceil(len(options_samples) * 0.95) - 1]
    with capsys.disabled():
        print(
            "Passkey performance: config-entry setup p95="
            f"{setup_p95:.2f} ms (3 reloads); login-options HTTP p95="
            f"{options_p95:.2f} ms (30 requests)"
        )
    assert options_p95 < 100, f"Login-options HTTP p95: {options_p95:.2f} ms (limit 100 ms)"
