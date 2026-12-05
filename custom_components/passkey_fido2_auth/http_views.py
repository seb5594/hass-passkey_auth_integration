"""HTTP API views for WebAuthn login challenges & YubiKey / Passkey registration."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .const import (
    API_BASE_PATH,
    ATTRIBUTION_TEXT,
    ATTRIBUTION_URL,
    LOGIN_PAGE_PATH,
    STATIC_BASE_URL,
)
from .domain import PasskeyDomainError
from .infrastructure import CredentialRepository

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .webauthn_loader import LazyWebAuthnService


class PasskeyLoginOptionsView(HomeAssistantView):
    """Unauthenticated endpoint issuing WebAuthn assertion options for the login screen."""

    url = f"{API_BASE_PATH}/login/options"
    name = "api:passkey_fido2_auth:login_options"
    requires_auth = False

    def __init__(
        self,
        webauthn_service: LazyWebAuthnService,
        repository: CredentialRepository,
    ) -> None:
        self._webauthn = webauthn_service
        self._repo = repository

    async def post(self, request: web.Request) -> web.Response:
        await self._repo.async_load()
        creds = self._repo.list_all()
        if not creds:
            return web.json_response(
                {
                    "error": "no_credentials_registered",
                    "message": "No Passkeys or YubiKeys are registered yet. Log in with username & password first.",
                    "attribution": ATTRIBUTION_TEXT,
                    "attribution_url": ATTRIBUTION_URL,
                },
                status=404,
            )

        try:
            webauthn = await self._webauthn.async_get()
            challenge_id, options = webauthn.begin_authentication(creds)
        except PasskeyDomainError:
            return web.json_response(
                {
                    "error": "too_many_active_challenges",
                    "message": "Too many active sign-in attempts. Wait briefly and try again.",
                    "attribution": ATTRIBUTION_TEXT,
                    "attribution_url": ATTRIBUTION_URL,
                },
                status=429,
            )
        return web.json_response(
            {
                "challenge_id": challenge_id,
                "publicKey": options,
                "attribution": ATTRIBUTION_TEXT,
                "attribution_url": ATTRIBUTION_URL,
            }
        )


class PasskeyLoginPageView(HomeAssistantView):
    """Serve the standalone passkey login UI outside HA's fixed auth page."""

    url = LOGIN_PAGE_PATH
    name = "api:passkey_fido2_auth:login_page"
    requires_auth = False

    def __init__(self, path: Path) -> None:
        self._path = path

    async def get(self, request: web.Request) -> web.Response:
        """Return the same-origin login page for registered passkeys."""
        return web.FileResponse(self._path)


class PasskeyFrontendAssetView(HomeAssistantView):
    """Serve panel and login assets on Core versions without async static paths."""

    url = f"{STATIC_BASE_URL}/{{filename}}"
    name = "api:passkey_fido2_auth:frontend_asset"
    requires_auth = False

    def __init__(self, frontend_dir: Path) -> None:
        self._frontend_dir = frontend_dir
        self._filenames = frozenset(
            path.name for path in frontend_dir.iterdir() if path.is_file()
        )

    async def get(self, request: web.Request, filename: str) -> web.Response:
        """Return a known frontend file without exposing other filesystem paths."""
        if filename not in self._filenames:
            raise web.HTTPNotFound()
        return web.FileResponse(self._frontend_dir / filename)


class PasskeyAndroidAssetLinksView(HomeAssistantView):
    """Associate this Home Assistant domain with official Android Companion builds."""

    url = "/.well-known/assetlinks.json"
    name = "api:passkey_fido2_auth:android_assetlinks"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Publish the Android relationship needed for Credential Manager in WebView."""
        fingerprints = [
            "11:19:4B:A8:09:B4:2D:DF:0E:1A:7D:EC:68:42:A5:9C:7F:F1:11:9C:54:82:E9:5F:EB:FF:D5:C6:01:4D:AA:5A",
            "17:48:52:50:A0:3A:0F:2B:3F:29:2A:05:4F:59:5A:9E:79:4B:EE:F8:0C:F9:10:F7:B3:BB:B8:09:8A:BF:6D:50",
        ]
        apps = [
            "io.homeassistant.companion.android",
            "io.homeassistant.companion.android.minimal",
        ]
        statements = [
            {
                "relation": ["delegate_permission/common.get_login_creds"],
                "target": {
                    "namespace": "android_app",
                    "package_name": package_name,
                    "sha256_cert_fingerprints": (
                        fingerprints
                        if package_name.endswith(".minimal")
                        else fingerprints[:1]
                    ),
                },
            }
            for package_name in apps
        ]
        return web.json_response(
            statements,
            headers={"Cache-Control": "public, max-age=86400"},
        )


class PasskeyRegisterOptionsView(HomeAssistantView):
    """Authenticated endpoint starting YubiKey / Passkey enrollment for current HA user."""

    url = f"{API_BASE_PATH}/register/options"
    name = "api:passkey_fido2_auth:register_options"
    requires_auth = True

    def __init__(
        self,
        webauthn_service: LazyWebAuthnService,
        repository: CredentialRepository,
    ) -> None:
        self._webauthn = webauthn_service
        self._repo = repository

    async def post(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
        await self._repo.async_load()
        existing = self._repo.list_for_user(user.id)
        username = user.name or user.id
        try:
            webauthn = await self._webauthn.async_get()
            challenge_id, options = webauthn.begin_registration(
                user_id=user.id,
                username=username,
                display_name=username,
                existing_credentials=existing,
            )
        except PasskeyDomainError:
            return web.json_response(
                {
                    "error": "too_many_active_challenges",
                    "message": "Too many active sign-in attempts. Wait briefly and try again.",
                    "attribution": ATTRIBUTION_TEXT,
                },
                status=429,
            )
        return web.json_response(
            {
                "challenge_id": challenge_id,
                "publicKey": options,
                "attribution": ATTRIBUTION_TEXT,
            }
        )


class PasskeyRegisterVerifyView(HomeAssistantView):
    """Authenticated endpoint verifying YubiKey / Passkey attestation and saving it."""

    url = f"{API_BASE_PATH}/register/verify"
    name = "api:passkey_fido2_auth:register_verify"
    requires_auth = True

    def __init__(
        self,
        hass: HomeAssistant,
        webauthn_service: LazyWebAuthnService,
        repository: CredentialRepository,
    ) -> None:
        self._hass = hass
        self._webauthn = webauthn_service
        self._repo = repository

    async def post(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
        body: dict[str, Any] = await request.json()
        challenge_id = str(body.get("challenge_id", ""))
        label = str(body.get("label", "Passkey")).strip()[:80] or "Passkey"
        credential_json = body.get("credential")

        if not isinstance(credential_json, dict):
            return web.json_response(
                {"error": "Missing credential payload"}, status=400
            )

        try:
            webauthn = await self._webauthn.async_get()
            stored = await self._hass.async_add_executor_job(
                webauthn.complete_registration,
                challenge_id,
                user.id,
                user.name or user.id,
                label,
                credential_json,
            )
        except PasskeyDomainError as err:
            return web.json_response({"error": str(err)}, status=400)

        await self._repo.async_add(stored)
        return web.json_response(
            {
                "status": "registered",
                "credential": stored.to_public_dict(),
                "attribution": ATTRIBUTION_TEXT,
            }
        )


class PasskeyCredentialsListView(HomeAssistantView):
    """Authenticated endpoint listing and deleting current user's registered keys."""

    url = f"{API_BASE_PATH}/credentials"
    name = "api:passkey_fido2_auth:credentials"
    requires_auth = True

    def __init__(
        self, repository: CredentialRepository, mfa_module: Any | None = None
    ) -> None:
        self._repo = repository
        self._mfa_module = mfa_module

    async def get(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
        await self._repo.async_load()
        creds = [c.to_public_dict() for c in self._repo.list_for_user(user.id)]
        return web.json_response(
            {
                "credentials": creds,
                "attribution": ATTRIBUTION_TEXT,
                "attribution_url": ATTRIBUTION_URL,
            }
        )

    async def delete(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
        body: dict[str, Any] = await request.json()
        credential_id = str(body.get("credential_id", ""))
        if self._mfa_module is not None:
            result = await self._mfa_module.async_remove_credential(
                credential_id, user_id=user.id
            )
            if result == "protected":
                return web.json_response(
                    {
                        "error": "last_passkey_required_for_mfa",
                        "message": "Disable Passkey / WebAuthn MFA or register another passkey before removing this one.",
                    },
                    status=409,
                )
            removed = result == "removed"
        else:
            removed = await self._repo.async_remove(credential_id, user_id=user.id)
        if not removed:
            return web.json_response({"error": "Credential not found"}, status=404)
        return web.json_response({"status": "deleted"})
