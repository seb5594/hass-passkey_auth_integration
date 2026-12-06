"""Home Assistant native MFA module backed by registered WebAuthn credentials."""

from __future__ import annotations

import asyncio
import hmac
import json
from typing import Any

try:
    # Home Assistant replaced voluptuous with probatio in newer Core releases.
    # The MFA module protocol predates that change, so keep its schema working
    # on older Core versions without adding a separate integration dependency.
    import probatio as _schema
except ImportError:
    import voluptuous as _schema
from homeassistant.auth.mfa_modules import MultiFactorAuthModule, SetupFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .auth_provider import PasskeyAuthProvider
from .domain import PasskeyDomainError
from .infrastructure import CredentialRepository

_STORAGE_VERSION = 1
_STORAGE_KEY = "auth_module.passkey_fido2_auth"
_ENABLED_USERS = "enabled_users"
_ASSERTION_FIELD = "passkey_response"


class PasskeyMfaAuthModule(MultiFactorAuthModule):
    """Use a registered WebAuthn credential after Home Assistant password login."""

    DEFAULT_TITLE = "Passkey / WebAuthn"
    MAX_RETRY_TIME = 3

    def __init__(
        self,
        hass: HomeAssistant,
        config: dict[str, Any],
        repository: CredentialRepository,
        auth_provider: PasskeyAuthProvider,
    ) -> None:
        super().__init__(hass, config)
        self._repository = repository
        self._auth_provider = auth_provider
        # Avoid runtime generic subscription so this module can be imported by
        # Core releases that expose Store without generic runtime support.
        try:
            self._store = Store(
                hass,
                _STORAGE_VERSION,
                _STORAGE_KEY,
                private=True,
                atomic_writes=True,
            )
        except TypeError as err:
            # Core added the atomic_writes option after the oldest releases in
            # our support window. Those Store versions already use the safe
            # default write path, so retry without that newer keyword only.
            if "atomic_writes" not in str(err):
                raise
            self._store = Store(
                hass,
                _STORAGE_VERSION,
                _STORAGE_KEY,
                private=True,
            )
        self._enabled_user_ids: set[str] | None = None
        self._credential_removal_lock = asyncio.Lock()

    @property
    def input_schema(self) -> _schema.Schema:
        """Accept the serialized WebAuthn assertion from the authorization page."""
        return _schema.Schema({_schema.Required(_ASSERTION_FIELD): str})

    async def async_setup_flow(self, user_id: str) -> PasskeyMfaSetupFlow:
        """Return the native Security-page setup flow."""
        return PasskeyMfaSetupFlow(self, user_id)

    async def async_setup_user(self, user_id: str, setup_data: Any) -> str:
        """Enable MFA only after the user has registered a passkey."""
        await self._repository.async_load()
        if not self._repository.list_for_user(user_id):
            raise HomeAssistantError("Register a passkey before enabling passkey MFA.")

        await self._async_load()
        assert self._enabled_user_ids is not None
        self._enabled_user_ids.add(user_id)
        await self._async_save()
        return user_id

    async def async_depose_user(self, user_id: str) -> None:
        """Disable passkey MFA for one Home Assistant user."""
        await self._async_load()
        assert self._enabled_user_ids is not None
        self._enabled_user_ids.discard(user_id)
        await self._async_save()

    async def async_is_user_setup(self, user_id: str) -> bool:
        """Return whether the user enabled passkey MFA in the Security page."""
        await self._async_load()
        assert self._enabled_user_ids is not None
        return user_id in self._enabled_user_ids

    async def async_validate(self, user_id: str, user_input: dict[str, Any]) -> bool:
        """Verify the assertion and ensure it belongs to the MFA user's account."""
        payload = user_input.get(_ASSERTION_FIELD)
        if not isinstance(payload, str):
            return False

        try:
            data = json.loads(payload)
            if not isinstance(data, dict):
                return False
            challenge_id = data["challenge_id"]
            assertion = data["assertion"]
            if (
                not isinstance(challenge_id, str)
                or not challenge_id.strip()
                or not isinstance(assertion, dict)
                or not assertion
            ):
                return False
            authenticated_user_id = await self._auth_provider.async_verify_assertion(
                challenge_id,
                json.dumps(assertion, separators=(",", ":")),
            )
        except (KeyError, TypeError, ValueError, PasskeyDomainError):
            return False

        if not isinstance(authenticated_user_id, str):
            return False
        return hmac.compare_digest(authenticated_user_id, user_id)

    async def async_has_enabled_users(self) -> bool:
        """Return whether unloading this integration would remove active MFA."""
        await self._async_load()
        assert self._enabled_user_ids is not None
        return bool(self._enabled_user_ids)

    async def async_remove_credential(
        self, credential_id: str, user_id: str | None = None
    ) -> str:
        """Remove a credential without stranding a user who relies on MFA."""
        async with self._credential_removal_lock:
            await self._repository.async_load()
            credential = self._repository.get_by_credential_id(credential_id)
            if credential is None or (
                user_id is not None and credential.user_id != user_id
            ):
                return "not_found"

            await self._async_load()
            assert self._enabled_user_ids is not None
            if (
                credential.user_id in self._enabled_user_ids
                and len(self._repository.list_for_user(credential.user_id)) <= 1
            ):
                return "protected"

            removed = await self._repository.async_remove(
                credential_id, user_id=user_id
            )
            return "removed" if removed else "not_found"

    async def _async_load(self) -> None:
        if self._enabled_user_ids is not None:
            return
        data = await self._store.async_load()
        raw_user_ids = data.get(_ENABLED_USERS, []) if isinstance(data, dict) else []
        self._enabled_user_ids = (
            {
                user_id
                for user_id in raw_user_ids
                if isinstance(user_id, str) and user_id
            }
            if isinstance(raw_user_ids, list)
            else set()
        )

    async def _async_save(self) -> None:
        assert self._enabled_user_ids is not None
        await self._store.async_save({_ENABLED_USERS: sorted(self._enabled_user_ids)})


class PasskeyMfaSetupFlow(SetupFlow):
    """Enable this MFA method from Home Assistant's built-in Security page."""

    def __init__(self, auth_module: PasskeyMfaAuthModule, user_id: str) -> None:
        super().__init__(auth_module, _schema.Schema({}), user_id)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            try:
                await self._auth_module.async_setup_user(self._user_id, {})
            except HomeAssistantError:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema.Schema({}),
                    errors={"base": "passkey_required"},
                    description_placeholders={
                        "message": "Register a passkey in the Passkeys panel first."
                    },
                )
            return self.async_create_entry(data={"result": self._user_id})

        return self.async_show_form(
            step_id="init",
            data_schema=_schema.Schema({}),
            description_placeholders={
                "message": "This requires at least one passkey registered to your account."
            },
        )
