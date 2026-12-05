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
    assert hacs["filename"] == f'{COMPONENT.name}.zip'
