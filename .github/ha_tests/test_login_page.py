"""Unauthenticated passkey login entry points against real Home Assistant Core."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

from homeassistant.auth.models import Credentials
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.passkey_fido2_auth.const import DOMAIN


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
    assert "/passkey_fido2_auth_static/passkey-auth-login.js" in hass.data[
        "frontend_extra_module_url"
    ]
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
    assert 'handler: [DOMAIN, null]' in script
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
