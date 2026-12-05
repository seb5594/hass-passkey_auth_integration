(function () {
  const DOMAIN = "passkey_fido2_auth";
  const STATIC_BASE = `/${DOMAIN}_static`;
  const button = document.getElementById("passkey-login");
  const status = document.getElementById("login-status");
  const error = document.getElementById("login-error");
  let messages = {};

  function localeKey() {
    const raw = String(navigator.language || "en").replace("_", "-");
    const exact = raw.toLowerCase();
    const available = Object.keys(messages);
    const exactLocale = available.find((key) => key.toLowerCase() === exact);
    if (exactLocale) return exactLocale;
    const aliases = { "zh-cn": "zh-Hans", "zh-sg": "zh-Hans", "zh-tw": "zh-Hant", "zh-hk": "zh-Hant", "zh-mo": "zh-Hant" };
    const alias = aliases[exact];
    if (alias && available.includes(alias)) return alias;
    return available.find((key) => key.toLowerCase() === exact.split("-")[0]) || "en";
  }

  function text(key) {
    const selected = messages[localeKey()] || {};
    const english = messages.en || {};
    return selected[key] || english[key] || key;
  }

  async function loadMessages() {
    try {
      const response = await fetch(`${STATIC_BASE}/passkey-panel-translations.json`, {
        credentials: "same-origin",
      });
      if (response.ok) messages = await response.json();
    } catch (_err) {
      // The English text in the HTML remains available offline.
    }
    document.documentElement.lang = localeKey();
    document.querySelectorAll("[data-message]").forEach((element) => {
      element.textContent = text(element.dataset.message);
    });
  }

  function setStatus(message) {
    status.textContent = text(message);
    error.hidden = true;
  }

  function showError(code) {
    const key = {
      no_credentials_registered: "login_no_credentials",
      invalid_auth: "login_invalid",
      login_options_failed: "login_error",
      login_flow_failed: "login_error",
      login_unsupported: "login_unsupported",
    }[code] || "login_error";
    error.textContent = text(key);
    error.hidden = false;
    status.textContent = "";
  }

  async function createHomeAssistantLoginFlow() {
    const clientId = `${window.location.origin}/`;
    const redirectUri = `${window.location.origin}/?auth_callback=1`;
    const response = await fetch("/auth/login_flow", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        client_id: clientId,
        redirect_uri: redirectUri,
        handler: [DOMAIN, null],
        response_type: "code",
      }),
    });
    const flow = await response.json();
    if (!response.ok || !flow.flow_id) {
      throw new Error("login_flow_failed");
    }
    return { clientId, redirectUri, flow };
  }

  async function submitHomeAssistantLoginFlow(clientId, redirectUri, flow, assertion) {
    const response = await fetch(`/auth/login_flow/${encodeURIComponent(flow.flow_id)}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...assertion, client_id: clientId }),
    });
    const result = await response.json();
    if (!response.ok || result.type !== "create_entry" || !result.result) {
      if (flow.flow_id) {
        fetch(`/auth/login_flow/${encodeURIComponent(flow.flow_id)}`, {
          method: "DELETE",
          credentials: "same-origin",
        }).catch(() => {});
      }
      throw new Error(result.errors?.base || "invalid_auth");
    }
    const target = new URL(redirectUri);
    target.searchParams.set("code", result.result);
    target.searchParams.set("storeToken", "true");
    window.location.replace(target);
  }

  async function signIn() {
    error.hidden = true;
    if (
      !window.isSecureContext ||
      typeof window.PublicKeyCredential === "undefined" ||
      typeof navigator.credentials?.get !== "function"
    ) {
      showError("login_unsupported");
      return;
    }

    button.disabled = true;
    let login;
    try {
      login = await createHomeAssistantLoginFlow();
      setStatus("login_starting");
      const assertion = await window.haPasskeyAuth.triggerPasskeyLogin(setStatus);
      setStatus("login_submitting");
      await submitHomeAssistantLoginFlow(
        login.clientId,
        login.redirectUri,
        login.flow,
        assertion,
      );
    } catch (err) {
      if (login?.flow?.flow_id) {
        fetch(`/auth/login_flow/${encodeURIComponent(login.flow.flow_id)}`, {
          method: "DELETE",
          credentials: "same-origin",
        }).catch(() => {});
      }
      showError(err?.message || "login_error");
      button.disabled = false;
    }
  }

  loadMessages();
  button.addEventListener("click", signIn);
})();
