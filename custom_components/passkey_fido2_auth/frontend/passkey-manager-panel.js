/* Home Assistant passkey manager panel. */
const API_BASE = "/api/passkey_fido2_auth";
const STATIC_BASE = "/passkey_fido2_auth_static";

const ENGLISH = {
  title: "Passkeys",
  intro: "Choose Bitwarden, your device's passkey manager, or a security key when the browser asks where to save your passkey.",
  device_label: "Name this passkey",
  device_placeholder: "For example: phone, Bitwarden, or YubiKey",
  this_device: "This device",
  add_passkey: "Add a passkey",
  registered_title: "Your passkeys",
  empty_title: "No passkeys registered",
  empty_text: "Add a passkey here. You can still sign in with your Home Assistant password.",
  loading: "Loading your passkeys…",
  refresh: "Refresh list",
  starting: "Preparing secure registration…",
  removing: "Removing passkey…",
  waiting: "Follow the prompt from your device or security key.",
  success: "Passkey added.",
  load_error: "Could not load your passkeys. Check your connection and try again.",
  register_error: "Could not add this passkey. Please try again.",
  cancelled: "Registration was cancelled or timed out. Start again when you are ready.",
  already_registered: "This passkey is already registered to this account.",
  rp_mismatch: "Check the integration’s domain and origin settings.",
  secure_context: "Passkey registration requires a secure HTTPS connection.",
  unsupported: "This app or browser does not provide WebAuthn passkeys here. Open Home Assistant in an up-to-date system browser such as Chrome or Safari, then return to this page.",
  webview_note: "Passkey support inside an embedded app window depends on the Companion App and device operating system.",
  created: "Added",
  last_used: "Last used",
  remove: "Remove",
  confirm_remove: "Remove this passkey? It will no longer work for this account.",
  confirm: "Remove passkey",
  cancel: "Keep it",
  delete_success: "Passkey removed.",
  delete_error: "Could not remove this passkey. Refresh the list and try again.",
  session_error: "Your Home Assistant session is not ready. Sign in again and reopen this page.",
  support: "Passkey support provided by seb5594",
  login_intro: "Use a passkey from Bitwarden, this device, or your registered security key. Choose Bitwarden in the browser or system prompt.",
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

function decodeBase64Url(value) {
  const padded = value + "=".repeat((4 - (value.length % 4)) % 4);
  const binary = atob(padded.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(binary, (char) => char.charCodeAt(0)).buffer;
}

function encodeBase64Url(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function prepareCreateOptions(options) {
  return {
    ...options,
    challenge: decodeBase64Url(options.challenge),
    user: { ...options.user, id: decodeBase64Url(options.user.id) },
    excludeCredentials: (options.excludeCredentials || []).map((credential) => ({
      ...credential,
      id: decodeBase64Url(credential.id),
    })),
  };
}

function serializeAttestation(credential) {
  const response = credential.response;
  return {
    id: credential.id,
    rawId: encodeBase64Url(credential.rawId),
    type: credential.type,
    authenticatorAttachment: credential.authenticatorAttachment || null,
    response: {
      clientDataJSON: encodeBase64Url(response.clientDataJSON),
      attestationObject: encodeBase64Url(response.attestationObject),
      transports:
        typeof response.getTransports === "function" ? response.getTransports() : [],
    },
  };
}

class PasskeyManagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._credentials = [];
    this._messages = { en: ENGLISH };
    this._locale = "en";
    this._status = null;
    this._label = "";
    this._loading = true;
    this._busy = false;
    this._pendingDeleteId = null;
    this._loadedUserId = null;
    this._stringsReady = false;
    this._listenersReady = false;
  }

  set hass(value) {
    const previousLocale = this._locale;
    this._hass = value;
    this._locale = this._resolveLocale(value?.language || navigator.language);
    if (this.isConnected && this._stringsReady && previousLocale !== this._locale) {
      this._render();
    }
    this._loadForCurrentUser();
  }

  connectedCallback() {
    if (!this._listenersReady) {
      this.shadowRoot.addEventListener("submit", (event) => {
        if (event.target.id === "register-form") {
          event.preventDefault();
          this._registerPasskey();
        }
      });
      this.shadowRoot.addEventListener("input", (event) => {
        if (event.target.id === "passkey-label") this._label = event.target.value;
      });
      this.shadowRoot.addEventListener("click", (event) => {
        const button = event.target.closest("[data-action]");
        if (!button) return;
        const { action, credentialId } = button.dataset;
        if (action === "refresh") this._loadCredentials(true);
        if (action === "remove") {
          this._pendingDeleteId = credentialId;
          this._render();
        }
        if (action === "cancel-remove") {
          this._pendingDeleteId = null;
          this._render();
        }
        if (action === "confirm-remove") this._removePasskey(credentialId);
      });
      this._listenersReady = true;
    }

    this._render();
    this._loadMessages();
    this._loadForCurrentUser();
  }

  _resolveLocale(language) {
    const value = String(language || "en").replace("_", "-");
    const available = Object.keys(this._messages);
    const exact = available.find((locale) => locale.toLowerCase() === value.toLowerCase());
    if (exact) return exact;
    const languageCode = value.split("-")[0].toLowerCase();
    const languageMatch = available.find((locale) => locale.toLowerCase() === languageCode);
    if (languageMatch) return languageMatch;
    if (languageCode === "pt" && available.includes("pt-BR")) return "pt-BR";
    if (languageCode === "zh" && /^(zh-Hant|zh-TW|zh-HK|zh-MO)/i.test(value) && available.includes("zh-Hant")) {
      return "zh-Hant";
    }
    if (languageCode === "zh" && available.includes("zh-Hans")) return "zh-Hans";
    return "en";
  }

  _t(key) {
    return this._messages[this._locale]?.[key] || ENGLISH[key] || key;
  }

  async _loadMessages() {
    try {
      const response = await fetch(`${STATIC_BASE}/passkey-panel-translations.json`, {
        credentials: "same-origin",
      });
      if (response.ok) this._messages = await response.json();
    } catch (_error) {
      // English strings bundled above keep the panel usable if translations fail.
    }
    this._locale = this._resolveLocale(this._hass?.language || navigator.language);
    this._stringsReady = true;
    this._render();
  }

  _loadForCurrentUser() {
    const userId = this._hass?.user?.id;
    if (userId && userId !== this._loadedUserId && !this._busy) {
      this._credentials = [];
      this._loading = true;
      this._loadedUserId = userId;
      this._loadCredentials();
    }
  }

  _webAuthnSupport() {
    if (!window.isSecureContext) return "insecure";
    if (
      typeof window.PublicKeyCredential === "undefined" ||
      typeof navigator.credentials?.create !== "function"
    ) {
      return "unsupported";
    }
    return "available";
  }

  async _request(path, options = {}) {
    const token = this._hass?.auth?.data?.access_token;
    if (!token) throw new Error("session_error");
    const response = await fetch(`${API_BASE}${path}`, {
      credentials: "same-origin",
      ...options,
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        ...(options.headers || {}),
      },
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.message || data.error || "request_failed");
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async _loadCredentials(showStatus = false) {
    if (!this._hass?.user?.id || this._loading && this._loadedUserId === null) return;
    this._loading = true;
    if (showStatus) this._status = { kind: "info", text: this._t("loading") };
    this._render();
    try {
      const result = await this._request("/credentials");
      this._credentials = result.credentials || [];
      this._status = showStatus ? null : this._status;
    } catch (_error) {
      this._status = { kind: "error", text: this._t("load_error") };
    } finally {
      this._loading = false;
      this._render();
    }
  }

  async _registerPasskey() {
    if (this._busy) return;
    const support = this._webAuthnSupport();
    if (support !== "available") {
      this._status = {
        kind: "error",
        text: this._t(support === "insecure" ? "secure_context" : "unsupported"),
      };
      this._render();
      return;
    }

    const input = this.shadowRoot.querySelector("#passkey-label");
    this._label = input?.value?.trim() || this._t("this_device");
    this._busy = true;
    this._status = { kind: "info", text: this._t("starting") };
    this._render();

    try {
      const options = await this._request("/register/options", { method: "POST" });
      this._status = { kind: "info", text: this._t("waiting") };
      this._render();
      const credential = await navigator.credentials.create({
        publicKey: prepareCreateOptions(options.publicKey),
      });
      if (!credential) throw new DOMException("No credential returned", "NotAllowedError");

      await this._request("/register/verify", {
        method: "POST",
        body: JSON.stringify({
          challenge_id: options.challenge_id,
          label: this._label,
          credential: serializeAttestation(credential),
        }),
      });
      this._label = "";
      this._pendingDeleteId = null;
      this._status = { kind: "success", text: this._t("success") };
      await this._loadCredentials();
    } catch (error) {
      let message = this._t("register_error");
      if (error?.name === "NotAllowedError" || error?.name === "AbortError") {
        message = this._t("cancelled");
      } else if (error?.name === "InvalidStateError") {
        message = this._t("already_registered");
      } else if (error?.name === "SecurityError") {
        message = this._t("rp_mismatch");
      } else if (error?.message === "session_error") {
        message = this._t("session_error");
      }
      this._status = { kind: "error", text: message };
    } finally {
      this._busy = false;
      this._render();
    }
  }

  async _removePasskey(credentialId) {
    if (this._busy) return;
    this._busy = true;
    this._status = { kind: "info", text: this._t("removing") };
    this._render();
    try {
      await this._request("/credentials", {
        method: "DELETE",
        body: JSON.stringify({ credential_id: credentialId }),
      });
      this._credentials = this._credentials.filter(
        (credential) => credential.credential_id !== credentialId
      );
      this._pendingDeleteId = null;
      this._status = { kind: "success", text: this._t("delete_success") };
    } catch (_error) {
      this._status = { kind: "error", text: this._t("delete_error") };
    } finally {
      this._busy = false;
      this._render();
    }
  }

  _formatDate(value) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString(this._locale);
  }

  _renderCredential(credential) {
    const credentialId = escapeHtml(credential.credential_id);
    const label = escapeHtml(credential.label || this._t("title"));
    const created = escapeHtml(this._formatDate(credential.created_at));
    const lastUsed = credential.last_used_at
      ? `<div class="meta"><span>${escapeHtml(this._t("last_used"))}</span><span>${escapeHtml(this._formatDate(credential.last_used_at))}</span></div>`
      : "";
    const confirmation = this._pendingDeleteId === credential.credential_id
      ? `<div class="confirmation"><span>${escapeHtml(this._t("confirm_remove"))}</span><div class="actions"><button class="secondary" type="button" data-action="cancel-remove">${escapeHtml(this._t("cancel"))}</button><button class="danger" type="button" data-action="confirm-remove" data-credential-id="${credentialId}" ${this._busy ? "disabled" : ""}>${escapeHtml(this._t("confirm"))}</button></div></div>`
      : `<button class="secondary remove" type="button" data-action="remove" data-credential-id="${credentialId}" ${this._busy ? "disabled" : ""}>${escapeHtml(this._t("remove"))}</button>`;
    return `<li class="credential"><div class="credential-info"><strong>${label}</strong><div class="meta"><span>${escapeHtml(this._t("created"))}</span><span>${created}</span></div>${lastUsed}</div>${confirmation}</li>`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const support = this._webAuthnSupport();
    const status = this._status
      ? `<div class="status ${escapeHtml(this._status.kind)}" role="${this._status.kind === "error" ? "alert" : "status"}" aria-live="polite">${escapeHtml(this._status.text)}</div>`
      : "";
    const credentialContent = this._loading
      ? `<p class="muted">${escapeHtml(this._t("loading"))}</p>`
      : this._credentials.length
        ? `<ul>${this._credentials.map((credential) => this._renderCredential(credential)).join("")}</ul>`
        : `<div class="empty"><h3>${escapeHtml(this._t("empty_title"))}</h3><p>${escapeHtml(this._t("empty_text"))}</p></div>`;
    const capabilityNote = support === "available"
      ? `<p class="hint">${escapeHtml(this._t("webview_note"))}</p>`
      : `<div class="status error" role="alert">${escapeHtml(this._t(support === "insecure" ? "secure_context" : "unsupported"))}</div>`;

    this.shadowRoot.innerHTML = `
      <style>
        :host { display:block; color:var(--primary-text-color); }
        * { box-sizing:border-box; }
        main { max-width:760px; margin:0 auto; padding:24px 16px 40px; }
        h1 { margin:0 0 8px; font-size:var(--ha-font-size-3xl, 2rem); font-weight:400; }
        h2 { margin:0; font-size:1.2rem; font-weight:500; }
        h3 { margin:0 0 8px; font-size:1rem; }
        p { line-height:1.5; }
        .intro { margin:0 0 24px; color:var(--secondary-text-color); }
        .login-link { display:inline-flex; align-items:center; min-height:44px; margin-top:10px; padding:9px 16px; border-radius:8px; background:var(--secondary-background-color,var(--card-background-color,#333)); color:var(--primary-text-color); font-weight:600; text-decoration:none; }
        .login-link:focus-visible { outline:2px solid var(--primary-color,#03a9f4); outline-offset:2px; }
        .card { margin:0 0 20px; padding:20px; border:1px solid var(--divider-color,#444); border-radius:var(--ha-card-border-radius,12px); background:var(--ha-card-background,var(--card-background-color,#1c1c1c)); box-shadow:var(--ha-card-box-shadow,none); }
        .form-row { display:flex; gap:12px; align-items:end; margin-top:18px; }
        label { display:block; flex:1; font-size:.9rem; font-weight:500; }
        input { display:block; width:100%; min-height:46px; margin-top:7px; padding:10px 12px; border:1px solid var(--input-idle-line-color,var(--divider-color,#777)); border-radius:8px; background:var(--input-fill-color,transparent); color:var(--primary-text-color); font:inherit; }
        input:focus { outline:2px solid var(--primary-color,#03a9f4); outline-offset:1px; }
        button { min-height:44px; padding:9px 16px; border:0; border-radius:8px; font:inherit; font-weight:600; cursor:pointer; }
        button:focus-visible { outline:2px solid var(--primary-color,#03a9f4); outline-offset:2px; }
        button:disabled { opacity:.55; cursor:wait; }
        .primary { background:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff); }
        .secondary { color:var(--primary-text-color); background:var(--secondary-background-color,var(--card-background-color,#333)); }
        .danger { color:var(--text-primary-color,#fff); background:var(--error-color,#db4437); }
        .status { margin-top:16px; padding:12px 14px; border-radius:8px; line-height:1.45; }
        .status.info { background:var(--secondary-background-color,#333); }
        .status.success { background:color-mix(in srgb,var(--success-color,#43a047) 18%,transparent); }
        .status.error { background:color-mix(in srgb,var(--error-color,#db4437) 18%,transparent); }
        .hint,.muted { color:var(--secondary-text-color); font-size:.9rem; }
        .hint { margin:14px 0 0; }
        .empty { margin-top:18px; padding:16px; border-radius:8px; background:var(--secondary-background-color,rgba(127,127,127,.12)); }
        .empty p { margin:0; color:var(--secondary-text-color); }
        ul { list-style:none; padding:0; margin:14px 0 0; }
        .credential { display:flex; align-items:flex-start; justify-content:space-between; gap:16px; padding:16px 0; border-top:1px solid var(--divider-color,#444); }
        .credential-info { min-width:0; flex:1; overflow-wrap:anywhere; }
        .meta { display:flex; flex-wrap:wrap; gap:6px; margin-top:5px; color:var(--secondary-text-color); font-size:.82rem; }
        .meta span:first-child::after { content:":"; }
        .remove { flex:0 0 auto; }
        .confirmation { max-width:340px; padding:12px; border-radius:8px; background:var(--secondary-background-color,#333); font-size:.9rem; }
        .actions { display:flex; justify-content:flex-end; flex-wrap:wrap; gap:8px; margin-top:10px; }
        .footer { margin-top:20px; text-align:center; font-size:.8rem; color:var(--secondary-text-color); }
        .footer a { color:var(--primary-color); text-decoration:none; }
        @media(max-width:560px) { main { padding:16px 12px 28px; } .card { padding:16px; } .form-row { flex-direction:column; align-items:stretch; } .form-row button { width:100%; } .credential { flex-direction:column; } .remove,.confirmation { width:100%; max-width:none; } }
      </style>
      <main>
        <h1>${escapeHtml(this._t("title"))}</h1>
        <p class="intro">${escapeHtml(this._t("intro"))}</p>
        <section class="card" aria-labelledby="login-heading">
          <h2 id="login-heading">${escapeHtml(this._t("login_title"))}</h2>
          <p>${escapeHtml(this._t("login_intro"))}</p>
          <a class="login-link" href="/auth/passkey_fido2_auth">${escapeHtml(this._t("login_action"))}</a>
        </section>
        <section class="card" aria-labelledby="register-heading">
          <h2 id="register-heading">${escapeHtml(this._t("add_passkey"))}</h2>
          <form id="register-form">
            <div class="form-row">
              <label for="passkey-label">${escapeHtml(this._t("device_label"))}
                <input id="passkey-label" name="label" maxlength="80" autocomplete="off" placeholder="${escapeHtml(this._t("device_placeholder"))}" value="${escapeHtml(this._label)}" ${this._busy ? "disabled" : ""}>
              </label>
              <button class="primary" type="submit" ${this._busy || this._loading || support !== "available" ? "disabled" : ""}>${escapeHtml(this._busy ? this._t("starting") : this._t("add_passkey"))}</button>
            </div>
          </form>
          ${status}
          ${capabilityNote}
        </section>
        <section class="card" aria-labelledby="registered-heading">
          <div class="section-heading"><h2 id="registered-heading">${escapeHtml(this._t("registered_title"))}</h2><button class="secondary" type="button" data-action="refresh" ${this._loading || this._busy ? "disabled" : ""}>${escapeHtml(this._t("refresh"))}</button></div>
          ${credentialContent}
        </section>
        <div class="footer"><a href="https://github.com/seb5594" target="_blank" rel="noopener noreferrer">${escapeHtml(this._t("support"))}</a></div>
      </main>
      <style>.section-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}</style>
    `;
  }
}

if (!customElements.get("ha-passkey-fido2-auth-panel")) {
  customElements.define("ha-passkey-fido2-auth-panel", PasskeyManagerPanel);
}
