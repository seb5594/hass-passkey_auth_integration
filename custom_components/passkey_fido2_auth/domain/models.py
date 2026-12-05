"""Pure-Python domain models for FIDO2 / WebAuthn Passkey credentials."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


class PasskeyDomainError(Exception):
    """Base domain exception for WebAuthn / Passkey operations."""


@dataclass(slots=True)
class StoredPasskeyCredential:
    """Represents a registered FIDO2/WebAuthn authenticator (e.g. YubiKey NFC)."""

    credential_id: str  # base64url encoded
    public_key: str  # base64url encoded COSE public key
    user_id: str  # Home Assistant user.id
    username: str  # Home Assistant username / display name
    label: str  # Human-friendly device label (e.g. 'YubiKey 5 NFC')
    sign_count: int = 0
    transports: list[str] = field(default_factory=list)
    aaguid: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_used_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize credential for persistent JSON storage."""
        return {
            "credential_id": self.credential_id,
            "public_key": self.public_key,
            "user_id": self.user_id,
            "username": self.username,
            "label": self.label,
            "sign_count": self.sign_count,
            "transports": list(self.transports),
            "aaguid": self.aaguid,
            "created_at": self.created_at,
            "last_used_at": self.last_used_at,
        }

    def to_public_dict(self) -> dict[str, Any]:
        """Serialize safe metadata without sensitive key bytes."""
        return {
            "credential_id": self.credential_id,
            "user_id": self.user_id,
            "username": self.username,
            "label": self.label,
            "sign_count": self.sign_count,
            "transports": list(self.transports),
            "created_at": self.created_at,
            "last_used_at": self.last_used_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StoredPasskeyCredential:
        """Rehydrate credential from stored dictionary."""
        return cls(
            credential_id=str(data["credential_id"]),
            public_key=str(data["public_key"]),
            user_id=str(data["user_id"]),
            username=str(data.get("username", "")),
            label=str(data.get("label", "Security Key")),
            sign_count=int(data.get("sign_count", 0)),
            transports=list(data.get("transports", [])),
            aaguid=str(data.get("aaguid", "")),
            created_at=str(
                data.get("created_at", datetime.now(timezone.utc).isoformat())
            ),
            last_used_at=data.get("last_used_at"),
        )


@dataclass(frozen=True, slots=True)
class AuthChallenge:
    """Single-use cryptographic challenge bound to a registration or login ceremony."""

    challenge_id: str
    challenge_bytes: bytes
    purpose: str  # "registration" or "authentication"
    expires_at_monotonic: float
    user_id: str | None = None
