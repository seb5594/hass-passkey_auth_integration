"""Unauthenticated passkey login entry points against real Home Assistant Core."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import threading
from math import ceil
from statistics import median
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

from homeassistant.auth.models import Credentials
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from tests_support.performance_reporting import report_performance_metric

from custom_components.passkey_fido2_auth.const import (
    DATA_REPOSITORY,
    DATA_WEBAUTHN,
    DOMAIN,
)
from custom_components.passkey_fido2_auth.domain import StoredPasskeyCredential
from custom_components.passkey_fido2_auth.http_views import PasskeyRegisterVerifyView

_PERFORMANCE_REPEAT_COUNT = 5
_LOGIN_PAIRS_PER_REPEAT = 100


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


def _reset_component_setup_state(hass, component: str) -> None:
    """Clear the matrix harness's loaded marker so Core setup actually runs."""
    components = hass.config.components
    # Core's _ComponentSet overrides discard() in some releases. Call the base
    # implementation and keep its bookkeeping sets in sync.
    for attr in ("_all_components", "_top_level_components"):
        tracked = getattr(components, attr, None)
        if isinstance(tracked, set):
            set.discard(tracked, component)
    if isinstance(components, set):
        set.discard(components, component)
    else:
        components.discard(component)


async def _setup_http_auth_dependencies(hass) -> None:
    """Initialize only services required by the auth API and integration."""
    # The matrix harness marks manifest dependencies as loaded. Initialize only
    # the runtime services used by the integration: setting up the full frontend
    # also starts onboarding analytics and unrelated external integrations.
    for component in ("http", "auth"):
        _reset_component_setup_state(hass, component)
        assert await async_setup_component(hass, component, {})


async def _setup_integration(hass) -> MockConfigEntry:
    """Set up dependencies before registering the public login views."""
    await _setup_http_auth_dependencies(hass)
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


async def test_webauthn_dependencies_are_loaded_lazily_in_the_executor(
    hass, monkeypatch, capsys
) -> None:
    """Cold WebAuthn imports run off-loop only after a passkey operation asks."""
    from custom_components.passkey_fido2_auth import webauthn_loader

    import_threads: list[int] = []
    original_import = webauthn_loader.import_module

    def record_import(name: str, package: str | None = None):
        import_threads.append(threading.get_ident())
        return original_import(name, package)

    monkeypatch.setattr(webauthn_loader, "import_module", record_import)
    await _setup_integration(hass)

    service = hass.data[DOMAIN][DATA_WEBAUTHN]
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    assert import_threads == []
    assert not service.is_loaded
    assert not repository.is_loaded

    import_started = perf_counter()
    first, second = await asyncio.gather(service.async_get(), service.async_get())
    cold_import_ms = (perf_counter() - import_started) * 1000

    assert first is second
    assert service.is_loaded
    assert import_threads and import_threads[0] != threading.get_ident()
    with capsys.disabled():
        report_performance_metric(
            "Passkey startup: deferred WebAuthn cold initialization="
            f"{cold_import_ms:.2f} ms (one first-use load; excluded from setup)"
        )


async def test_login_page_is_available_before_authentication(hass, hass_client) -> None:
    """The login page is public so a signed-out browser can start WebAuthn."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get("/auth/passkey_fido2_auth")

    assert response.status == 200
    assert "Sign in with a passkey" in await response.text()


async def test_login_page_script_is_available_before_authentication(
    hass, hass_client
) -> None:
    """Browsers can load the WebAuthn client script before starting an HA session."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get("/passkey_fido2_auth_static/passkey-login-page.js")

    assert response.status == 200
    assert "navigator.credentials" in await response.text()


async def test_core_authorize_page_contains_the_passkey_redirect(
    hass, hass_client, monkeypatch
) -> None:
    """Verify the bridge on Core's public authorize page throughout the matrix."""
    from homeassistant.components import frontend as frontend_component
    from homeassistant.components import http as http_component

    # Older Core versions start a real TCP listener as soon as the frontend is
    # set up. The compatibility harness blocks network sockets; the aiohttp
    # test client can serve the registered Core routes without that listener.
    if hasattr(http_component, "start_http_server_and_save_config"):
        monkeypatch.setattr(
            http_component,
            "start_http_server_and_save_config",
            AsyncMock(),
        )

    await _setup_http_auth_dependencies(hass)
    # Setting up the whole frontend also boots onboarding and analytics. Some
    # older Core pins require optional telemetry wheels that the isolated test
    # environment intentionally does not install. Set up only the Core modules
    # needed to register its real /auth/authorize route.
    assert await async_setup_component(hass, "websocket_api", {})
    assert await frontend_component.async_setup(hass, {})
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    patch = hass.data[DOMAIN].get("authorize_route_patch")
    authorize_routes = [
        (resource.canonical, [route.method for route in resource])
        for resource in hass.http.app.router.resources()
        if "authorize" in str(getattr(resource, "canonical", ""))
    ]
    assert patch is not None, authorize_routes
    assert patch["route"]._handler is patch["wrapper"]

    client = await hass_client()
    response = await client.get("/auth/authorize")

    assert response.status == 200
    assert response.content_type == "text/html"
    assert response.charset == "utf-8"
    assert "Content-Disposition" not in response.headers
    html = await response.text()
    assert (
        '<script src="/passkey_fido2_auth_static/passkey-auth-redirect.js" '
        "data-passkey-fido2-auth-bridge></script>"
    ) in html


async def test_login_page_uses_the_compatible_home_assistant_flow_request(
    hass, hass_client
) -> None:
    """The login UI must use fields accepted by older Core login-flow endpoints."""
    await _setup_integration(hass)

    client = await hass_client()
    response = await client.get("/passkey_fido2_auth_static/passkey-login-page.js")

    assert response.status == 200
    script = await response.text()
    assert '"/auth/login_flow"' in script
    assert "buildLoginFlowRequest" in script
    assert 'response_type: "code"' not in script


async def test_android_asset_links_are_public_and_include_official_signing_keys(
    hass, hass_client
) -> None:
    """Android Credential Manager can verify official Companion builds here."""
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
    assert hass.data[DOMAIN][DATA_REPOSITORY].is_loaded
    assert not hass.data[DOMAIN][DATA_WEBAUTHN].is_loaded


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

    webauthn_service = await hass.data[DOMAIN][DATA_WEBAUTHN].async_get()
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


async def test_auth_provider_links_passkeys_to_the_existing_user(hass) -> None:
    """The first passkey login must not create a duplicate Home Assistant user."""
    await _setup_integration(hass)
    user = await hass.auth.async_create_user("Existing Passkey User")
    provider = hass.auth.get_auth_provider(DOMAIN, None)
    assert provider is not None

    credentials = await provider.async_get_or_create_credentials({"user_id": user.id})

    assert credentials.is_new is False
    assert credentials.data["user_id"] == user.id
    assert await hass.auth.async_get_user_by_credentials(credentials) is user


async def test_passkey_login_flow_links_the_existing_user_and_supports_pkce(
    hass, hass_client, monkeypatch
) -> None:
    """Exercise native login on all Core versions and OAuth PKCE where available."""
    await _setup_integration(hass)
    from custom_components.passkey_fido2_auth.application import webauthn_service

    client = await hass_client()
    metadata_response = await client.get("/.well-known/oauth-authorization-server")
    metadata = await metadata_response.json() if metadata_response.status == 200 else {}
    pkce_supported = "S256" in metadata.get("code_challenge_methods_supported", [])

    user = await hass.auth.async_create_user("Passkey OAuth User")
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    stored_credential = StoredPasskeyCredential(
        credential_id="Y3JlZGVudGlhbC1pZA",
        public_key="cHVibGljLWtleQ",
        user_id=user.id,
        username=user.name or "Passkey OAuth User",
        label="OAuth test key",
    )
    await repository.async_add(stored_credential)

    service = await hass.data[DOMAIN][DATA_WEBAUTHN].async_get()
    challenge_id, _ = service.begin_authentication([stored_credential])
    verification_threads: list[int] = []

    def fake_verify_authentication(**_: object) -> SimpleNamespace:
        verification_threads.append(threading.get_ident())
        return SimpleNamespace(new_sign_count=1)

    monkeypatch.setattr(
        webauthn_service,
        "verify_authentication_response",
        fake_verify_authentication,
    )

    verifier = "A" * 43
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    client_id = str(client.make_url("/"))
    redirect_uri = str(client.make_url("/?auth_callback=1"))
    flow_payload = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "handler": [DOMAIN, None],
    }
    if pkce_supported:
        flow_payload.update(
            code_challenge=challenge,
            code_challenge_method="S256",
        )
    flow_response = await client.post(
        "/auth/login_flow",
        json=flow_payload,
    )
    assert flow_response.status == 200
    flow = await flow_response.json()

    login_response = await client.post(
        f"/auth/login_flow/{flow['flow_id']}",
        json={
            "client_id": client_id,
            "challenge_id": challenge_id,
            "assertion": json.dumps({"id": stored_credential.credential_id}),
        },
    )
    assert login_response.status == 200
    login_result = await login_response.json()
    assert login_result["type"] == "create_entry"
    assert verification_threads and verification_threads[0] != threading.get_ident()

    provider = hass.auth.get_auth_provider(DOMAIN, None)
    assert provider is not None
    assert any(
        credential.data.get("user_id") == user.id
        for credential in await provider.async_credentials()
    )
    if pkce_supported:
        token_response = await client.post(
            "/auth/token",
            data={
                "client_id": client_id,
                "grant_type": "authorization_code",
                "code": login_result["result"],
                "code_verifier": verifier,
            },
        )
        assert token_response.status == 200
        tokens = await token_response.json()
        access_token = hass.auth.async_validate_access_token(tokens["access_token"])
        if hasattr(access_token, "__await__"):
            access_token = await access_token
        assert access_token is not None
        assert access_token.user.id == user.id


async def test_passkey_registration_verification_uses_executor(
    hass, monkeypatch
) -> None:
    """WebAuthn attestation crypto must not block Home Assistant's event loop."""
    await _setup_integration(hass)
    from custom_components.passkey_fido2_auth.application import webauthn_service

    user = await hass.auth.async_create_user("Passkey Registration User")
    repository = hass.data[DOMAIN][DATA_REPOSITORY]
    service_loader = hass.data[DOMAIN][DATA_WEBAUTHN]
    service = await service_loader.async_get()
    challenge_id, _ = service.begin_registration(
        user_id=user.id,
        username=user.name or "Passkey Registration User",
        display_name=user.name or "Passkey Registration User",
        existing_credentials=[],
    )
    verification_threads: list[int] = []

    def fake_verify_registration(**_: object) -> SimpleNamespace:
        verification_threads.append(threading.get_ident())
        return SimpleNamespace(
            credential_id=b"registered-credential",
            credential_public_key=b"registered-public-key",
            sign_count=0,
            aaguid="test-aaguid",
        )

    monkeypatch.setattr(
        webauthn_service,
        "verify_registration_response",
        fake_verify_registration,
    )
    request = MagicMock()
    request.__getitem__.side_effect = {"hass_user": user}.__getitem__
    request.json = AsyncMock(
        return_value={
            "challenge_id": challenge_id,
            "label": "Executor test key",
            "credential": {"response": {"transports": ["usb"]}},
        }
    )

    response = await PasskeyRegisterVerifyView(hass, service_loader, repository).post(
        request
    )

    assert response.status == 200
    assert verification_threads and verification_threads[0] != threading.get_ident()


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


async def test_core_only_login_flow_baseline_under_100ms(
    hass, hass_client, capsys
) -> None:
    """Measure Home Assistant's built-in login flow with the integration disabled."""
    await _setup_http_auth_dependencies(hass)
    client = await hass_client()
    client_id = str(client.make_url("/"))
    baseline_login_flow_samples: list[float] = []
    for _ in range(30):
        started = perf_counter()
        response = await client.post(
            "/auth/login_flow",
            json={
                "client_id": client_id,
                "redirect_uri": client_id,
                "handler": ["homeassistant", None],
            },
        )
        assert response.status == 200
        await response.json()
        baseline_login_flow_samples.append((perf_counter() - started) * 1000)

    baseline_login_flow_p95 = sorted(baseline_login_flow_samples)[
        ceil(len(baseline_login_flow_samples) * 0.95) - 1
    ]
    with capsys.disabled():
        report_performance_metric(
            "Core-only login-flow baseline p95="
            f"{baseline_login_flow_p95:.2f} ms (30 requests)"
        )
    assert baseline_login_flow_p95 < 100


async def test_setup_and_login_options_meet_performance_budgets(
    hass, hass_client, capsys
) -> None:
    """Enforce setup and non-cryptographic login endpoint latency budgets."""
    entry = await _setup_integration(hass)
    client = await hass_client()
    client_id = str(client.make_url("/"))
    setup_samples: list[float] = []

    for _ in range(3):
        assert await hass.config_entries.async_unload(entry.entry_id)
        started = perf_counter()
        assert await hass.config_entries.async_setup(entry.entry_id)
        setup_samples.append((perf_counter() - started) * 1000)

    setup_p95 = sorted(setup_samples)[ceil(len(setup_samples) * 0.95) - 1]
    assert setup_p95 < 50, (
        f"Passkey config-entry setup p95: {setup_p95:.2f} ms (limit 50 ms)"
    )

    native_flow_samples: list[float] = []
    passkey_flow_samples: list[float] = []
    handlers = (["homeassistant", None], [DOMAIN, None])
    repeat_overheads: list[float] = []
    for _ in range(_PERFORMANCE_REPEAT_COUNT):
        native_repeat: list[float] = []
        passkey_repeat: list[float] = []
        for index in range(_LOGIN_PAIRS_PER_REPEAT):
            order = handlers if index % 2 == 0 else handlers[::-1]
            for handler in order:
                started = perf_counter()
                response = await client.post(
                    "/auth/login_flow",
                    json={
                        "client_id": client_id,
                        "redirect_uri": client_id,
                        "handler": handler,
                    },
                )
                assert response.status == 200
                await response.json()
                sample = (perf_counter() - started) * 1000
                samples = (
                    native_repeat if handler[0] == "homeassistant" else passkey_repeat
                )
                samples.append(sample)
        native_flow_samples.extend(native_repeat)
        passkey_flow_samples.extend(passkey_repeat)
        repeat_overheads.append(
            (median(passkey_repeat) / median(native_repeat) - 1) * 100
        )

    native_flow_p95 = sorted(native_flow_samples)[
        ceil(len(native_flow_samples) * 0.95) - 1
    ]
    login_flow_p95 = sorted(passkey_flow_samples)[
        ceil(len(passkey_flow_samples) * 0.95) - 1
    ]
    flow_overhead_percent = median(repeat_overheads)
    assert login_flow_p95 < 100, (
        f"Passkey login-flow p95: {login_flow_p95:.2f} ms (limit 100 ms)"
    )
    assert flow_overhead_percent <= 5, (
        "Passkey login-flow median overhead against the interleaved Core provider "
        f"is {flow_overhead_percent:.1f}% (repeats {repeat_overheads!r}; limit 5%)"
    )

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
    options_samples: list[float] = []
    for _ in range(30):
        started = perf_counter()
        response = await client.post("/api/passkey_fido2_auth/login/options")
        assert response.status == 200
        await response.json()
        options_samples.append((perf_counter() - started) * 1000)

    options_p95 = sorted(options_samples)[ceil(len(options_samples) * 0.95) - 1]
    with capsys.disabled():
        flow_request_count = _PERFORMANCE_REPEAT_COUNT * _LOGIN_PAIRS_PER_REPEAT
        report_performance_metric(
            "Passkey performance: config-entry setup p95="
            f"{setup_p95:.2f} ms (3 reloads); Core login-flow p95="
            f"{native_flow_p95:.2f} ms ({flow_request_count} requests); "
            "passkey login-flow p95="
            f"{login_flow_p95:.2f} ms ({flow_request_count} requests); "
            "paired median overhead="
            f"{flow_overhead_percent:+.1f}%; login-options HTTP p95="
            f"{options_p95:.2f} ms (30 requests)"
        )
    assert options_p95 < 100, (
        f"Login-options HTTP p95: {options_p95:.2f} ms (limit 100 ms)"
    )
