"""Unit tests for Passkey / WebAuthn domain & application layers."""

from __future__ import annotations

import time
import pytest

from custom_components.passkey_auth.application.webauthn_service import (
    ChallengeStore,
    WebAuthnService,
)
from custom_components.passkey_auth.domain import (
    PasskeyDomainError,
    StoredPasskeyCredential,
)


def test_challenge_store_single_use_and_ttl() -> None:
    store = ChallengeStore(ttl_seconds=60)
    ch = store.issue(purpose="authentication")
    consumed = store.consume(ch.challenge_id, expected_purpose="authentication")
    assert consumed.challenge_bytes == ch.challenge_bytes

    # Second consume must fail (replay protection)
    with pytest.raises(PasskeyDomainError):
        store.consume(ch.challenge_id, expected_purpose="authentication")


def test_challenge_store_expired_rejected() -> None:
    store = ChallengeStore(ttl_seconds=-1)
    ch = store.issue(purpose="registration", user_id="user-1")
    assert ch.expires_at_monotonic < time.monotonic()
    with pytest.raises(PasskeyDomainError):
        store.consume(ch.challenge_id, expected_purpose="registration")


def test_begin_registration_and_authentication_options() -> None:
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
        require_user_verification=False,
    )
    reg_cid, reg_opts = svc.begin_registration(
        user_id="ha-user-123",
        username="sebastian",
        display_name="Sebastian Schmidt",
        existing_credentials=[],
    )
    assert reg_cid
    assert reg_opts["rp"]["id"] == "ha.example.com"
    assert reg_opts["authenticatorSelection"]["residentKey"] == "preferred"
    assert reg_opts["authenticatorSelection"]["userVerification"] == "preferred"

    dummy_cred = StoredPasskeyCredential(
        credential_id="dGVzdC1jcmVkLWlk",
        public_key="dGVzdC1wdWJrZXk",
        user_id="ha-user-123",
        username="sebastian",
        label="YubiKey Security Key NFC",
        transports=["usb", "nfc"],
    )
    auth_cid, auth_opts = svc.begin_authentication([dummy_cred])
    assert auth_cid
    assert auth_opts["rpId"] == "ha.example.com"
    assert len(auth_opts["allowCredentials"]) == 1
    assert auth_opts["allowCredentials"][0]["transports"] == ["usb", "nfc"]
