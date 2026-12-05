"""Repository, translation, and credential serialization contracts."""

from __future__ import annotations

import json
from pathlib import Path

from custom_components.passkey_fido2_auth.domain import StoredPasskeyCredential

ROOT = Path(__file__).resolve().parents[2]
COMPONENT = ROOT / "custom_components" / "passkey_fido2_auth"


def test_strings_are_the_canonical_english_translation() -> None:
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    english = json.loads(
        (COMPONENT / "translations" / "en.json").read_text(encoding="utf-8")
    )

    assert strings == english


def test_all_translations_have_the_same_keys_as_english() -> None:
    english = json.loads(
        (COMPONENT / "translations" / "en.json").read_text(encoding="utf-8")
    )

    for path in (COMPONENT / "translations").glob("*.json"):
        translation = json.loads(path.read_text(encoding="utf-8"))
        assert _key_shape(translation) == _key_shape(english), path.name


def test_repository_has_all_published_translation_locales() -> None:
    locales = {path.stem for path in (COMPONENT / "translations").glob("*.json")}

    assert {"de", "en", "es", "fr", "it", "nl", "pl", "pt-BR"} <= locales


def test_companion_panel_translations_are_complete_and_consistent() -> None:
    messages = json.loads(
        (COMPONENT / "frontend" / "passkey-panel-translations.json").read_text(
            encoding="utf-8"
        )
    )
    expected_locales = {"de", "en", "es", "fr", "it", "nl", "pl", "pt-BR"}
    english_keys = set(messages["en"])

    assert expected_locales <= set(messages)
    assert {
        "title",
        "intro",
        "add_passkey",
        "unsupported",
        "confirm_remove",
    } <= english_keys
    for locale, translation in messages.items():
        assert set(translation) == english_keys, locale
        assert all(
            isinstance(value, str) and value for value in translation.values()
        ), locale


def test_companion_panel_is_registered_for_regular_users() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    panel = (COMPONENT / "frontend" / "passkey-manager-panel.js").read_text(
        encoding="utf-8"
    )

    assert "panel_custom" in manifest["dependencies"]
    assert "require_admin=False" in setup
    assert "passkey-manager-panel.js" in setup
    assert 'customElements.define("ha-passkey-fido2-auth-panel"' in panel
    assert '"/register/options"' in panel
    assert '"/register/verify"' in panel
    assert '"/credentials"' in panel


def _key_shape(value: object) -> object:
    if isinstance(value, dict):
        return {key: _key_shape(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_key_shape(child) for child in value]
    return None


def test_credential_round_trip_preserves_private_and_public_data() -> None:
    credential = StoredPasskeyCredential(
        credential_id="credential-id",
        public_key="encoded-public-key",
        user_id="user-1",
        username="sebastian",
        label="Security key",
        sign_count=8,
        transports=["usb", "nfc"],
        aaguid="test-aaguid",
        created_at="2026-01-02T03:04:05+00:00",
        last_used_at="2026-02-03T04:05:06+00:00",
    )

    restored = StoredPasskeyCredential.from_dict(credential.to_dict())

    assert restored == credential
    assert restored.to_public_dict() == {
        "credential_id": "credential-id",
        "user_id": "user-1",
        "username": "sebastian",
        "label": "Security key",
        "sign_count": 8,
        "transports": ["usb", "nfc"],
        "created_at": "2026-01-02T03:04:05+00:00",
        "last_used_at": "2026-02-03T04:05:06+00:00",
    }
    assert "public_key" not in restored.to_public_dict()


def test_manifest_and_hacs_metadata_describe_the_component() -> None:
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    constants = (COMPONENT / "const.py").read_text(encoding="utf-8")

    assert manifest["domain"] == COMPONENT.name
    assert manifest["config_flow"] is True
    assert f'DOMAIN = "{COMPONENT.name}"' in constants
    assert f'PROVIDER_TYPE = "{COMPONENT.name}"' in constants
    assert hacs["homeassistant"]
    assert hacs["zip_release"] is True
    assert hacs["filename"] == f"{COMPONENT.name}.zip"
