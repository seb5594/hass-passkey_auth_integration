"""Unit tests for Passkey / WebAuthn domain & application layers."""

from __future__ import annotations

import time
from time import perf_counter
from types import SimpleNamespace

import pytest
from tests_support.performance_reporting import report_performance_metric

from custom_components.passkey_fido2_auth.application import webauthn_service
from custom_components.passkey_fido2_auth.application.webauthn_service import (
    ChallengeStore,
    WebAuthnService,
)
from custom_components.passkey_fido2_auth.domain import (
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


def test_challenge_store_uses_unique_cryptographic_values() -> None:
    store = ChallengeStore()
    first = store.issue(purpose="authentication")
    second = store.issue(purpose="authentication")

    assert first.challenge_id != second.challenge_id
    assert len(first.challenge_bytes) == 32
    assert first.challenge_bytes != second.challenge_bytes


def test_challenge_store_rejects_wrong_purpose_and_cannot_replay() -> None:
    store = ChallengeStore()
    challenge = store.issue(purpose="registration", user_id="user-1")

    with pytest.raises(PasskeyDomainError, match="purpose mismatch"):
        store.consume(challenge.challenge_id, expected_purpose="authentication")
    with pytest.raises(PasskeyDomainError, match="not found or expired"):
        store.consume(challenge.challenge_id, expected_purpose="registration")


def test_challenge_store_bounds_pending_challenges() -> None:
    store = ChallengeStore(max_pending=2)
    first = store.issue(purpose="authentication")
    store.issue(purpose="registration", user_id="user-1")

    with pytest.raises(PasskeyDomainError, match="Too many active"):
        store.issue(purpose="authentication")

    store.consume(first.challenge_id, expected_purpose="authentication")
    assert store.issue(purpose="authentication")


def test_challenge_store_burst_performance_stays_below_event_loop_budget(
    capsys,
) -> None:
    """A login-options burst must not turn active challenges into an O(n²) scan."""
    durations_ms = []
    for _ in range(3):
        store = ChallengeStore(max_pending=5_000)
        started = perf_counter()
        for _ in range(4_000):
            store.issue(purpose="authentication")
        durations_ms.append((perf_counter() - started) * 1000)

    p95_ms = max(durations_ms)
    with capsys.disabled():
        report_performance_metric(
            "ChallengeStore burst: 4,000 pending challenges, 3 runs; "
            f"p95 total={p95_ms:.2f} ms"
        )
    assert p95_ms < 100, f"4,000 challenge issue p95: {p95_ms:.2f} ms (limit 100 ms)"


def test_registration_options_exclude_existing_credentials() -> None:
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
    )
    existing = StoredPasskeyCredential(
        credential_id="dGVzdC1jcmVkLWlk",
        public_key="dGVzdC1wdWJrZXk",
        user_id="ha-user-123",
        username="sebastian",
        label="Existing key",
    )

    _, options = svc.begin_registration(
        user_id="ha-user-123",
        username="sebastian",
        display_name="Sebastian Schmidt",
        existing_credentials=[existing],
    )

    assert options["excludeCredentials"][0]["id"] == existing.credential_id


def test_legacy_webauthn_receives_a_text_user_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    def generate(**kwargs: object) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(webauthn_service, "_WEBAUTHN_MAJOR_VERSION", 1)
    monkeypatch.setattr(webauthn_service, "generate_registration_options", generate)
    monkeypatch.setattr(webauthn_service, "options_to_json", lambda _: "{}")

    webauthn_service.WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    ).begin_registration("legacy-user", "user", "User", [])

    assert calls[0]["user_id"] == "legacy-user"


@pytest.mark.parametrize("major_version", [2, 3])
def test_modern_webauthn_receives_a_bytes_user_id(
    monkeypatch: pytest.MonkeyPatch, major_version: int
) -> None:
    calls: list[dict[str, object]] = []

    def generate(**kwargs: object) -> object:
        calls.append(kwargs)
        return object()

    monkeypatch.setattr(webauthn_service, "_WEBAUTHN_MAJOR_VERSION", major_version)
    monkeypatch.setattr(webauthn_service, "generate_registration_options", generate)
    monkeypatch.setattr(webauthn_service, "options_to_json", lambda _: "{}")

    webauthn_service.WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    ).begin_registration("modern-user", "user", "User", [])

    assert calls[0]["user_id"] == b"modern-user"


def test_required_user_verification_is_reflected_in_options() -> None:
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
        require_user_verification=True,
    )

    _, registration = svc.begin_registration("user-1", "user", "User", [])
    _, authentication = svc.begin_authentication([])

    assert registration["authenticatorSelection"]["userVerification"] == "required"
    assert authentication["userVerification"] == "required"


def test_registration_verification_stores_public_credential(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    )
    challenge_id, _ = svc.begin_registration("user-1", "user", "User", [])
    monkeypatch.setattr(
        "custom_components.passkey_fido2_auth.application.webauthn_service.verify_registration_response",
        lambda **_: SimpleNamespace(
            credential_id=b"credential-id",
            credential_public_key=b"public-key",
            sign_count=2,
            aaguid="test-aaguid",
        ),
    )

    credential = svc.complete_registration(
        challenge_id,
        user_id="user-1",
        username="user",
        label="  Office key  ",
        credential_json={"response": {"transports": ["usb", "nfc"]}},
    )

    assert credential.credential_id == "Y3JlZGVudGlhbC1pZA"
    assert credential.public_key == "cHVibGljLWtleQ"
    assert credential.label == "Office key"
    assert credential.transports == ["usb", "nfc"]
    assert credential.sign_count == 2
    assert credential.aaguid == "test-aaguid"


def test_registration_rejects_user_mismatch_before_verification() -> None:
    svc = WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    )
    challenge_id, _ = svc.begin_registration("user-1", "user", "User", [])

    with pytest.raises(PasskeyDomainError, match="user mismatch"):
        svc.complete_registration(challenge_id, "user-2", "user", "Key", {})


def test_authentication_verification_returns_updated_sign_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    )
    credential = StoredPasskeyCredential(
        credential_id="Y3JlZGVudGlhbC1pZA",
        public_key="cHVibGljLWtleQ",
        user_id="user-1",
        username="user",
        label="Key",
        sign_count=4,
    )
    challenge_id, _ = svc.begin_authentication([credential])
    calls: list[dict[str, object]] = []

    def verify(**kwargs: object) -> SimpleNamespace:
        calls.append(kwargs)
        return SimpleNamespace(new_sign_count=5)

    monkeypatch.setattr(
        "custom_components.passkey_fido2_auth.application.webauthn_service.verify_authentication_response",
        verify,
    )

    new_count = svc.complete_authentication(
        challenge_id, {"id": "credential"}, credential
    )

    assert new_count == 5
    assert calls[0]["credential_current_sign_count"] == 4
    assert calls[0]["expected_rp_id"] == "ha.example.com"
    assert calls[0]["expected_origin"] == ["https://ha.example.com"]


def test_authentication_verification_errors_are_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = WebAuthnService(
        "ha.example.com", "Home Assistant", ["https://ha.example.com"]
    )
    credential = StoredPasskeyCredential(
        credential_id="Y3JlZGVudGlhbC1pZA",
        public_key="cHVibGljLWtleQ",
        user_id="user-1",
        username="user",
        label="Key",
    )
    challenge_id, _ = svc.begin_authentication([credential])

    def reject(**_: object) -> None:
        raise ValueError("bad signature")

    monkeypatch.setattr(
        "custom_components.passkey_fido2_auth.application.webauthn_service.verify_authentication_response",
        reject,
    )

    with pytest.raises(PasskeyDomainError, match="Passkey authentication failed"):
        svc.complete_authentication(challenge_id, {}, credential)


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
    assert reg_opts["authenticatorSelection"]["residentKey"] == "required"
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
    # A discoverable request lets the browser and OS offer Bitwarden and other
    # passkey providers. The server still checks the returned ID against storage.
    assert "allowCredentials" not in auth_opts
    assert "hints" not in auth_opts


def test_default_authentication_options_enable_discoverable_passkeys() -> None:
    """The default request leaves provider discovery to the browser."""
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
    )
    credentials = [
        StoredPasskeyCredential(
            credential_id="eXViaWtleS1jcmVk",
            public_key="eXViaWtleS1wdWJrZXk",
            user_id="ha-user-123",
            username="sebastian",
            label="YubiKey",
            transports=["usb", "nfc"],
        ),
        StoredPasskeyCredential(
            credential_id="Yml0d2FyZGVuLWNyZWQ",
            public_key="Yml0d2FyZGVuLXB1YmtleQ",
            user_id="ha-user-123",
            username="sebastian",
            label="Bitwarden",
            transports=["internal"],
        ),
    ]

    _, options = svc.begin_authentication(credentials)

    assert "allowCredentials" not in options
    assert "hints" not in options


def test_registration_exclusion_options_do_not_hint_security_key_transport() -> None:
    """Existing USB/NFC keys must not steer a new registration away from Bitwarden."""
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
    )
    existing = StoredPasskeyCredential(
        credential_id="eXViaWtleS1jcmVk",
        public_key="eXViaWtleS1wdWJrZXk",
        user_id="ha-user-123",
        username="sebastian",
        label="YubiKey",
        transports=["usb", "nfc"],
    )

    _, options = svc.begin_registration(
        user_id="ha-user-123",
        username="sebastian",
        display_name="Sebastian Schmidt",
        existing_credentials=[existing],
    )

    assert len(options["excludeCredentials"]) == 1
    assert options["excludeCredentials"][0]["id"] == existing.credential_id
    assert "transports" not in options["excludeCredentials"][0]


def test_external_security_key_mode_guides_registration_and_authentication() -> None:
    svc = WebAuthnService(
        rp_id="ha.example.com",
        rp_name="Home Assistant",
        allowed_origins=["https://ha.example.com"],
        authenticator_mode="external_keys",
    )
    credential = StoredPasskeyCredential(
        credential_id="eXViaWtleS1jcmVk",
        public_key="eXViaWtleS1wdWJrZXk",
        user_id="ha-user-123",
        username="sebastian",
        label="YubiKey",
        transports=["usb", "nfc"],
    )

    _, registration = svc.begin_registration(
        "ha-user-123", "sebastian", "Sebastian", []
    )
    _, authentication = svc.begin_authentication([credential])

    selection = registration["authenticatorSelection"]
    assert selection["authenticatorAttachment"] == "cross-platform"
    assert selection["residentKey"] == "preferred"
    assert authentication["hints"] == ["security-key"]
    assert authentication["allowCredentials"][0]["id"] == credential.credential_id
    assert "transports" not in authentication["allowCredentials"][0]


def test_external_security_key_mode_rejects_platform_authenticator_report() -> None:
    svc = WebAuthnService(
        "ha.example.com",
        "Home Assistant",
        ["https://ha.example.com"],
        authenticator_mode="external_keys",
    )
    credential = StoredPasskeyCredential(
        credential_id="Y3JlZGVudGlhbC1pZA",
        public_key="cHVibGljLWtleQ",
        user_id="user-1",
        username="user",
        label="Key",
    )
    challenge_id, _ = svc.begin_authentication([credential])

    with pytest.raises(PasskeyDomainError, match="external security keys"):
        svc.complete_authentication(
            challenge_id,
            {"id": "credential", "authenticatorAttachment": "platform"},
            credential,
        )


def test_external_security_key_mode_rejects_platform_registration_report() -> None:
    svc = WebAuthnService(
        "ha.example.com",
        "Home Assistant",
        ["https://ha.example.com"],
        authenticator_mode="external_keys",
    )
    challenge_id, _ = svc.begin_registration("user-1", "user", "User", [])

    with pytest.raises(PasskeyDomainError, match="external security keys"):
        svc.complete_registration(
            challenge_id,
            "user-1",
            "user",
            "Platform passkey",
            {"authenticatorAttachment": "platform"},
        )
