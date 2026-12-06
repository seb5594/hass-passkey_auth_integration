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
      oauth_pkce_unsupported: "login_pkce_required",
    }[code] || "login_error";
    error.textContent = text(key);
    error.hidden = false;
    status.textContent = "";
  }

  const initialError = new URLSearchParams(window.location.search).get(
    "passkey_error",
  );

  const authorizationContext = window.haPasskeyAuth.getAuthorizationContext(
    window.location.search,
    window.location.origin,
  );
  let corePkceSupported = null;
  let corePkceCheckPromise = null;

  function ensureCorePkceSupport() {
    if (!authorizationContext.codeChallenge && !authorizationContext.codeChallengeMethod) {
      return Promise.resolve();
    }
    if (corePkceSupported === true) return Promise.resolve();
    if (corePkceSupported === false) {
      return Promise.reject(new Error("oauth_pkce_unsupported"));
    }
    if (!corePkceCheckPromise) {
      corePkceCheckPromise = fetch("/.well-known/oauth-authorization-server", {
        credentials: "same-origin",
      })
        .then(async (response) => {
          if (!response.ok) throw new Error("oauth_metadata_unavailable");
          const metadata = await response.json();
          corePkceSupported = Array.isArray(metadata.code_challenge_methods_supported)
            && metadata.code_challenge_methods_supported.includes("S256");
          if (!corePkceSupported) throw new Error("oauth_pkce_unsupported");
        })
        .catch((err) => {
          corePkceCheckPromise = null;
          throw err;
        });
    }
    return corePkceCheckPromise;
  }

  async function createHomeAssistantLoginFlow() {
    const authContext = window.haPasskeyAuth.getAuthorizationContext(
      window.location.search,
      window.location.origin,
    );
    const response = await fetch("/auth/login_flow", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        window.haPasskeyAuth.buildLoginFlowRequest(authContext, DOMAIN),
      ),
    });
    const flow = await response.json();
    if (!response.ok || !flow.flow_id) {
      throw new Error("login_flow_failed");
    }
    return { ...authContext, flow };
  }

  async function submitHomeAssistantLoginFlow(login, assertion) {
    const { flow } = login;
    const response = await fetch(`/auth/login_flow/${encodeURIComponent(flow.flow_id)}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...assertion, client_id: login.clientId }),
    });
    const result = await response.json();
    if (!response.ok || result.type !== "create_entry" || !result.result) {
      throw new Error(result.errors?.base || "invalid_auth");
    }
    const target = window.haPasskeyAuth.buildCallbackUrl(
      login.redirectUri,
      result.result,
      login.state,
      login.storeToken,
    );
    window.location.replace(target);
  }

  function deleteHomeAssistantLoginFlow(login) {
    const flowId = login?.flow?.flow_id;
    if (!flowId) return;
    fetch(`/auth/login_flow/${encodeURIComponent(flowId)}`, {
      method: "DELETE",
      credentials: "same-origin",
    }).catch(() => {});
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
    let loginAttemptFailed = false;
    let credentialController;
    try {
      setStatus("login_starting");
      const preloadedOptions = window.haPasskeyAuth.takePreloadedPasskeyLoginOptions();
      if (preloadedOptions) {
        credentialController = typeof AbortController === "function"
          ? new AbortController()
          : null;
      }
      const loginFlow = ensureCorePkceSupport()
        .then(createHomeAssistantLoginFlow)
        .then((createdLogin) => {
        login = createdLogin;
        if (loginAttemptFailed) deleteHomeAssistantLoginFlow(login);
        return createdLogin;
      });
      let assertion;
      if (preloadedOptions) {
        const assertionPromise = window.haPasskeyAuth.completePasskeyLogin(
          preloadedOptions,
          setStatus,
          credentialController?.signal,
        );
        loginFlow.catch(() => credentialController?.abort());
        const [loginResult, assertionResult] = await Promise.allSettled([
          loginFlow,
          assertionPromise,
        ]);
        if (loginResult.status === "rejected") throw loginResult.reason;
        if (assertionResult.status === "rejected") throw assertionResult.reason;
        login = loginResult.value;
        assertion = assertionResult.value;
      } else {
        const [createdLogin, loginOptions] = await Promise.all([
          loginFlow,
          window.haPasskeyAuth.loadPasskeyLoginOptions(setStatus),
        ]);
        login = createdLogin;
        assertion = await window.haPasskeyAuth.completePasskeyLogin(
          loginOptions,
          setStatus,
        );
      }
      setStatus("login_submitting");
      await submitHomeAssistantLoginFlow(login, assertion);
    } catch (err) {
      loginAttemptFailed = true;
      credentialController?.abort();
      deleteHomeAssistantLoginFlow(login);
      showError(err?.message || "login_error");
      button.disabled = false;
    }
  }

  if (typeof window.haPasskeyAuth.preloadPasskeyLoginOptions === "function") {
    void window.haPasskeyAuth.preloadPasskeyLoginOptions().catch(() => {});
  }
  ensureCorePkceSupport().catch((err) => {
    if (err?.message === "oauth_pkce_unsupported") {
      showError(err.message);
      button.disabled = true;
    }
  });
  loadMessages().then(() => {
    if (initialError) showError(initialError);
  });
  button.addEventListener("click", signIn);
})();
