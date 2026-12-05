/* Start WebAuthn from the original Home Assistant provider selection. */
(function () {
  const DOMAIN = "passkey_fido2_auth";
  const STATIC_BASE = `/${DOMAIN}_static`;
  const currentPath = window.location.pathname.replace(/\/+$/, "");
  const loginPath = currentPath.replace(
    /\/auth\/authorize$/,
    `/auth/${DOMAIN}`,
  );
  const auth = window.haPasskeyAuth;

  if (
    loginPath === currentPath ||
    window.__haPasskeyAuthRedirectLoaded ||
    !window.document?.addEventListener ||
    !auth
  ) {
    return;
  }

  window.__haPasskeyAuthRedirectLoaded = true;
  let busy = false;
  let loadingOverlay = null;
  let loadingStyle = null;
  let loadingStatus = null;
  let currentStatusKey = "login_starting";
  let translations = {};
  let translationsPromise = null;

  const FALLBACK_MESSAGES = {
    de: {
      login_starting: "Passkey-Anmeldung wird vorbereitet …",
      login_touch: "Folge der Aufforderung auf deinem Gerät oder Sicherheitsschlüssel.",
      login_submitting: "Dein Passkey wird überprüft …",
    },
    en: {
      login_starting: "Preparing passkey sign-in…",
      login_touch: "Follow the prompt from your device or security key.",
      login_submitting: "Checking your passkey…",
    },
  };

  function localeCandidates() {
    const locales = Array.isArray(navigator.languages) && navigator.languages.length
      ? navigator.languages
      : [navigator.language || "en"];
    const candidates = [];
    const aliases = {
      "zh-cn": "zh-Hans",
      "zh-sg": "zh-Hans",
      "zh-tw": "zh-Hant",
      "zh-hk": "zh-Hant",
      "zh-mo": "zh-Hant",
    };

    for (const rawLocale of locales) {
      const locale = String(rawLocale).replace(/_/g, "-");
      const exact = Object.keys(translations).find(
        (key) => key.toLowerCase() === locale.toLowerCase(),
      );
      if (exact) candidates.push(exact);
      const alias = aliases[locale.toLowerCase()];
      if (alias && translations[alias]) candidates.push(alias);
      const language = locale.split("-")[0].toLowerCase();
      const base = Object.keys(translations).find(
        (key) => key.toLowerCase() === language,
      );
      if (base) candidates.push(base);
    }

    candidates.push("en");
    return [...new Set(candidates)];
  }

  function statusText() {
    for (const locale of localeCandidates()) {
      const translated = translations[locale]?.[currentStatusKey];
      if (translated) return translated;
    }
    const language = String(navigator.language || "en").toLowerCase().split(/[-_]/)[0];
    return FALLBACK_MESSAGES[language]?.[currentStatusKey]
      || FALLBACK_MESSAGES.en[currentStatusKey];
  }

  function updateLoadingStatus() {
    if (loadingStatus) loadingStatus.textContent = statusText();
  }

  function loadTranslations() {
    if (!translationsPromise) {
      translationsPromise = (async () => {
        try {
          const response = await fetch(`${STATIC_BASE}/passkey-panel-translations.json`, {
            credentials: "same-origin",
          });
          if (response.ok) translations = await response.json();
        } catch (_error) {
          // Short English and German defaults keep the overlay available offline.
        }
        updateLoadingStatus();
      })();
    }
    return translationsPromise;
  }

  function createLoadingOverlay() {
    if (loadingOverlay) return;

    loadingStyle = document.createElement("style");
    loadingStyle.id = "ha-passkey-auth-loading-style";
    loadingStyle.textContent = `
      @keyframes ha-passkey-auth-spin { to { transform: rotate(360deg); } }
      #ha-passkey-auth-overlay {
        position: fixed;
        inset: 0;
        z-index: 2147483647;
        display: grid;
        place-items: center;
        box-sizing: border-box;
        padding: 24px;
        background: rgba(8, 10, 14, .48);
        -webkit-backdrop-filter: blur(9px);
        backdrop-filter: blur(9px);
      }
      #ha-passkey-auth-card {
        display: flex;
        width: min(100%, 360px);
        box-sizing: border-box;
        flex-direction: column;
        align-items: center;
        gap: 22px;
        padding: 32px 28px;
        border: 1px solid var(--divider-color, rgba(255,255,255,.14));
        border-radius: 28px;
        background: var(--card-background-color, rgba(28,30,34,.97));
        color: var(--primary-text-color, #fff);
        box-shadow: 0 16px 56px rgba(0,0,0,.35);
        text-align: center;
      }
      #ha-passkey-auth-spinner {
        display: grid;
        width: 104px;
        height: 104px;
        box-sizing: border-box;
        place-items: center;
        border: 3px solid rgba(3,169,244,.18);
        border-top-color: var(--primary-color, #03a9f4);
        border-right-color: var(--primary-color, #03a9f4);
        border-radius: 50%;
        animation: ha-passkey-auth-spin .9s linear infinite;
      }
      #ha-passkey-auth-logo {
        width: 64px;
        height: 64px;
        object-fit: contain;
      }
      #ha-passkey-auth-status {
        margin: 0;
        font: 500 1rem/1.5 Roboto, "Noto Sans", Arial, sans-serif;
      }
      @media (prefers-reduced-motion: reduce) {
        #ha-passkey-auth-spinner { animation: none; }
      }
    `;
    document.head.append(loadingStyle);

    const overlay = document.createElement("div");
    overlay.id = "ha-passkey-auth-overlay";
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-live", "polite");
    overlay.setAttribute("aria-atomic", "true");
    overlay.setAttribute("aria-busy", "true");

    const card = document.createElement("div");
    card.id = "ha-passkey-auth-card";

    const spinner = document.createElement("div");
    spinner.id = "ha-passkey-auth-spinner";
    spinner.setAttribute("aria-hidden", "true");

    const logo = document.createElement("img");
    logo.id = "ha-passkey-auth-logo";
    logo.src = `${STATIC_BASE}/passkey-login-logo.png`;
    logo.alt = "";
    spinner.append(logo);

    const status = document.createElement("p");
    status.id = "ha-passkey-auth-status";
    card.append(spinner, status);
    overlay.append(card);
    document.body.append(overlay);

    loadingOverlay = overlay;
    loadingStatus = status;
    updateLoadingStatus();
  }

  function setStatus(step) {
    currentStatusKey = step;
    createLoadingOverlay();
    updateLoadingStatus();
  }

  function clearLoadingOverlay() {
    loadingOverlay?.remove();
    loadingStyle?.remove();
    loadingOverlay = null;
    loadingStyle = null;
    loadingStatus = null;
  }

  async function ensureCorePkceSupport(context) {
    if (!context.codeChallenge && !context.codeChallengeMethod) return;

    const response = await fetch("/.well-known/oauth-authorization-server", {
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error("oauth_pkce_metadata_unavailable");

    const metadata = await response.json();
    if (
      !Array.isArray(metadata.code_challenge_methods_supported) ||
      !metadata.code_challenge_methods_supported.includes("S256")
    ) {
      throw new Error("oauth_pkce_unsupported");
    }
  }

  async function createLoginFlow(context) {
    const response = await fetch("/auth/login_flow", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(auth.buildLoginFlowRequest(context, DOMAIN)),
    });
    const flow = await response.json();
    if (!response.ok || !flow.flow_id) throw new Error("login_flow_failed");
    return { ...context, flow };
  }

  async function deleteLoginFlow(login) {
    const flowId = login?.flow?.flow_id;
    if (!flowId) return;
    try {
      await fetch(`/auth/login_flow/${encodeURIComponent(flowId)}`, {
        method: "DELETE",
        credentials: "same-origin",
      });
    } catch (_err) {
      // The short-lived Core flow will expire if it cannot be deleted.
    }
  }

  async function completeLogin(login, assertion) {
    const flowId = encodeURIComponent(login.flow.flow_id);
    const response = await fetch(`/auth/login_flow/${flowId}`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...assertion, client_id: login.clientId }),
    });
    const result = await response.json();
    if (!response.ok || result.type !== "create_entry" || !result.result) {
      throw new Error(result.errors?.base || "invalid_auth");
    }

    return auth.buildCallbackUrl(
      login.redirectUri,
      result.result,
      login.state,
      login.storeToken,
    );
  }

  async function signInFromProviderSelection() {
    if (busy) return;
    busy = true;
    let login;
    setStatus("login_starting");
    void loadTranslations();

    try {
      if (
        !window.isSecureContext ||
        typeof window.PublicKeyCredential === "undefined" ||
        typeof navigator.credentials?.get !== "function"
      ) {
        throw new Error("login_unsupported");
      }

      const context = auth.getAuthorizationContext(
        window.location.search,
        window.location.origin,
      );
      await ensureCorePkceSupport(context);

      // Start both requests only after the user chose Passkey. This avoids
      // loading the credential store on ordinary password-based page visits.
      const [flowResult, optionsResult] = await Promise.allSettled([
        createLoginFlow(context),
        auth.loadPasskeyLoginOptions(),
      ]);
      if (flowResult.status === "fulfilled") login = flowResult.value;
      if (flowResult.status === "rejected") throw flowResult.reason;
      if (optionsResult.status === "rejected") throw optionsResult.reason;

      // Keep the WebAuthn request in the original provider-selection gesture.
      // If activation expires, clean up and leave Core's login page untouched.
      if (navigator.userActivation?.isActive === false) {
        throw new Error("user_activation_required");
      }

      setStatus("login_touch");
      const assertion = await auth.completePasskeyLogin(optionsResult.value);
      setStatus("login_submitting");
      const callbackUrl = await completeLogin(login, assertion);
      clearLoadingOverlay();
      window.location.replace(callbackUrl);
    } catch {
      // Cancellation (NotAllowedError/AbortError) and setup failures both
      // return to the untouched Home Assistant authorization form.
      clearLoadingOverlay();
      await deleteLoginFlow(login);
    } finally {
      busy = false;
    }
  }

  document.addEventListener(
    "pick-auth-provider",
    (event) => {
      if (event.detail?.type !== DOMAIN) return;

      // This event bubbles from HA's provider button during its click handler.
      // Stop Core from opening its generic text form and use that same gesture
      // to start WebAuthn while preserving the original OAuth/PKCE URL.
      event.preventDefault();
      event.stopImmediatePropagation();
      return signInFromProviderSelection();
    },
    true,
  );
})();
