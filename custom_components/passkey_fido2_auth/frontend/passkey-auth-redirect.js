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
  let corePkceCheckPromise = null;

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
        width: min(100%, 520px);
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
        display: block;
        width: min(100%, 440px);
        height: auto;
        max-height: min(38vh, 220px);
        object-fit: contain;
        animation: none;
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
    logo.src = `${STATIC_BASE}/logo.png`;
    logo.alt = "";

    const status = document.createElement("p");
    status.id = "ha-passkey-auth-status";
    card.append(spinner, logo, status);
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
    if (corePkceCheckPromise) return corePkceCheckPromise;

    corePkceCheckPromise = (async () => {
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
    })().catch((error) => {
      corePkceCheckPromise = null;
      throw error;
    });
    return corePkceCheckPromise;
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
    let loginAttemptFailed = false;
    let credentialController;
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
      const preloadedOptions = auth.takePreloadedPasskeyLoginOptions();
      if (preloadedOptions) {
        credentialController = typeof AbortController === "function"
          ? new AbortController()
          : null;
      }
      const flowPromise = ensureCorePkceSupport(context)
        .then(() => createLoginFlow(context))
        .then((createdLogin) => {
          login = createdLogin;
          if (loginAttemptFailed) void deleteLoginFlow(login);
          return createdLogin;
        });

      let assertion;
      if (preloadedOptions) {
        // Start WebAuthn in the provider click's gesture. The HA flow and PKCE
        // metadata can finish while the native authenticator chooser is open.
        const assertionPromise = auth.completePasskeyLogin(
          preloadedOptions,
          setStatus,
          credentialController?.signal,
        );
        flowPromise.catch(() => credentialController?.abort());
        const [flowResult, assertionResult] = await Promise.allSettled([
          flowPromise,
          assertionPromise,
        ]);
        if (flowResult.status === "rejected") throw flowResult.reason;
        if (assertionResult.status === "rejected") throw assertionResult.reason;
        login = flowResult.value;
        assertion = assertionResult.value;
      } else {
        const [flowResult, optionsResult] = await Promise.allSettled([
          flowPromise,
          auth.loadPasskeyLoginOptions(),
        ]);
        if (flowResult.status === "rejected") throw flowResult.reason;
        if (optionsResult.status === "rejected") throw optionsResult.reason;
        login = flowResult.value;
        assertion = await auth.completePasskeyLogin(optionsResult.value, setStatus);
      }
      setStatus("login_submitting");
      const callbackUrl = await completeLogin(login, assertion);
      clearLoadingOverlay();
      window.location.replace(callbackUrl);
    } catch {
      // Cancellation (NotAllowedError/AbortError) and setup failures both
      // return to the untouched Home Assistant authorization form.
      loginAttemptFailed = true;
      credentialController?.abort();
      clearLoadingOverlay();
      await deleteLoginFlow(login);
    } finally {
      busy = false;
    }
  }

  function isPasskeyMfaStep(flow) {
    const step = flow?.step;
    return (
      step?.type === "form" &&
      step.step_id === "mfa" &&
      step.description_placeholders?.mfa_module_id === DOMAIN
    );
  }

  function mfaButtonLabel() {
    for (const locale of localeCandidates()) {
      const label = translations[locale]?.mfa_action
        || translations[locale]?.login_action;
      if (label) return label;
    }
    return String(navigator.language || "en").toLowerCase().startsWith("de")
      ? "Mit Passkey bestätigen"
      : "Verify with a passkey";
  }

  function mfaErrorText() {
    for (const locale of localeCandidates()) {
      const message = translations[locale]?.mfa_error
        || translations[locale]?.login_invalid;
      if (message) return message;
    }
    return String(navigator.language || "en").toLowerCase().startsWith("de")
      ? "Der Passkey wurde nicht bestätigt. Versuche es erneut oder nutze eine andere MFA-Methode."
      : "The passkey was not accepted. Try again or use another MFA method.";
  }

  async function submitPasskeyMfa(flow, button, feedback) {
    if (busy) return;
    busy = true;
    button.disabled = true;
    feedback.textContent = "";
    void loadTranslations();

    try {
      if (
        !window.isSecureContext ||
        typeof window.PublicKeyCredential === "undefined" ||
        typeof navigator.credentials?.get !== "function"
      ) {
        throw new Error("login_unsupported");
      }

      const step = flow.step;
      if (!isPasskeyMfaStep(flow) || !step.flow_id) {
        throw new Error("mfa_flow_unavailable");
      }

      const preloadedOptions = auth.takePreloadedPasskeyLoginOptions();
      let assertion;
      if (preloadedOptions) {
        assertion = await auth.completePasskeyLogin(preloadedOptions, setStatus);
      } else {
        const options = await auth.loadPasskeyLoginOptions(setStatus);
        assertion = await auth.completePasskeyLogin(options, setStatus);
      }
      setStatus("login_submitting");

      const response = await fetch(
        `/auth/login_flow/${encodeURIComponent(step.flow_id)}`,
        {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            client_id: flow.clientId,
            passkey_response: JSON.stringify({
              challenge_id: assertion.challenge_id,
              assertion: JSON.parse(assertion.assertion),
            }),
          }),
        },
      );
      const result = await response.json();
      if (!response.ok) throw new Error(result.message || "mfa_verification_failed");

      if (result.type === "create_entry" && result.result) {
        const context = auth.getAuthorizationContext(
          window.location.search,
          window.location.origin,
        );
        const storeToken = typeof flow._storeToken === "boolean"
          ? flow._storeToken
          : context.storeToken;
        const callbackUrl = auth.buildCallbackUrl(
          flow.redirectUri || context.redirectUri,
          result.result,
          flow.oauth2State ?? context.state,
          storeToken,
        );
        clearLoadingOverlay();
        window.location.replace(callbackUrl);
        return;
      }

      if (result.type === "form") {
        // Keep Home Assistant's built-in MFA flow active so its error and retry
        // state remain authoritative after an invalid or mismatched passkey.
        flow.step = result;
        return;
      }
      if (result.type === "abort") {
        flow.step = result;
        return;
      }
      throw new Error("mfa_verification_failed");
    } catch (error) {
      clearLoadingOverlay();
      if (!(["NotAllowedError", "AbortError"].includes(error?.name))) {
        feedback.textContent = mfaErrorText();
      }
    } finally {
      busy = false;
      button.disabled = false;
      updateNativeMfaUi();
    }
  }

  function updateNativeMfaUi() {
    const flow = document.querySelector("ha-authorize ha-auth-flow");
    // ha-auth-flow uses createRenderRoot() { return this }, so Core's form is
    // rendered in the element itself rather than in a shadow root.
    const root = flow?.shadowRoot || flow;
    if (!root) return;

    const action = root.querySelector(".action");
    const form = root.querySelector("ha-auth-form");
    if (!action || !form) return;

    const step = flow.step;
    if (isPasskeyMfaStep(flow)) {
      void auth.preloadPasskeyLoginOptions().catch(() => {});
    }
    const button = action.querySelector("#ha-passkey-mfa-action");
    const feedback = action.querySelector("#ha-passkey-mfa-feedback");
    const nativeSubmit = action.querySelector("ha-button:not(#ha-passkey-mfa-action)");
    if (!isPasskeyMfaStep(flow)) {
      form.style.display = "";
      if (nativeSubmit) nativeSubmit.style.display = "";
      button?.remove();
      feedback?.remove();
      return;
    }

    // Core's native MFA form only supports text and selector inputs. WebAuthn
    // needs a browser credential prompt, so replace that form with a native HA
    // button while submitting the assertion to this same Core flow.
    form.style.display = "none";
    if (nativeSubmit) nativeSubmit.style.display = "none";

    const passkeyButton = button || document.createElement("ha-button");
    passkeyButton.id = "ha-passkey-mfa-action";
    passkeyButton.setAttribute("appearance", "filled");
    passkeyButton.textContent = mfaButtonLabel();
    if (!button) {
      passkeyButton.addEventListener("click", () => {
        const currentFeedback = action.querySelector("#ha-passkey-mfa-feedback");
        if (currentFeedback) {
          return submitPasskeyMfa(flow, passkeyButton, currentFeedback);
        }
      });
      action.append(passkeyButton);
    }

    const errorMessage = feedback || document.createElement("p");
    errorMessage.id = "ha-passkey-mfa-feedback";
    errorMessage.setAttribute("role", "status");
    errorMessage.style.cssText =
      "margin:12px 0 0;color:var(--error-color,#db4437);text-align:center";
    if (step.errors && Object.keys(step.errors).length > 0) {
      errorMessage.textContent = mfaErrorText();
    }
    if (!feedback) action.append(errorMessage);
  }

  function observeNativeMfaUi() {
    if (typeof MutationObserver !== "function" || !document.documentElement) {
      return;
    }

    let observedFlow = null;
    let flowObserver = null;

    const attach = () => {
      const flow = document.querySelector("ha-authorize ha-auth-flow");
      if (!flow || flow === observedFlow) {
        updateNativeMfaUi();
        return;
      }
      observedFlow = flow;
      flowObserver?.disconnect();
      flowObserver = new MutationObserver(updateNativeMfaUi);
      flowObserver.observe(flow.shadowRoot || flow, {
        childList: true,
        subtree: true,
      });
      updateNativeMfaUi();
    };

    new MutationObserver(attach).observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
    attach();
    void loadTranslations().then(updateNativeMfaUi);
  }

  function observePasskeyProvider() {
    if (typeof MutationObserver !== "function" || !document.documentElement) return;

    let observer;
    const check = () => {
      const picker = document.querySelector("ha-authorize ha-pick-auth-provider");
      if (!picker?.authProviders?.some((provider) => provider?.type === DOMAIN)) {
        return;
      }

      observer?.disconnect();
      const context = auth.getAuthorizationContext(
        window.location.search,
        window.location.origin,
      );
      // Only prefetch after Core has rendered the passkey provider. The form
      // remains interactive while these same-origin requests warm the click.
      void auth.preloadPasskeyLoginOptions().catch(() => {});
      void ensureCorePkceSupport(context).catch(() => {});
    };

    observer = new MutationObserver(check);
    observer.observe(document.documentElement, { childList: true, subtree: true });
    check();
  }

  observeNativeMfaUi();
  observePasskeyProvider();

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
