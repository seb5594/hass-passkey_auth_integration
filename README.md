# 🔐 Home Assistant Passkey / FIDO2 / WebAuthn Auth Provider

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![WebAuthn / FIDO2](https://img.shields.io/badge/Auth-FIDO2%20%2F%20WebAuthn-84bd00.svg)](https://www.w3.org/TR/webauthn-2/)
[![YubiKey Ready](https://img.shields.io/badge/Hardware-YubiKey%20NFC%20%26%20USB-ffcc15.svg)](https://www.yubico.com/)
[![Maintainer](https://img.shields.io/badge/Developer-seb5594-181c26.svg)](https://github.com/seb5594)

A **native Home Assistant Authentication Provider** custom integration enabling **passwordless login** via **FIDO2 / WebAuthn Passkeys**, **YubiKey Security Key NFC**, **YubiKey 5 NFC**, Touch ID, Face ID, and Windows Hello — with **zero `configuration.yaml` hacking** for beginners.

> *Passkey support provided by [seb5594](https://github.com/seb5594)*

---

## Why This Integration Exists

Community approaches such as `ha-webauthn-mfa` hook into Home Assistant's Multi-Factor Authentication (`AuthModule`) layer, meaning users **still have to type their username and password first**.

This integration takes a fundamentally different approach:
1. It registers a genuine **`PasskeyAuthProvider`** (`homeassistant.auth.providers.AuthProvider`) dynamically at startup alongside Home Assistant's built-in `homeassistant` (username + password) provider.
2. It injects a lightweight frontend login bridge into Home Assistant's login screen and user profile / setup flow so you can **sign in directly with your YubiKey (USB or NFC) or device Passkey** — while keeping standard username & password login active as a reliable fallback!

---

## Tested & Primary Hardware Targets

- **YubiKey Security Key NFC** (USB-A / USB-C + NFC tap on mobile devices)
- **YubiKey 5 NFC / 5C NFC** (Hardware security key + backup key)
- **Platform Passkeys** (Apple Face ID / Touch ID, Android Passkeys, Windows Hello)

Both **Discoverable Credentials (Resident Keys)** and **Non-Resident FIDO2 Credentials** are supported, ensuring full compatibility even with older security keys that have limited resident-key slots.

---

## Prerequisites

1. **HTTPS / Secure Context (WebAuthn Browser Requirement):**
   Web browsers strictly require a **secure context** (`https://...` or `http://localhost`) for `navigator.credentials.create()` and `navigator.credentials.get()`. Make sure you access Home Assistant over HTTPS (e.g. Nabu Casa, reverse proxy with valid TLS certificate, or local TLS).
2. **Home Assistant 2024.7.0 or newer.**

---

## Installation (HACS)

1. Open **HACS** in Home Assistant → **Integrations** → **⋮ (top right)** → **Custom repositories**.
2. Add `https://github.com/seb5594/hass-passkey-auth-integration` with category **Integration**.
3. Click **Install** on **Passkey / WebAuthn Auth Provider** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration → Passkey / WebAuthn Auth Provider**.
5. Confirm your **Relying Party ID (RP ID)** (must match the domain you use to access Home Assistant, e.g. `ha.example.com`) and **Relying Party Name**.

---

## Registering Your YubiKey / Passkey

1. Log in to Home Assistant with your normal username & password (or open the Passkey Registration Card / Options Flow).
2. Open the **Passkey Management Panel / Modal** (or call service `passkey_auth.open_registration`).
3. Give your key a friendly name (e.g. `"YubiKey Security Key NFC"` or `"YubiKey 5 NFC Backup"`).
4. Tap **Register Passkey / YubiKey**, insert your key or hold it to your phone's NFC antenna, and touch the gold contact!

---

## Signing In Passwordlessly

1. On the Home Assistant login screen, switch the authentication provider dropdown at the bottom from **Home Assistant** to **Passkey / YubiKey (WebAuthn)** (or click the injected **"Sign in with Passkey / YubiKey"** button).
2. Touch your YubiKey via USB or tap it via NFC.
3. You are logged in immediately without typing a password!
4. Need emergency access? Simply switch back to **Home Assistant** on the login screen and sign in with your classic username & password.

---

## Services

| Service | Description |
| :--- | :--- |
| `passkey_auth.list_credentials` | Returns all registered Passkeys / YubiKeys for a Home Assistant user (without sensitive public-key material). |
| `passkey_auth.revoke_credential` | Removes a registered Passkey / YubiKey by `credential_id`. |

---

## Security Architecture

- **True `AuthProvider` Integration:** Validates WebAuthn cryptographic assertions (`authenticatorData`, `clientDataJSON`, `signature`, and `sign_count` rollback protection) server-side using [`py_webauthn`](https://github.com/duo-labs/py_webauthn).
- **Short-Lived Single-Use Challenges:** Cryptographically random 256-bit challenges (`secrets.token_bytes(32)`) stored in memory with a strict 120-second TTL and immediate deletion upon verification.
- **Origin & RP ID Enforcement:** Strictly checks that the assertion origin matches your configured HTTPS Home Assistant URL.
- **Persistent Credential Storage:** Stored safely in Home Assistant's `.storage/passkey_auth.credentials` via `homeassistant.helpers.storage.Store`.

---

## Credits & License

Developed and maintained by **Sebastian Schmidt ([seb5594](https://github.com/seb5594))**.
*Passkey support provided by [seb5594](https://github.com/seb5594).*
Licensed under the **MIT License**.
