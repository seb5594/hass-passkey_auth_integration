"""Load the optional WebAuthn and cryptography stack only when needed."""

from __future__ import annotations

import asyncio
from importlib import import_module
from typing import TYPE_CHECKING, Any

from .const import DEFAULT_AUTHENTICATOR_MODE

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


class LazyWebAuthnService:
    """Create the WebAuthn service off-loop on its first passkey operation."""

    def __init__(
        self,
        hass: HomeAssistant,
        rp_id: str,
        rp_name: str,
        allowed_origins: list[str],
        require_user_verification: bool = False,
        authenticator_mode: str = DEFAULT_AUTHENTICATOR_MODE,
    ) -> None:
        self._hass = hass
        self._rp_id = rp_id
        self._rp_name = rp_name
        self._allowed_origins = allowed_origins
        self._require_user_verification = require_user_verification
        self._authenticator_mode = authenticator_mode
        self._service: Any | None = None
        self._lock = asyncio.Lock()

    @property
    def rp_id(self) -> str:
        """Expose the configured RP ID without importing WebAuthn packages."""
        return self._rp_id

    @property
    def is_loaded(self) -> bool:
        """Whether WebAuthn dependencies have been imported for this entry."""
        return self._service is not None

    async def async_get(self) -> Any:
        """Return the cached service, importing its dependencies in an executor."""
        if self._service is not None:
            return self._service

        async with self._lock:
            if self._service is None:
                application = await self._hass.async_add_executor_job(
                    import_module, ".application", __package__
                )
                self._service = application.WebAuthnService(
                    rp_id=self._rp_id,
                    rp_name=self._rp_name,
                    allowed_origins=self._allowed_origins,
                    require_user_verification=self._require_user_verification,
                    authenticator_mode=self._authenticator_mode,
                )

        return self._service
