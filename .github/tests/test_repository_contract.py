"""Repository, translation, and credential serialization contracts."""

from __future__ import annotations

import json
import re
from pathlib import Path

from custom_components.passkey_fido2_auth.domain import StoredPasskeyCredential

ROOT = Path(__file__).resolve().parents[2]
COMPONENT = ROOT / "custom_components" / "passkey_fido2_auth"
HOME_ASSISTANT_CORE_LOCALES = {
    "af",
    "ar",
    "bg",
    "bn",
    "bs",
    "ca",
    "cs",
    "cy",
    "da",
    "de",
    "el",
    "en",
    "en-GB",
    "eo",
    "es",
    "es-419",
    "et",
    "eu",
    "fa",
    "fi",
    "fr",
    "fy",
    "ga",
    "gl",
    "gsw",
    "he",
    "hi",
    "hr",
    "hu",
    "hy",
    "id",
    "is",
    "it",
    "ja",
    "ka",
    "ko",
    "lb",
    "lt",
    "lv",
    "mk",
    "ml",
    "nb",
    "nl",
    "nn",
    "pl",
    "pt",
    "pt-BR",
    "ro",
    "ru",
    "sk",
    "sl",
    "sq",
    "sr",
    "sr-Latn",
    "sv",
    "ta",
    "te",
    "th",
    "tr",
    "uk",
    "ur",
    "vi",
    "zh-Hans",
    "zh-Hant",
}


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


def test_authenticator_mode_dropdown_is_translated_for_every_locale() -> None:
    for path in (COMPONENT / "translations").glob("*.json"):
        translation = json.loads(path.read_text(encoding="utf-8"))
        labels = translation["selector"]["authenticator_mode"]["options"]
        assert set(labels) == {"all", "external_keys"}, path.name
        assert all(isinstance(label, str) and label for label in labels.values())
        assert "authenticator_mode" in translation["options"]["step"]["init"]["data"]


def test_repository_has_all_published_translation_locales() -> None:
    locales = {path.stem for path in (COMPONENT / "translations").glob("*.json")}
    panel_locales = set(
        json.loads(
            (COMPONENT / "frontend" / "passkey-panel-translations.json").read_text(
                encoding="utf-8"
            )
        )
    )

    assert HOME_ASSISTANT_CORE_LOCALES <= panel_locales
    assert locales == panel_locales


def test_translations_preserve_webauthn_domains_and_urls() -> None:
    for path in (COMPONENT / "translations").glob("*.json"):
        text = path.read_text(encoding="utf-8")

        assert "ha.example.com" in text, path.name
        assert "https://" in text, path.name
        assert "http://localhost" in text, path.name
        assert "KEEP" not in text, path.name
        assert "ЗКСКЕЕП" not in text, path.name


def test_companion_panel_translations_are_complete_and_consistent() -> None:
    messages = json.loads(
        (COMPONENT / "frontend" / "passkey-panel-translations.json").read_text(
            encoding="utf-8"
        )
    )
    expected_locales = HOME_ASSISTANT_CORE_LOCALES | {"ms"}
    english_keys = set(messages["en"])
    required_keys = {"title", "add_passkey", "login_title", "login_action"}

    assert expected_locales == set(messages)
    assert {"intro", "unsupported", "confirm_remove"} <= english_keys
    for locale, translation in messages.items():
        assert set(translation) == english_keys, locale
        assert required_keys <= set(translation), locale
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
    assert "<ha-menu-button></ha-menu-button>" in panel


def test_standalone_login_uses_the_home_assistant_auth_flow() -> None:
    page = (COMPONENT / "frontend" / "passkey-login.html").read_text(encoding="utf-8")
    script = (COMPONENT / "frontend" / "passkey-login-page.js").read_text(
        encoding="utf-8"
    )
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    views = (COMPONENT / "http_views.py").read_text(encoding="utf-8")

    constants = (COMPONENT / "const.py").read_text(encoding="utf-8")
    assert 'LOGIN_PAGE_PATH = f"/auth/{DOMAIN}"' in constants
    assert "PasskeyLoginPageView" in setup
    assert "requires_auth = False" in views
    assert 'url = "/.well-known/assetlinks.json"' in views
    assert "passkey-auth-login.js" in page
    assert "navigator.credentials?.get" in script
    assert 'fetch("/auth/login_flow"' in script
    assert "fetch(`/auth/login_flow/${encodeURIComponent(flow.flow_id)}`" in script
    helpers = (COMPONENT / "frontend" / "passkey-auth-login.js").read_text(
        encoding="utf-8"
    )
    assert "getAuthorizationContext" in script
    assert "buildLoginFlowRequest" in script
    assert "buildCallbackUrl" in script
    assert 'params.get("redirect_uri") || `${origin}/?auth_callback=1`' in helpers
    assert 'target.searchParams.set("storeToken", "true")' in helpers
    assert "request.response_type" not in helpers
    assert 'context.responseType !== "code"' in helpers


def test_legacy_static_asset_fallback_uses_public_file_views() -> None:
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    views = (COMPONENT / "http_views.py").read_text(encoding="utf-8")

    assert "PasskeyFrontendAssetView(frontend_dir)" in setup
    assert "requires_auth = False" in views
    assert "if filename not in self._filenames" in views
    assert "async_register_static_paths" in setup
    assert "hass.http.register_static_path" not in setup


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
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    dev_requirements = (ROOT / ".github" / "dev" / "requirements-dev.txt").read_text(
        encoding="utf-8"
    )

    assert manifest["domain"] == COMPONENT.name
    assert manifest["config_flow"] is True
    assert manifest["categories"] == ["security_safety"]
    assert manifest["requirements"] == [
        "webauthn>=1.2.0,<2.0;python_version<'3.12'",
        "pydantic<2;python_version<'3.12'",
        "cbor2<6;python_version<'3.12'",
        "webauthn>=2.1.0,<3.0;python_version>='3.12'and(python_version<'3.14')",
        "webauthn>=2.8.0,<4.0;python_version>='3.14'",
    ]
    assert all(" " not in requirement for requirement in manifest["requirements"])
    assert f'DOMAIN = "{COMPONENT.name}"' in constants
    assert f'PROVIDER_TYPE = "{COMPONENT.name}"' in constants
    assert "add_extra_js_url(hass" not in setup
    assert "LazyWebAuthnService" in setup
    setup_entry = setup.split("async def async_setup_entry", maxsplit=1)[1]
    setup_entry = setup_entry.split("async def handle_list_credentials", maxsplit=1)[0]
    assert "await repository.async_load()" not in setup_entry
    assert "_async_patch_authorize_route" in setup
    assert "passkey-auth-login.js" in setup
    assert "passkey-auth-redirect.js" in setup
    assert '"/auth/authorize"' in setup
    assert "webauthn>=2.1.0,<3.0" in dev_requirements
    version = manifest["version"]
    assert re.fullmatch(r"\d{4}\.\d{2}\.\d{2}(?:\.\d+)?", version)
    assert hacs["homeassistant"]
    assert hacs["zip_release"] is True
    assert hacs["filename"] == f"{COMPONENT.name}.zip"


def test_readme_identifies_the_current_pre_release() -> None:
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    german = (ROOT / "README.de.md").read_text(encoding="utf-8")
    manifest = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]

    for readme in (english, german):
        assert version in readme
    assert "Pre-release · dev build 31:" in english
    assert "pre-release marker on GitHub" in english
    assert "Vorabversion · Dev-Build 31:" in german
    assert "Stable release:" not in english
    assert "Stabile Veröffentlichung:" not in german


def test_standard_provider_selection_uses_overlay_and_keeps_direct_page() -> None:
    bridge = (COMPONENT / "frontend" / "passkey-auth-redirect.js").read_text(
        encoding="utf-8"
    )
    page = (COMPONENT / "frontend" / "passkey-login-page.js").read_text(
        encoding="utf-8"
    )
    login_page = (COMPONENT / "frontend" / "passkey-login.html").read_text(
        encoding="utf-8"
    )
    constants = (COMPONENT / "const.py").read_text(encoding="utf-8")

    assert '"pick-auth-provider"' in bridge
    assert "completePasskeyLogin" in bridge
    assert "takePreloadedPasskeyLoginOptions" in bridge
    assert "preloadPasskeyLoginOptions" in bridge
    assert "userActivation" not in bridge
    assert "fallbackToDedicatedPage" not in bridge
    assert "clearLoadingOverlay" in bridge
    assert "backdrop-filter: blur(9px)" in bridge
    assert "logo.png" in bridge
    assert (COMPONENT / "frontend" / "logo.png").is_file()
    assert '"passkey_error"' in page
    assert 'LOGIN_PAGE_PATH = f"/auth/{DOMAIN}"' in constants
    assert 'id="passkey-login"' in login_page


def test_passkey_manager_panel_uses_sidebar_menu_without_login_card() -> None:
    panel = (COMPONENT / "frontend" / "passkey-manager-panel.js").read_text(
        encoding="utf-8"
    )

    assert "<ha-menu-button></ha-menu-button>" in panel
    assert "/auth/passkey_fido2_auth" not in panel
    assert 'aria-labelledby="register-heading"' in panel


def test_compatibility_workflow_opts_into_five_year_and_backward_probes() -> None:
    settings = json.loads((ROOT / ".github" / "ha-compatibility.json").read_text())
    workflow = (ROOT / ".github" / "workflows" / "compat.yml").read_text()
    probe_job = workflow.split("\n  probe-backwards:\n", maxsplit=1)[1]
    probe_job_settings = probe_job.split("    steps:\n", maxsplit=1)[0]

    assert settings == {"five_year": True, "probe_backwards": True}
    assert "CFLAGS: -Wno-error=incompatible-pointer-types" in probe_job_settings


def test_native_mfa_wiring_and_user_documentation() -> None:
    setup = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    mfa = (COMPONENT / "mfa_provider.py").read_text(encoding="utf-8")
    bridge = (COMPONENT / "frontend" / "passkey-auth-redirect.js").read_text(
        encoding="utf-8"
    )
    english = (ROOT / "README.md").read_text(encoding="utf-8")
    german = (ROOT / "README.de.md").read_text(encoding="utf-8")
    native_mfa_tests = (ROOT / ".github" / "ha_tests" / "test_native_mfa.py").read_text(
        encoding="utf-8"
    )
    authorize_tests = (ROOT / ".github" / "ha_tests" / "test_login_page.py").read_text(
        encoding="utf-8"
    )

    assert "_mfa_modules" in setup
    assert "async_is_user_setup" in mfa
    assert "import probatio as _schema" in mfa
    assert "import voluptuous as _schema" in mfa
    assert "hmac.compare_digest(authenticated_user_id, user_id)" in mfa
    assert "mfa_module_id === DOMAIN" in bridge
    assert "passkey_response: JSON.stringify" in bridge
    assert "/auth/login_flow/${encodeURIComponent(step.flow_id)}" in bridge
    assert "pytest.skip(" not in native_mfa_tests
    assert "pytest.skip(" not in authorize_tests
    assert "second factor (MFA)" in english
    assert "zweite Anmeldestufe (MFA)" in german


def test_test_helpers_live_under_github_and_trigger_compatibility_workflow() -> None:
    assert (ROOT / ".github" / "tests_support" / "performance_reporting.py").is_file()
    assert not (ROOT / "tests_support").exists()

    workflow = (ROOT / ".github" / "workflows" / "compat.yml").read_text(
        encoding="utf-8"
    )
    assert workflow.count(".github/tests_support/**") == 2
