"""Home Assistant integration entrypoint dynamically registering PasskeyAuthProvider."""

from __future__ import annotations

import logging
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse

    from .application import WebAuthnService
    from .auth_provider import PasskeyAuthProvider
    from .infrastructure import CredentialRepository

_LOGGER = logging.getLogger(__name__)


async def _async_register_static_frontend(hass: HomeAssistant, frontend_dir: Path) -> bool:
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


def _register_dynamic_auth_provider(
    hass: HomeAssistant,
    repository: CredentialRepository,
    webauthn_service: WebAuthnService,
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


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Passkey / WebAuthn Auth Provider from a ConfigEntry."""
    import voluptuous as vol
    from homeassistant.components import panel_custom
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.helpers import config_validation as cv

    try:
        from homeassistant.core import SupportsResponse
    except ImportError:
        SupportsResponse = None

    from .const import (
        ATTRIBUTION_TEXT,
        CONF_ALLOWED_ORIGINS,
        CONF_REQUIRE_USER_VERIFICATION,
        CONF_RP_ID,
        CONF_RP_NAME,
        DATA_PROVIDER,
        DATA_REPOSITORY,
        DATA_STATIC_REGISTERED,
        DATA_VIEWS_REGISTERED,
        DATA_WEBAUTHN,
        DEFAULT_RP_NAME,
        DOMAIN,
        LOGIN_PAGE_PATH,
        PANEL_NAME,
        PANEL_URL_PATH,
        STATIC_BASE_URL,
    )
    from .http_views import (
        PasskeyCredentialsListView,
        PasskeyAndroidAssetLinksView,
        PasskeyFrontendAssetView,
        PasskeyLoginPageView,
        PasskeyLoginOptionsView,
        PasskeyRegisterOptionsView,
        PasskeyRegisterVerifyView,
    )
    from .infrastructure import CredentialRepository

    # Importing py_webauthn and its crypto dependencies can take noticeable
    # time on a cold start. Keep that package import off Home Assistant's event
    # loop so startup remains responsive on slower systems.
    application = await hass.async_add_executor_job(
        import_module, ".application", __package__
    )
    WebAuthnService = application.WebAuthnService

    domain_data = hass.data.setdefault(DOMAIN, {})
    cfg = {**entry.data, **entry.options}

    rp_id = str(cfg[CONF_RP_ID]).strip()
    rp_name = str(cfg.get(CONF_RP_NAME, DEFAULT_RP_NAME)).strip()
    allowed_origins = [
        o.strip() for o in str(cfg[CONF_ALLOWED_ORIGINS]).split(",") if o.strip()
    ]
    require_uv = bool(cfg.get(CONF_REQUIRE_USER_VERIFICATION, False))

    repository: CredentialRepository = domain_data.get(
        DATA_REPOSITORY
    ) or CredentialRepository(hass)
    await repository.async_load()

    webauthn_service = WebAuthnService(
        rp_id=rp_id,
        rp_name=rp_name,
        allowed_origins=allowed_origins,
        require_user_verification=require_uv,
    )

    provider = _register_dynamic_auth_provider(hass, repository, webauthn_service)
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

    # The heavy WebAuthn helpers are loaded only by the standalone login page.
    # Keep the globally loaded bridge tiny: it only redirects the selected HA
    # provider into that page while preserving the original OAuth query.
    add_extra_js_url(hass, f"{STATIC_BASE_URL}/passkey-auth-redirect.js")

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
        hass.http.register_view(PasskeyCredentialsListView(repository))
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
        user_id = call.data.get("user_id")
        creds = repository.list_for_user(user_id) if user_id else repository.list_all()
        return {
            "credentials": [c.to_public_dict() for c in creds],
            "attribution": ATTRIBUTION_TEXT,
        }

    async def handle_revoke_credential(call: ServiceCall) -> None:
        await repository.async_remove(call.data["credential_id"])

    if SupportsResponse is not None and not hass.services.has_service(DOMAIN, "list_credentials"):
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

    from .const import DOMAIN, PANEL_URL_PATH, STATIC_BASE_URL

    _unregister_dynamic_auth_provider(hass)
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    remove_extra_js_url = getattr(frontend, "remove_extra_js_url", None)
    if remove_extra_js_url is not None:
        remove_extra_js_url(hass, f"{STATIC_BASE_URL}/passkey-auth-redirect.js")
    hass.services.async_remove(DOMAIN, "list_credentials")
    hass.services.async_remove(DOMAIN, "revoke_credential")
    return True
