"""FIDO2 / WebAuthn registration & assertion verification service."""

from __future__ import annotations

from collections import OrderedDict
from importlib.metadata import version as package_version
import json
import secrets
from threading import Lock
import time
from typing import Any

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from ..domain import AuthChallenge, PasskeyDomainError, StoredPasskeyCredential

_WEBAUTHN_MAJOR_VERSION = int(package_version("webauthn").split(".", maxsplit=1)[0])


class ChallengeStore:
    """Single-use challenge registry with bounded size and amortized O(1) expiry."""

    def __init__(self, ttl_seconds: int = 120, max_pending: int = 10_000) -> None:
        if max_pending < 1:
            raise ValueError("max_pending must be greater than zero")
        self._ttl = ttl_seconds
        # Authentication and registration verification run in Home Assistant's
        # executor. Keep the shared challenge registry safe across that worker
        # thread and the event loop issuing new challenges.
        self._lock = Lock()
        # A challenge's expiry increases with its issue time, so oldest-first
        # eviction avoids scanning every active challenge on every request.
        self._items: OrderedDict[str, AuthChallenge] = OrderedDict()
        self._max_pending = max_pending

    def issue(self, purpose: str, user_id: str | None = None) -> AuthChallenge:
        with self._lock:
            self._purge_expired()
            if len(self._items) >= self._max_pending:
                raise PasskeyDomainError("Too many active WebAuthn challenges.")
            challenge_id = secrets.token_urlsafe(24)
            challenge = AuthChallenge(
                challenge_id=challenge_id,
                challenge_bytes=secrets.token_bytes(32),
                purpose=purpose,
                expires_at_monotonic=time.monotonic() + self._ttl,
                user_id=user_id,
            )
            self._items[challenge_id] = challenge
            return challenge

    def consume(self, challenge_id: str, expected_purpose: str) -> AuthChallenge:
        with self._lock:
            self._purge_expired()
            challenge = self._items.pop(challenge_id, None)
            if challenge is None:
                raise PasskeyDomainError("Challenge not found or expired.")
            if challenge.purpose != expected_purpose:
                raise PasskeyDomainError("Challenge purpose mismatch.")
            if time.monotonic() > challenge.expires_at_monotonic:
                raise PasskeyDomainError("Challenge has expired.")
            return challenge

    def _purge_expired(self) -> None:
        now = time.monotonic()
        while self._items:
            oldest = next(iter(self._items.values()))
            if now <= oldest.expires_at_monotonic:
                break
            self._items.popitem(last=False)


def _parse_transports(raw: list[str]) -> list[AuthenticatorTransport]:
    result: list[AuthenticatorTransport] = []
    for item in raw:
        try:
            result.append(AuthenticatorTransport(item))
        except ValueError:
            continue
    return result


class WebAuthnService:
    """Coordinates FIDO2/WebAuthn options generation and cryptographic verification."""

    def __init__(
        self,
        rp_id: str,
        rp_name: str,
        allowed_origins: list[str],
        require_user_verification: bool = False,
        challenge_ttl_seconds: int = 120,
    ) -> None:
        self.rp_id = rp_id
        self.rp_name = rp_name
        self.allowed_origins = allowed_origins
        self.require_user_verification = require_user_verification
        self.challenges = ChallengeStore(ttl_seconds=challenge_ttl_seconds)

    def _uv_requirement(self) -> UserVerificationRequirement:
        return (
            UserVerificationRequirement.REQUIRED
            if self.require_user_verification
            else UserVerificationRequirement.PREFERRED
        )

    def begin_registration(
        self,
        user_id: str,
        username: str,
        display_name: str,
        existing_credentials: list[StoredPasskeyCredential],
    ) -> tuple[str, dict[str, Any]]:
        """Generate WebAuthn navigator.credentials.create() options."""
        challenge = self.challenges.issue(purpose="registration", user_id=user_id)
        exclude = [
            PublicKeyCredentialDescriptor(
                id=base64url_to_bytes(cred.credential_id),
                transports=_parse_transports(cred.transports),
            )
            for cred in existing_credentials
        ]
        options = generate_registration_options(
            rp_id=self.rp_id,
            rp_name=self.rp_name,
            # py_webauthn 1.x accepts a string and encodes it internally; 2.x
            # changed this argument to bytes. Keep both supported API generations.
            user_id=user_id if _WEBAUTHN_MAJOR_VERSION < 2 else user_id.encode("utf-8"),
            user_name=username,
            user_display_name=display_name or username,
            challenge=challenge.challenge_bytes,
            exclude_credentials=exclude,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=self._uv_requirement(),
            ),
        )
        return challenge.challenge_id, json.loads(options_to_json(options))

    def complete_registration(
        self,
        challenge_id: str,
        user_id: str,
        username: str,
        label: str,
        credential_json: dict[str, Any],
    ) -> StoredPasskeyCredential:
        """Verify attestation response from YubiKey / Passkey and build credential record."""
        challenge = self.challenges.consume(challenge_id, expected_purpose="registration")
        if challenge.user_id != user_id:
            raise PasskeyDomainError("Challenge user mismatch during registration.")

        try:
            verification = verify_registration_response(
                credential=credential_json,
                expected_challenge=challenge.challenge_bytes,
                expected_rp_id=self.rp_id,
                expected_origin=self.allowed_origins,
                require_user_verification=self.require_user_verification,
            )
        except Exception as err:
            raise PasskeyDomainError(f"Passkey registration verification failed: {err}") from err

        raw_transports = (
            credential_json.get("response", {}).get("transports")
            or credential_json.get("transports")
            or []
        )
        return StoredPasskeyCredential(
            credential_id=bytes_to_base64url(verification.credential_id),
            public_key=bytes_to_base64url(verification.credential_public_key),
            user_id=user_id,
            username=username,
            label=label.strip()[:80] or "Passkey",
            sign_count=verification.sign_count,
            transports=[str(t) for t in raw_transports],
            aaguid=str(verification.aaguid),
        )

    def begin_authentication(
        self,
        allowed_credentials: list[StoredPasskeyCredential],
    ) -> tuple[str, dict[str, Any]]:
        """Generate WebAuthn navigator.credentials.get() options.

        Includes registered credential descriptors (with USB + NFC hints) so both
        Resident-Key YubiKeys and older Non-Resident YubiKey Security Key NFC devices
        work seamlessly.
        """
        challenge = self.challenges.issue(purpose="authentication")
        allow_list = [
            PublicKeyCredentialDescriptor(
                id=base64url_to_bytes(cred.credential_id),
                transports=_parse_transports(cred.transports)
                or [AuthenticatorTransport.USB, AuthenticatorTransport.NFC, AuthenticatorTransport.INTERNAL],
            )
            for cred in allowed_credentials
        ]
        options = generate_authentication_options(
            rp_id=self.rp_id,
            challenge=challenge.challenge_bytes,
            allow_credentials=allow_list,
            user_verification=self._uv_requirement(),
        )
        return challenge.challenge_id, json.loads(options_to_json(options))

    def complete_authentication(
        self,
        challenge_id: str,
        credential_json: dict[str, Any],
        stored_credential: StoredPasskeyCredential,
    ) -> int:
        """Verify cryptographic assertion and return updated sign_count."""
        challenge = self.challenges.consume(challenge_id, expected_purpose="authentication")
        try:
            verification = verify_authentication_response(
                credential=credential_json,
                expected_challenge=challenge.challenge_bytes,
                expected_rp_id=self.rp_id,
                expected_origin=self.allowed_origins,
                credential_public_key=base64url_to_bytes(stored_credential.public_key),
                credential_current_sign_count=stored_credential.sign_count,
                require_user_verification=self.require_user_verification,
            )
        except Exception as err:
            raise PasskeyDomainError(f"Passkey authentication failed: {err}") from err

        return verification.new_sign_count
