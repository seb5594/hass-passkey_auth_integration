"""Home Assistant .storage persistence for registered Passkey credentials."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from ..const import LEGACY_STORAGE_KEY, STORAGE_KEY, STORAGE_VERSION
from ..domain import StoredPasskeyCredential


class CredentialRepository:
    """Stores and retrieves registered FIDO2/WebAuthn credentials."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._legacy_store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, LEGACY_STORAGE_KEY
        )
        self._credentials: dict[str, StoredPasskeyCredential] = {}
        self._loaded = False
        self._load_lock = asyncio.Lock()

    @property
    def is_loaded(self) -> bool:
        """Whether credential storage has been read into memory."""
        return self._loaded

    async def async_load(self) -> None:
        """Load persisted credentials once, on first use rather than HA startup."""
        if self._loaded:
            return

        async with self._load_lock:
            if self._loaded:
                return

            await self._async_load()

    async def _async_load(self) -> None:
        raw = await self._store.async_load()
        migrated = False
        if not raw or "credentials" not in raw:
            legacy = await self._legacy_store.async_load()
            if legacy and "credentials" in legacy:
                raw = legacy
                migrated = True
        self._credentials.clear()
        if not raw or "credentials" not in raw:
            self._loaded = True
            return
        for item in raw["credentials"]:
            cred = StoredPasskeyCredential.from_dict(item)
            self._credentials[cred.credential_id] = cred
        self._loaded = True
        if migrated:
            await self.async_save()

    async def async_save(self) -> None:
        payload = {
            "credentials": [c.to_dict() for c in self._credentials.values()],
        }
        await self._store.async_save(payload)

    def list_all(self) -> list[StoredPasskeyCredential]:
        return list(self._credentials.values())

    def list_for_user(self, user_id: str) -> list[StoredPasskeyCredential]:
        return [c for c in self._credentials.values() if c.user_id == user_id]

    def get_by_credential_id(self, credential_id: str) -> StoredPasskeyCredential | None:
        return self._credentials.get(credential_id)

    async def async_add(self, credential: StoredPasskeyCredential) -> None:
        await self.async_load()
        self._credentials[credential.credential_id] = credential
        await self.async_save()

    async def async_update_usage(self, credential_id: str, new_sign_count: int) -> None:
        await self.async_load()
        cred = self._credentials.get(credential_id)
        if cred is None:
            return
        cred.sign_count = new_sign_count
        cred.last_used_at = datetime.now(timezone.utc).isoformat()
        await self.async_save()

    async def async_remove(self, credential_id: str, user_id: str | None = None) -> bool:
        await self.async_load()
        cred = self._credentials.get(credential_id)
        if cred is None:
            return False
        if user_id is not None and cred.user_id != user_id:
            return False
        del self._credentials[credential_id]
        await self.async_save()
        return True
