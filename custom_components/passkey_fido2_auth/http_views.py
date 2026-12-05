"""HTTP API views for WebAuthn login challenges & YubiKey / Passkey registration."""

from __future__ import annotations

from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView

from .application import WebAuthnService
from .const import API_BASE_PATH, ATTRIBUTION_TEXT, ATTRIBUTION_URL
from .domain import PasskeyDomainError
from .infrastructure import CredentialRepository


class PasskeyLoginOptionsView(HomeAssistantView):
    """Unauthenticated endpoint issuing WebAuthn assertion options for the login screen."""

    url = f"{API_BASE_PATH}/login/options"
    name = "api:passkey_fido2_auth:login_options"
    requires_auth = False

    def __init__(
        self,
        webauthn_service: WebAuthnService,
        repository: CredentialRepository,
    ) -> None:
        self._webauthn = webauthn_service
        self._repo = repository

    async def post(self, request: web.Request) -> web.Response:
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

        challenge_id, options = self._webauthn.begin_authentication(creds)
        return web.json_response(
            {
                "challenge_id": challenge_id,
                "publicKey": options,
                "attribution": ATTRIBUTION_TEXT,
                "attribution_url": ATTRIBUTION_URL,
            }
        )


class PasskeyRegisterOptionsView(HomeAssistantView):
    """Authenticated endpoint starting YubiKey / Passkey enrollment for current HA user."""

    url = f"{API_BASE_PATH}/register/options"
    name = "api:passkey_fido2_auth:register_options"
    requires_auth = True

    def __init__(
        self,
        webauthn_service: WebAuthnService,
        repository: CredentialRepository,
    ) -> None:
        self._webauthn = webauthn_service
        self._repo = repository

    async def post(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
        existing = self._repo.list_for_user(user.id)
        username = user.name or user.id
        challenge_id, options = self._webauthn.begin_registration(
            user_id=user.id,
            username=username,
            display_name=username,
            existing_credentials=existing,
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
        webauthn_service: WebAuthnService,
        repository: CredentialRepository,
    ) -> None:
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
            stored = self._webauthn.complete_registration(
                challenge_id=challenge_id,
                user_id=user.id,
                username=user.name or user.id,
                label=label,
                credential_json=credential_json,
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

    def __init__(self, repository: CredentialRepository) -> None:
        self._repo = repository

    async def get(self, request: web.Request) -> web.Response:
        user = request["hass_user"]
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
        removed = await self._repo.async_remove(credential_id, user_id=user.id)
        if not removed:
            return web.json_response({"error": "Credential not found"}, status=404)
        return web.json_response({"status": "deleted"})
