/* Start WebAuthn from the original Home Assistant provider selection. */
(function () {
  const DOMAIN = "passkey_fido2_auth";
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

  function setStatus(step) {
    let status = document.getElementById("ha-passkey-auth-status");
    if (!status) {
      status = document.createElement("div");
      status.id = "ha-passkey-auth-status";
      status.setAttribute("role", "status");
      status.setAttribute("aria-live", "polite");
      status.style.position = "fixed";
      status.style.inset = "auto 16px 16px";
      status.style.zIndex = "10000";
      status.style.padding = "12px 16px";
      status.style.borderRadius = "12px";
      status.style.background = "var(--card-background-color, #252525)";
      status.style.color = "var(--primary-text-color, #fff)";
      status.style.boxShadow = "0 2px 12px #0005";
      document.body.append(status);
    }

    const german = String(navigator.language || "").toLowerCase().startsWith("de");
    const messages = german
      ? {
          preparing: "Passkey-Anmeldung wird vorbereitet …",
          touch: "Bestätige die Passkey-Abfrage auf deinem Gerät …",
          submitting: "Anmeldung wird abgeschlossen …",
        }
      : {
          preparing: "Preparing passkey sign-in …",
          touch: "Confirm the passkey prompt on your device …",
          submitting: "Completing sign-in …",
        };
    status.textContent = messages[step] || messages.preparing;
  }

  function fallbackToDedicatedPage(code) {
    const target = new URL(window.location.href);
    target.pathname = loginPath;
    target.searchParams.set("passkey_error", code);
    window.location.assign(target.toString());
  }

  function getErrorCode(error) {
    if (error?.name === "NotAllowedError") return "login_error";

    const code = error?.message;
    const knownCodes = new Set([
      "invalid_auth",
      "login_options_failed",
      "login_flow_failed",
      "login_unsupported",
      "no_credentials_registered",
      "oauth_pkce_metadata_unavailable",
      "oauth_pkce_unsupported",
      "oauth_state_missing",
      "invalid_pkce_parameters",
      "unsupported_response_type",
      "user_activation_required",
    ]);
    return knownCodes.has(code) ? code : "login_error";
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

    try {
      if (
        !window.isSecureContext ||
        typeof window.PublicKeyCredential === "undefined" ||
        typeof navigator.credentials?.get !== "function"
      ) {
        throw new Error("login_unsupported");
      }

      setStatus("preparing");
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
      // If the browser has already expired activation, the dedicated page gives
      // the user its own explicit button instead of silently failing.
      if (navigator.userActivation?.isActive === false) {
        throw new Error("user_activation_required");
      }

      setStatus("touch");
      const assertion = await auth.completePasskeyLogin(optionsResult.value);
      setStatus("submitting");
      const callbackUrl = await completeLogin(login, assertion);
      window.location.replace(callbackUrl);
    } catch (error) {
      await deleteLoginFlow(login);
      fallbackToDedicatedPage(getErrorCode(error));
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
