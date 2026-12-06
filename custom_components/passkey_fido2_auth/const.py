"""Constants for the Passkey / WebAuthn Auth Provider integration."""

from __future__ import annotations

DOMAIN = "passkey_fido2_auth"
PROVIDER_TYPE = "passkey_fido2_auth"
PROVIDER_NAME = "Passkey / YubiKey (WebAuthn)"

CONF_RP_ID = "rp_id"
CONF_RP_NAME = "rp_name"
CONF_ALLOWED_ORIGINS = "allowed_origins"
CONF_REQUIRE_USER_VERIFICATION = "require_user_verification"
CONF_AUTHENTICATOR_MODE = "authenticator_mode"

AUTHENTICATOR_MODE_ALL = "all"
AUTHENTICATOR_MODE_EXTERNAL_KEYS = "external_keys"
DEFAULT_AUTHENTICATOR_MODE = AUTHENTICATOR_MODE_ALL

DEFAULT_RP_NAME = "Home Assistant"
CHALLENGE_TTL_SECONDS = 120

STORAGE_KEY = f"{DOMAIN}.credentials"
LEGACY_STORAGE_KEY = "passkey_auth.credentials"
STORAGE_VERSION = 1

STATIC_BASE_URL = f"/{DOMAIN}_static"
API_BASE_PATH = f"/api/{DOMAIN}"
LOGIN_PAGE_PATH = f"/auth/{DOMAIN}"
PANEL_URL_PATH = "passkey-fido2-auth"
PANEL_NAME = "ha-passkey-fido2-auth-panel"

DATA_PROVIDER = "auth_provider"
DATA_MFA_MODULE = "mfa_module"
DATA_REPOSITORY = "credential_repository"
DATA_WEBAUTHN = "webauthn_service"
DATA_STATIC_REGISTERED = "static_registered"
DATA_VIEWS_REGISTERED = "views_registered"

ATTRIBUTION_TEXT = "Passkey support provided by seb5594"
ATTRIBUTION_URL = "https://github.com/seb5594"
