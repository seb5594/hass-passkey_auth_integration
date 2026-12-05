# AGENTS.md — Engineering & Architecture Specification

This file defines the mandatory architecture, security invariants, Home Assistant Core integration patterns, and coding rules for `hass-passkey-auth-integration` maintained by **Sebastian Schmidt (`seb5594`)**.

---

## 1. Core Architectural Mission

Unlike MFA-only modules (`AuthModule`), `passkey_fido2_auth` implements a **first-class Home Assistant `AuthProvider`** (`homeassistant.auth.providers.AuthProvider`) dynamically injected at runtime so beginners can enable passwordless FIDO2 / WebAuthn login (especially **YubiKey Security Key NFC** and **YubiKey 5 NFC**) without editing `configuration.yaml`, while preserving the built-in `homeassistant` (username + password) provider.

---

## 2. Clean 4-Layer Structure

1. **Domain Layer (`custom_components/passkey_fido2_auth/domain/`)**
   - Pure Python dataclasses, enums, and domain exceptions (`StoredPasskeyCredential`, `AuthChallenge`, `PasskeyDomainError`).
   - Zero Home Assistant or HTTP imports.
2. **Application Layer (`custom_components/passkey_fido2_auth/application/`)**
   - `WebAuthnService`: Wraps `webauthn` (`generate_registration_options`, `verify_registration_response`, `generate_authentication_options`, `verify_authentication_response`) with strict RP ID, Origin, User Verification (`preferred`), and `sign_count` clone detection.
   - `ChallengeStore`: In-memory single-use TTL store (`120s`) preventing replay attacks.
3. **Infrastructure Layer (`custom_components/passkey_fido2_auth/infrastructure/`)**
   - `CredentialRepository`: Persists registered credentials and sign counts in Home Assistant `.storage` (`homeassistant.helpers.storage.Store`).
4. **Presentation & HA Core Layer (`custom_components/passkey_fido2_auth/` + `frontend/`)**
   - `auth_provider.py`: `PasskeyAuthProvider(AuthProvider)` + `PasskeyLoginFlow(LoginFlow)` implementing Home Assistant's native login state machine (`async_step_init`).
   - `__init__.py`: Dynamically registers `PasskeyAuthProvider` into `hass.auth._providers` without disabling the default `homeassistant` provider, registers static frontend JS via `hass.http.async_register_static_paths([StaticPathConfig(...)])`, and exposes HTTP endpoints.
   - `http_views.py`: Authenticated registration endpoints (`/api/passkey_fido2_auth/register/options`, `/api/passkey_fido2_auth/register/verify`, `/api/passkey_fido2_auth/credentials`) and unauthenticated login challenge endpoint (`/api/passkey_fido2_auth/login/options`).
   - `frontend/passkey-auth-login.js`: Implements WebAuthn on the integration's dedicated public sign-in page and provides the logged-in passkey enrollment helper.
   - Core 2026.12 serves `/auth/authorize` from the frontend package's static `authorize.html` template and does not inject integration extra modules into it. The integration uses a guarded, route-local response hook to load a tiny provider redirect script there; keep `/auth/passkey_fido2_auth` as the fallback if Core changes that private route API.

---

## 3. Non-Negotiable Technical & Security Rules

- **Preserve Password Login:** Never remove or shadow the built-in `("homeassistant", None)` provider. Both providers must coexist in `hass.auth._providers`.
- **WebAuthn library compatibility:** Keep Python-version-specific dependency lanes in `manifest.json`; validate each lane through the HA compatibility matrix and supported architecture builds.
- **Modern HA APIs:**
  - Always use `await hass.http.async_register_static_paths([StaticPathConfig(...)])` (never deprecated `register_static_path`).
  - Always pass `step_id=...` explicitly in `LoginFlow` and `ConfigFlow` results.
- **YubiKey Compatibility:**
  - Default `resident_key=ResidentKeyRequirement.PREFERRED` so both discoverable credentials (YubiKey 5 NFC) and non-discoverable credentials (older YubiKey Security Key NFC) work seamlessly.
  - Default `user_verification=UserVerificationRequirement.PREFERRED` so keys without a configured FIDO2 PIN still authenticate via capacitive touch / NFC tap.
- **Attribution Requirement:**
  - Keep the visible attribution link `"Passkey support provided by seb5594"` pointing to `https://github.com/seb5594` in documentation and the login UI footer.

---

## 4. Testing & Quality Gates

- Fast unit, storage-model, translation, and repository-contract tests belong in `.github/tests/` to match `seb5594/hass-workflows`.
- Tests that boot a genuine Home Assistant core belong in `.github/ha_tests/` and run in the Compatibility matrix from the `hacs.json` minimum.
- Cover domain serialization, challenge lifecycle and replay handling, WebAuthn option generation and verification, config-flow validation, legacy credential migration, and translation-key parity.
- Code must use `from __future__ import annotations`, full PEP 484 type hints, and pass `flake8` and `hacs/action`.
