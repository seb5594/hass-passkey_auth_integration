<!-- header:begin (generated from project metadata) -->
<h1 align="center">
  <img src="https://raw.githubusercontent.com/seb5594/hass-passkey_fido2_auth_integration/main/custom_components/passkey_fido2_auth/brand/logo.png" alt="Passkey / FIDO2 / WebAuthn Auth Provider" width="324" height="160">
  <br>
  Passkey / FIDO2 / WebAuthn Auth Provider
</h1>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=seb5594&amp;repository=hass-passkey_fido2_auth_integration&amp;category=integration"><img src="https://img.shields.io/static/v1?label=HACS%20%C2%B7%20Marketplace&amp;message=Add%20integration&amp;color=41BDF5&amp;logo=homeassistantcommunitystore&amp;logoColor=white&amp;style=for-the-badge" alt="HACS · Marketplace" height="28"></a>
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration/actions/workflows/compat.yml"><img src="https://img.shields.io/static/v1?label=home%20assistant&amp;message=%E2%89%A5%202021.10.0&amp;color=1877A5&amp;style=for-the-badge" alt="home assistant" height="28"></a><br>
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration/releases"><img src="https://img.shields.io/static/v1?label=integration%20pre-release%20%28dev%20build%2030%29&amp;message=2026.12.06.5&amp;color=E69500&amp;style=for-the-badge" alt="integration pre-release, dev build 30" height="28"></a>
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration/releases"><img src="https://img.shields.io/github/downloads-pre/seb5594/hass-passkey_fido2_auth_integration/2026.12.06.5/total?label=downloads&amp;color=1877A5&amp;style=for-the-badge" alt="pre-release downloads" height="28"></a><br>
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/seb5594/hass-passkey_fido2_auth_integration/ci.yml?branch=main&amp;label=checks&amp;style=flat" alt="checks" height="20"></a>
  <img src="https://img.shields.io/static/v1?label=tests&amp;message=46%20passed&amp;color=2F855A&amp;style=flat" alt="tests" height="20">
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration/issues"><img src="https://img.shields.io/github/issues/seb5594/hass-passkey_fido2_auth_integration?label=issues&amp;style=flat" alt="issues" height="20"></a><br>
  <a href="https://paypal.me/seb5594"><img src="https://img.shields.io/static/v1?label=Support&amp;message=PayPal&amp;color=0070BA&amp;logo=paypal&amp;logoColor=white&amp;style=for-the-badge" alt="PayPal" height="24"></a>
  <a href="https://buymeacoffee.com/seb5594"><img src="https://raw.githubusercontent.com/seb5594/Home-Assistant-Apps/473dc258f963096745aac327df54950eb9b59066/.github/assets/support-beer.svg" alt="Buy me a beer" height="24"></a><br>
  <a href="https://github.com/seb5594/hass-passkey_fido2_auth_integration#license"><img src="https://img.shields.io/github/license/seb5594/hass-passkey_fido2_auth_integration?label=license&amp;style=flat" alt="license" height="20"></a>
</p>
<!-- header:end -->

> **Pre-release · dev build 30: `2026.12.06.5`**

Passwordless Home Assistant sign-in with WebAuthn passkeys and FIDO2 security keys. The integration adds a native Home Assistant authentication provider and keeps the built-in username and password provider available as a fallback.

> Passkey support provided by [seb5594](https://github.com/seb5594).

**Documentation:** [Deutsch](README.de.md) · [English](README.md)

The integration's setup flow, services, passkey management, and passkey sign-in text are translated for all 65 language codes currently listed by Home Assistant Core. Newly added translations are machine-generated and may need native-speaker review.

## Features

- Native Home Assistant `AuthProvider` with a passkey login flow.
- Works with platform passkeys (such as Face ID, Touch ID, Android, and Windows Hello) and security keys that support WebAuthn, including YubiKeys over USB or NFC.
- Works with passkeys saved in Bitwarden. During registration or sign-in, choose Bitwarden in its browser or system passkey prompt; check Bitwarden's excluded-domain settings if it does not offer a credential.
- Offers an admin selector for all discoverable passkeys or external security keys only. User verification is optional by default so touch-only keys can work without a FIDO2 PIN.
- Preserves Home Assistant's normal username and password login.
- Stores registered credentials in Home Assistant's `.storage` directory and supports listing and revoking them through integration services.
- Uses one-time, short-lived challenges and verifies WebAuthn responses on the Home Assistant server.

## Requirements

- Home Assistant **2021.10.0 or newer** (the lowest version that passed the backward compatibility probe).
- Passing S256 PKCE through the dedicated passkey page requires Home Assistant Core **2026.10.0 or newer**. The standard `/auth/authorize` provider selection limitation on Core 2026.12.0 is described below.
- A browser with WebAuthn support.
- A secure browser context: use HTTPS with a trusted certificate. `http://localhost` is allowed for local development by browsers, but plain HTTP on a LAN address is not a secure WebAuthn context.
- The RP ID must be the hostname used to open Home Assistant. Each allowed origin must include its scheme and, when non-default, port; separate multiple origins with commas.

## Install with HACS

1. In Home Assistant, open **HACS → Integrations → ⋮ → Custom repositories**.
2. Add [`seb5594/hass-passkey_fido2_auth_integration`](https://github.com/seb5594/hass-passkey_fido2_auth_integration) and select **Integration**.
3. Install **Passkey / FIDO2 / WebAuthn Auth Provider** and restart Home Assistant.
4. Open **Settings → Devices & services → Add integration** and select **Passkey / WebAuthn Auth Provider**.
5. Set the **Relying Party ID** to the host name (for example `ha.example.com`), the **Allowed origins** to the exact browser origin (for example `https://ha.example.com`), and choose whether a PIN or biometric verification is required.

For a manual install, copy `custom_components/passkey_fido2_auth` into the Home Assistant `custom_components` directory, restart Home Assistant, and add the integration from **Devices & services**.

## Choose supported passkey types

Open the integration's **Options** to choose **All passkeys and security keys** or **External security keys only**. All passkeys is the default. It requires discoverable credentials during registration and uses a discoverable sign-in request so browsers and operating systems can offer Bitwarden and other passkey providers. Register a separate passkey with Bitwarden for this Home Assistant domain; a YubiKey credential cannot be used by Bitwarden unless it was registered there.

The external-key option asks the browser for cross-platform authenticators and rejects responses reported as platform authenticators. Older non-discoverable security keys remain usable in this mode. A phone selected through a QR handoff may also count as cross-platform, and the browser-reported type is not cryptographic hardware attestation. Browser and operating-system settings still control which providers appear in the WebAuthn dialog.

## Register a passkey in the Companion App

Sign in to the Home Assistant Companion App and open **Passkeys** from the sidebar. Give the key a recognizable name and tap **Add a passkey**. When the browser asks where to save it, choose Bitwarden, the device's built-in passkey manager, or a security key. Bitwarden documents its supported platforms and setup in [Autofill Passkeys](https://bitwarden.com/help/storing-passkeys/).

The **Passkeys** panel shows only passkeys for the currently signed-in Home Assistant user. You can remove a key from the same screen. Home Assistant does not provide a public integration API for passkey management inside **Profile → Security**, so passkeys are managed through this panel; the optional MFA method appears separately in the native security settings.

The Passkeys panel and passkey login page include complete messages for all 65 locale codes currently listed by Home Assistant Core. Newly added translations were machine-generated and should be reviewed by native speakers.

The integration serves Digital Asset Links at `/.well-known/assetlinks.json` for the official Android Companion signing certificates. The Companion App must also enable WebAuthn in its embedded WebView; releases that do not support this still need a system browser such as Chrome. WebView passkeys require the RP domain to serve this file directly over HTTPS.

## Sign in with a passkey

Core serves `/auth/authorize` from its own static template and does not load normal integration frontend modules there. The integration adds a small, route-local bridge. When you select Passkey, it starts WebAuthn directly from that click and keeps OAuth and PKCE parameters intact, so the extra login-page click is normally unnecessary. If the browser activation expires, the request fails, or the Core hook is unavailable, the dedicated passkey page below remains the fallback. The hook uses Core's private aiohttp route handler, so a future Core change could disable the automatic start without affecting the direct page.

If the redirect is unavailable, open the dedicated passkey page directly:

`https://<your-home-assistant-host>/auth/passkey_fido2_auth`

Save that URL as a bookmark on each device. The page keeps its explicit **Continue with passkey** button and hands a successful result back to Home Assistant's normal sign-in flow. The Home Assistant password provider remains available at the regular sign-in page.

If an app starts the normal OAuth flow at `/auth/authorize?…`, replace only `/auth/authorize` with `/auth/passkey_fido2_auth` and keep the entire query string. The passkey page preserves `client_id`, `redirect_uri`, `state`, and PKCE parameters, then returns to the original callback after authentication. The Companion App must support WebAuthn in its embedded WebView to show the system passkey prompt there.

WebAuthn requires a secure context. If your browser or the Android Companion App's embedded WebView reports WebAuthn as unavailable, open the same URL in an up-to-date system browser such as Chrome or Safari.

## Use a passkey as a second factor (MFA)

To require a passkey in addition to the password, enable Passkey / WebAuthn as an MFA method for Home Assistant's built-in password provider. The compatibility workflow runs the MFA setup and password-login flow against every available monthly Core release in its rolling five-year matrix. It also checks the integration's `/auth/authorize` bridge against Core's actual route in each target.

1. Sign in with your username and password, then register at least one passkey in the **Passkeys** sidebar panel.
2. Open **Profile → Security → Multi-factor authentication**.
3. Enable **Passkey / WebAuthn**. Home Assistant checks that your account already has a registered passkey.
4. Sign out and sign in again. After the password step, Home Assistant's MFA flow prompts for the passkey. If you enabled multiple MFA methods, choose **Passkey / WebAuthn**.

The passkey prompt starts on Home Assistant's authorization page. Cancelling leaves the same login flow open so you can retry or choose another enabled MFA method. The separate passwordless **Passkey** provider remains available as well.

**Core integration detail:** Core exposes the MFA module protocol throughout the supported five-year window but has no public registration API for custom integrations. This integration registers its MFA module in Core's existing manager and adds the WebAuthn control to `/auth/authorize`. Core's MFA schemas use `voluptuous` in older releases and `probatio` in newer ones; the integration selects the available Core schema implementation. Home Assistant Core validates manifest versions as calendar or semantic versions, so a PEP 440 `.dev` suffix prevents older Core releases from loading the integration. Dev builds therefore keep a numeric manifest version and receive the pre-release marker on GitHub. The registration and authorize-page adapters use private Core internals, so the monthly Core matrix checks that both the native MFA flow and standard login route continue working. See Core's [`mfa_modules`](https://github.com/home-assistant/core/blob/2021.11.5/homeassistant/auth/mfa_modules/__init__.py), [`loader`](https://github.com/home-assistant/core/blob/2021.11.5/homeassistant/loader.py), and [`login_flow`](https://github.com/home-assistant/core/blob/2026.12.0/homeassistant/components/auth/login_flow.py) implementations.

The native MFA selector and setup dialog use Home Assistant Core's `auth` translation namespace. Core currently exposes no public way for custom MFA modules to contribute strings to that namespace, so this Core-owned view is not included in the integration's 65-language catalog.

Disable Passkey MFA for every user in **Profile → Security** before removing the integration or reloading its configuration. While MFA is active, the integration also prevents removal of that user's last registered passkey. Keep another MFA method, such as TOTP, and an active recovery session in case a passkey is lost.

## Services

| Service | Fields | Description |
| --- | --- | --- |
| `passkey_fido2_auth.list_credentials` | Optional `user_id` | Returns public metadata for registered credentials. The response omits stored public-key material. Without a user ID, it lists credentials for all users. |
| `passkey_fido2_auth.revoke_credential` | Required `credential_id` | Deletes the credential with this ID. |

The authenticated HTTP API also provides registration options, registration verification, and the current user's credential list under `/api/passkey_fido2_auth/`. The login options endpoint and dedicated sign-in page are unauthenticated so a browser can start WebAuthn before a Home Assistant session exists. The endpoint returns no options until a passkey is registered.

## Security and operational notes

- Home Assistant verifies the challenge, origin, RP ID, signature, and authenticator response on the server.
- Registration and authentication challenges are random, single-use, and expire after 120 seconds.
- The integration stores the credential ID, COSE public key, sign counter, and device metadata in `.storage/passkey_fido2_auth.credentials`. Back up Home Assistant's `.storage` data as part of your normal backup plan.
- A passkey is bound to its RP ID. Changing the host name or RP ID can make existing credentials unusable; register a replacement before changing your public URL.
- Keep a working Home Assistant password login and at least one alternate authenticator available before removing or replacing a key.
- `require_user_verification` defaults to off for compatibility with touch-only YubiKeys. Turn it on when you want the browser/authenticator to require a PIN or device biometric.

## Development and tests

This repository follows the [`seb5594/hass-workflows`](https://github.com/seb5594/hass-workflows) integration layout:

- `.github/tests/` contains the fast unit and repository-contract suite.
- `.github/ha_tests/` contains tests booted against a real Home Assistant core.
- `.github/tests_support/` contains shared reporting and test helpers for both suites.
- `.github/workflows/compat.yml` tests the latest stable Core release in every available month across a rolling five-year window. On the default branch, it then probes older months one at a time until the first failing release and updates the verified minimum.
- `.github/workflows/ci.yml` delegates linting, HACS checks, packaging, releases, and README badge refresh to the shared workflow engine.

The Compatibility workflow runs both suites for its Home Assistant matrix. A local pytest run requires the development dependencies and the package requirements from `manifest.json`; use the shared engine's compatibility runner to test against a particular Home Assistant release.

## License and credits

MIT licensed. Developed and maintained by [Sebastian Schmidt (@seb5594)](https://github.com/seb5594).

> Passkey support provided by [seb5594](https://github.com/seb5594).

<!-- support:begin (generated, shared text) -->
## Say thanks ☕

I spend a lot of my free time building these projects because I genuinely enjoy turning new Home Assistant ideas into something useful and sharing them with the community. Many of the smart home gadgets I buy end up here sooner or later – preferably local and cloud-free! As much as I enjoy it, there is still a lot of time and work behind each project.

If you like one of my projects or it makes your everyday life a little easier, a GitHub star ⭐, feedback or a hot drink for my next sleepless night would mean a lot to me. Every bit of support keeps me motivated to bring more ideas to life!

[![PayPal](https://img.shields.io/static/v1?label=Support&message=PayPal&color=0070BA&logo=paypal&logoColor=white&style=for-the-badge)](https://paypal.me/seb5594) [![Buy me a beer](https://raw.githubusercontent.com/seb5594/Home-Assistant-Apps/473dc258f963096745aac327df54950eb9b59066/.github/assets/support-beer.svg)](https://buymeacoffee.com/seb5594)
<!-- support:end -->

<!-- license:begin (generated from the license file) -->
## License

[![license](https://img.shields.io/static/v1?label=license&message=MIT&color=5B6770&style=flat)](LICENSE)

Published under the [MIT License](LICENSE).
<!-- license:end -->
