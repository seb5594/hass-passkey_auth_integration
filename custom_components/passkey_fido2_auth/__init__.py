"""Home Assistant integration entrypoint dynamically registering PasskeyAuthProvider."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .webauthn_loader import LazyWebAuthnService

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

    from .auth_provider import PasskeyAuthProvider
    from .infrastructure import CredentialRepository

_LOGGER = logging.getLogger(__name__)
_AUTHORIZE_ROUTE_PATCH = "authorize_route_patch"


def _inject_authorize_script(
    html_document: str, helper_url: str, script_url: str
) -> str:
    """Add the WebAuthn helper and provider bridge to Core's authorize document."""
    marker = "data-passkey-fido2-auth-bridge"
    if marker in html_document:
        return html_document

    closing_body = html_document.lower().rfind("</body>")
    if closing_body < 0:
        return html_document

    scripts = (
        f'<script src="{helper_url}" data-passkey-fido2-auth-helper></script>\n'
        f'<script src="{script_url}" {marker}></script>\n'
    )
    return html_document[:closing_body] + scripts + html_document[closing_body:]


async def _async_register_static_frontend(
    hass: HomeAssistant, frontend_dir: Path
) -> bool:
    """Use Home Assistant's asynchronous static asset API when available."""
    from .const import STATIC_BASE_URL

    try:
        from homeassistant.components.http import StaticPathConfig
    except ImportError:
        StaticPathConfig = None

    register_paths = getattr(hass.http, "async_register_static_paths", None)
    if StaticPathConfig is None or register_paths is None:
        return False

    await register_paths(
        [
            StaticPathConfig(
                url_path=STATIC_BASE_URL,
                path=str(frontend_dir),
                cache_headers=False,
            )
        ]
    )
    return True


async def _async_patch_authorize_route(
    hass: HomeAssistant, router: Any, helper_url: str, script_url: str
) -> bool:
    """Inject the passkey helper into only Core's static authorize response.

    Core's `/auth/authorize` template is not part of the normal frontend app shell,
    so `add_extra_js_url` does not load there. The guarded route wrapper is a private
    aiohttp compatibility hook; if Core changes it, the dedicated login URL remains
    available and the integration must not block startup.
    """
    from .const import DOMAIN

    domain_data = hass.data.setdefault(DOMAIN, {})
    existing = domain_data.get(_AUTHORIZE_ROUTE_PATCH)
    if existing is not None:
        route = existing["route"]
        if getattr(route, "_handler", None) is existing["wrapper"]:
            return True
        domain_data.pop(_AUTHORIZE_ROUTE_PATCH, None)

    resource_iterator = getattr(router, "resources", None)
    try:
        resources = tuple(resource_iterator()) if callable(resource_iterator) else ()
    except (RuntimeError, TypeError):
        resources = ()
    if not resources:
        resources = getattr(router, "_resources", None)
    if resources is None:
        return False

    from aiohttp import web

    for resource in tuple(resources):
        if getattr(resource, "canonical", None) != "/auth/authorize":
            continue
        for route in resource:
            if getattr(route, "method", None) not in ("GET", "*"):
                continue
            original = getattr(route, "_handler", None)
            if not callable(original):
                continue

            body_cache: dict[str, bytes] = {}
            body_lock = asyncio.Lock()

            async def wrapped(
                request: Any,
                _original: Any = original,
                _cache: dict[str, bytes] = body_cache,
                _lock: asyncio.Lock = body_lock,
            ) -> Any:
                response = await _original(request)
                if (
                    getattr(request, "method", "GET") != "GET"
                    or getattr(response, "status", 0) != 200
                    or any(
                        name.lower() == "content-encoding"
                        for name in getattr(response, "headers", {})
                    )
                ):
                    return response

                body = getattr(response, "body", None)
                if body is not None:
                    cached_body = bytes(body)
                    _cache.setdefault("html", cached_body)
                else:
                    response_path = getattr(response, "_path", None)
                    if response_path is None:
                        return response
                    async with _lock:
                        cached_body = _cache.get("html", b"")
                        if not cached_body:
                            try:
                                cached_body = await hass.async_add_executor_job(
                                    Path(response_path).read_bytes
                                )
                            except OSError:
                                _LOGGER.debug(
                                    "Could not read Core authorize page for bridge "
                                    "injection",
                                    exc_info=True,
                                )
                                return response
                            _cache["html"] = cached_body

                try:
                    html_document = cached_body.decode("utf-8")
                except UnicodeDecodeError:
                    return response

                updated_document = _inject_authorize_script(
                    html_document, helper_url, script_url
                )
                if updated_document == html_document:
                    return response

                stale_headers = {
                    "content-length",
                    # Core serves this route from an extensionless file named
                    # `authorize`. FileResponse may therefore advertise it as
                    # application/octet-stream, which makes browsers download
                    # the HTML instead of rendering the login page.
                    "content-type",
                    "content-disposition",
                    "content-encoding",
                    "transfer-encoding",
                    "etag",
                    "last-modified",
                    "accept-ranges",
                    "content-range",
                }
                headers = [
                    (name, value)
                    for name, value in response.headers.items()
                    if name.lower() not in stale_headers
                ]
                return web.Response(
                    body=updated_document.encode("utf-8"),
                    status=response.status,
                    headers=headers,
                    content_type="text/html",
                    charset="utf-8",
                )

            try:
                route._handler = wrapped
            except (AttributeError, TypeError):
                _LOGGER.debug("Core authorize route handler is not replaceable")
                continue

            domain_data[_AUTHORIZE_ROUTE_PATCH] = {
                "route": route,
                "original": original,
                "wrapper": wrapped,
                "helper_url": helper_url,
                "script_url": script_url,
            }
            return True

    _LOGGER.debug(
        "Core authorize route not found; router resources: %s",
        [getattr(resource, "canonical", None) for resource in resources],
    )
    return False


def _restore_authorize_route(hass: HomeAssistant) -> None:
    """Remove our route wrapper without overwriting a later Core handler."""
    from .const import DOMAIN

    domain_data = hass.data.get(DOMAIN, {})
    patch = domain_data.pop(_AUTHORIZE_ROUTE_PATCH, None)
    if patch is None:
        return

    route = patch["route"]
    if getattr(route, "_handler", None) is patch["wrapper"]:
        try:
            route._handler = patch["original"]
        except (AttributeError, TypeError):
            _LOGGER.debug("Could not restore the previous Core authorize handler")


def _register_dynamic_auth_provider(
    hass: HomeAssistant,
    repository: CredentialRepository,
    webauthn_service: LazyWebAuthnService,
) -> PasskeyAuthProvider:
    """Attach PasskeyAuthProvider to hass.auth without touching configuration.yaml.

    Preserves the built-in 'homeassistant' username/password provider so users
    can always fall back to password login.
    """
    from .auth_provider import PasskeyAuthProvider
    from .const import ATTRIBUTION_TEXT, PROVIDER_TYPE

    providers: dict[tuple[str, str | None], Any] = getattr(hass.auth, "_providers", {})
    key = (PROVIDER_TYPE, None)

    provider = PasskeyAuthProvider(
        hass=hass,
        store=hass.auth._store,
        config={"type": PROVIDER_TYPE},
        repository=repository,
        webauthn_service=webauthn_service,
    )
    providers[key] = provider
    _LOGGER.info(
        "Registered native PasskeyAuthProvider (%s). %s",
        webauthn_service.rp_id,
        ATTRIBUTION_TEXT,
    )
    return provider


def _unregister_dynamic_auth_provider(hass: HomeAssistant) -> None:
    from .const import PROVIDER_TYPE

    providers: dict[tuple[str, str | None], Any] = getattr(hass.auth, "_providers", {})
    providers.pop((PROVIDER_TYPE, None), None)


def _register_dynamic_mfa_module(
    hass: HomeAssistant,
    repository: CredentialRepository,
    auth_provider: PasskeyAuthProvider,
) -> Any | None:
    """Expose the WebAuthn module through Core's native MFA manager.

    Home Assistant currently builds MFA modules from a fixed ``homeassistant.auth``
    import path and has no custom-integration registration API. Like the provider
    bridge above, this guarded adapter uses the manager's existing module mapping.
    """
    from .const import DOMAIN

    modules = getattr(hass.auth, "_mfa_modules", None)
    if not isinstance(modules, dict):
        _LOGGER.warning(
            "This Home Assistant Core version does not expose the MFA manager; "
            "native passkey MFA is unavailable"
        )
        return None

    existing = modules.get(DOMAIN)
    try:
        from .mfa_provider import PasskeyMfaAuthModule
    except (ImportError, AttributeError, TypeError):
        _LOGGER.warning(
            "This Home Assistant Core version does not provide the native MFA "
            "module API; passwordless passkey login remains available",
            exc_info=True,
        )
        return None

    if existing is not None:
        if isinstance(existing, PasskeyMfaAuthModule):
            return existing
        _LOGGER.error(
            "Cannot register passkey MFA because module ID %s is already in use",
            DOMAIN,
        )
        return None

    try:
        module = PasskeyMfaAuthModule(
            hass,
            {"type": DOMAIN, "name": "Passkey / WebAuthn"},
            repository,
            auth_provider,
        )
    except Exception:
        _LOGGER.warning(
            "This Home Assistant Core version cannot initialize native passkey "
            "MFA; passwordless passkey login remains available",
            exc_info=True,
        )
        return None
    modules[DOMAIN] = module
    _LOGGER.info("Registered native Home Assistant Passkey / WebAuthn MFA module")
    return module


def _unregister_dynamic_mfa_module(hass: HomeAssistant) -> None:
    """Remove only the MFA module instance owned by this integration."""
    from .const import DATA_MFA_MODULE, DOMAIN

    domain_data = hass.data.get(DOMAIN, {})
    module = domain_data.pop(DATA_MFA_MODULE, None)
    modules = getattr(hass.auth, "_mfa_modules", None)
    if isinstance(modules, dict) and modules.get(DOMAIN) is module:
        modules.pop(DOMAIN, None)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Passkey / WebAuthn Auth Provider from a ConfigEntry."""
    import voluptuous as vol
    from homeassistant.components import panel_custom
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.helpers import config_validation as cv

    try:
        from homeassistant.core import SupportsResponse
    except ImportError:
        SupportsResponse = None

    from .const import (
        ATTRIBUTION_TEXT,
        CONF_ALLOWED_ORIGINS,
        CONF_AUTHENTICATOR_MODE,
        CONF_REQUIRE_USER_VERIFICATION,
        CONF_RP_ID,
        CONF_RP_NAME,
        DATA_MFA_MODULE,
        DATA_PROVIDER,
        DATA_REPOSITORY,
        DATA_STATIC_REGISTERED,
        DATA_VIEWS_REGISTERED,
        DATA_WEBAUTHN,
        DEFAULT_AUTHENTICATOR_MODE,
        DEFAULT_RP_NAME,
        DOMAIN,
        PANEL_NAME,
        PANEL_URL_PATH,
        STATIC_BASE_URL,
    )
    from .http_views import (
        PasskeyAndroidAssetLinksView,
        PasskeyCredentialsListView,
        PasskeyFrontendAssetView,
        PasskeyLoginOptionsView,
        PasskeyLoginPageView,
        PasskeyRegisterOptionsView,
        PasskeyRegisterVerifyView,
    )
    from .infrastructure import CredentialRepository

    domain_data = hass.data.setdefault(DOMAIN, {})
    cfg = {**entry.data, **entry.options}

    rp_id = str(cfg[CONF_RP_ID]).strip()
    rp_name = str(cfg.get(CONF_RP_NAME, DEFAULT_RP_NAME)).strip()
    allowed_origins = [
        o.strip() for o in str(cfg[CONF_ALLOWED_ORIGINS]).split(",") if o.strip()
    ]
    require_uv = bool(cfg.get(CONF_REQUIRE_USER_VERIFICATION, False))
    authenticator_mode = str(
        cfg.get(CONF_AUTHENTICATOR_MODE, DEFAULT_AUTHENTICATOR_MODE)
    )

    repository: CredentialRepository = domain_data.get(
        DATA_REPOSITORY
    ) or CredentialRepository(hass)
    webauthn_service = LazyWebAuthnService(
        hass=hass,
        rp_id=rp_id,
        rp_name=rp_name,
        allowed_origins=allowed_origins,
        require_user_verification=require_uv,
        authenticator_mode=authenticator_mode,
    )

    provider = _register_dynamic_auth_provider(hass, repository, webauthn_service)
    domain_data[DATA_MFA_MODULE] = _register_dynamic_mfa_module(
        hass, repository, provider
    )
    domain_data[DATA_REPOSITORY] = repository
    domain_data[DATA_WEBAUTHN] = webauthn_service
    domain_data[DATA_PROVIDER] = provider

    frontend_dir = Path(__file__).parent / "frontend"
    if not domain_data.get(DATA_STATIC_REGISTERED):
        if not await _async_register_static_frontend(hass, frontend_dir):
            # Older Core has no async static-path API. Serve these fixed files
            # through public integration views so sign-in works before auth.
            hass.http.register_view(PasskeyFrontendAssetView(frontend_dir))
        domain_data[DATA_STATIC_REGISTERED] = True

    router = getattr(getattr(hass.http, "app", None), "router", None)
    if not await _async_patch_authorize_route(
        hass,
        router,
        f"{STATIC_BASE_URL}/passkey-auth-login.js",
        f"{STATIC_BASE_URL}/passkey-auth-redirect.js",
    ):
        _LOGGER.warning(
            "Core /auth/authorize route hook is unavailable; use /auth/%s directly",
            DOMAIN,
        )

    if not domain_data.get(DATA_VIEWS_REGISTERED):
        hass.http.register_view(
            PasskeyLoginPageView(frontend_dir / "passkey-login.html")
        )
        hass.http.register_view(PasskeyAndroidAssetLinksView())
        hass.http.register_view(PasskeyLoginOptionsView(webauthn_service, repository))
        hass.http.register_view(
            PasskeyRegisterOptionsView(webauthn_service, repository)
        )
        hass.http.register_view(
            PasskeyRegisterVerifyView(hass, webauthn_service, repository)
        )
        hass.http.register_view(
            PasskeyCredentialsListView(repository, domain_data.get(DATA_MFA_MODULE))
        )
        domain_data[DATA_VIEWS_REGISTERED] = True

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_NAME,
        module_url=f"{STATIC_BASE_URL}/passkey-manager-panel.js",
        sidebar_title="Passkeys",
        sidebar_icon="mdi:key-chain",
        require_admin=False,
    )

    async def handle_list_credentials(call: ServiceCall) -> ServiceResponse:
        await repository.async_load()
        user_id = call.data.get("user_id")
        creds = repository.list_for_user(user_id) if user_id else repository.list_all()
        return {
            "credentials": [c.to_public_dict() for c in creds],
            "attribution": ATTRIBUTION_TEXT,
        }

    async def handle_revoke_credential(call: ServiceCall) -> None:
        mfa_module = domain_data.get(DATA_MFA_MODULE)
        if mfa_module is None:
            await repository.async_remove(call.data["credential_id"])
            return

        result = await mfa_module.async_remove_credential(call.data["credential_id"])
        if result == "protected":
            raise HomeAssistantError(
                "Disable Passkey / WebAuthn MFA or register another passkey before revoking this one."
            )

    if SupportsResponse is not None and not hass.services.has_service(
        DOMAIN, "list_credentials"
    ):
        hass.services.async_register(
            DOMAIN,
            "list_credentials",
            handle_list_credentials,
            schema=vol.Schema({vol.Optional("user_id"): cv.string}),
            supports_response=SupportsResponse.ONLY,
        )

    if not hass.services.has_service(DOMAIN, "revoke_credential"):
        hass.services.async_register(
            DOMAIN,
            "revoke_credential",
            handle_revoke_credential,
            schema=vol.Schema({vol.Required("credential_id"): cv.string}),
        )

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload Passkey / WebAuthn Auth Provider cleanly."""
    from homeassistant.components import frontend

    from .const import DATA_MFA_MODULE, DOMAIN, PANEL_URL_PATH

    domain_data = hass.data.get(DOMAIN, {})
    mfa_module = domain_data.get(DATA_MFA_MODULE)
    if mfa_module is not None and await mfa_module.async_has_enabled_users():
        _LOGGER.error(
            "Passkey integration cannot be unloaded while users have Passkey MFA "
            "enabled. Disable it in each user profile's Security settings first."
        )
        return False

    _restore_authorize_route(hass)
    _unregister_dynamic_mfa_module(hass)
    _unregister_dynamic_auth_provider(hass)
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    hass.services.async_remove(DOMAIN, "list_credentials")
    hass.services.async_remove(DOMAIN, "revoke_credential")
    return True
