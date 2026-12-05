/* Home Assistant Native Passkey / YubiKey (FIDO2/WebAuthn) Frontend Bridge
 * Passkey support provided by seb5594 (https://github.com/seb5594)
 */
(function () {
  if (window.__haPasskeyAuthLoaded) return;
  window.__haPasskeyAuthLoaded = true;

  function b64urlToBuffer(b64url) {
    const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
    const base64 = (b64url + pad).replace(/-/g, "+").replace(/_/g, "/");
    const raw = atob(base64);
    const out = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out.buffer;
  }

  function bufferToB64url(buf) {
    const bytes = new Uint8Array(buf);
    let bin = "";
    for (let i = 0; i < bytes.byteLength; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
  }

  function getAuthorizationContext(search, origin) {
    const params = new URLSearchParams(search);
    const defaultClientId = `${origin}/`;
    const clientId = params.get("client_id") || defaultClientId;
    const requestedStoreToken = params.get("storeToken");
    const hasOAuthParameters = [
      "client_id",
      "redirect_uri",
      "state",
      "code_challenge",
      "code_challenge_method",
      "response_type",
    ].some((key) => params.has(key));
    const requestedState = params.get("state");

    return {
      clientId,
      redirectUri:
        params.get("redirect_uri") || `${origin}/?auth_callback=1`,
      state:
        requestedState ||
        (hasOAuthParameters
          ? null
          : btoa(JSON.stringify({ hassUrl: origin, clientId }))),
      codeChallenge: params.get("code_challenge") || undefined,
      codeChallengeMethod: params.get("code_challenge_method") || undefined,
      responseType: params.get("response_type") || undefined,
      storeToken:
        requestedStoreToken === null
          ? clientId === defaultClientId
          : requestedStoreToken === "true",
    };
  }

  function buildLoginFlowRequest(context, providerType) {
    if (context.responseType && context.responseType !== "code") {
      throw new Error("unsupported_response_type");
    }

    const request = {
      client_id: context.clientId,
      redirect_uri: context.redirectUri,
      handler: [providerType, null],
    };

    if (!context.state) {
      throw new Error("oauth_state_missing");
    }

    // Home Assistant Core versions in our compatibility window do not all
    // accept response_type on /auth/login_flow. Authorization-code is the
    // endpoint's default, so validate the input above and omit that field.
    // PKCE is only sent when the complete S256 pair is present and valid.
    if (context.codeChallenge || context.codeChallengeMethod) {
      if (
        !context.codeChallenge ||
        !/^[A-Za-z0-9_-]{43}$/.test(context.codeChallenge) ||
        context.codeChallengeMethod !== "S256"
      ) {
        throw new Error("invalid_pkce_parameters");
      }
      request.code_challenge = context.codeChallenge;
      request.code_challenge_method = context.codeChallengeMethod;
    }
    return request;
  }

  function buildCallbackUrl(redirectUri, authCode, state, storeToken) {
    const target = new URL(redirectUri);
    target.searchParams.set("code", authCode);
    if (state !== null && state !== undefined) {
      target.searchParams.set("state", state);
    }
    if (storeToken) {
      target.searchParams.set("storeToken", "true");
    } else {
      target.searchParams.delete("storeToken");
    }
    return target.toString();
  }

  function prepareGetOptions(pk) {
    return {
      ...pk,
      challenge: b64urlToBuffer(pk.challenge),
      allowCredentials: (pk.allowCredentials || []).map((c) => ({
        ...c,
        id: b64urlToBuffer(c.id),
      })),
    };
  }

  function prepareCreateOptions(pk) {
    return {
      ...pk,
      challenge: b64urlToBuffer(pk.challenge),
      user: {
        ...pk.user,
        id: b64urlToBuffer(pk.user.id),
      },
      excludeCredentials: (pk.excludeCredentials || []).map((c) => ({
        ...c,
        id: b64urlToBuffer(c.id),
      })),
    };
  }

  function serializeAssertion(cred) {
    const resp = cred.response;
    return {
      id: cred.id,
      rawId: bufferToB64url(cred.rawId),
      type: cred.type,
      authenticatorAttachment: cred.authenticatorAttachment || null,
      response: {
        clientDataJSON: bufferToB64url(resp.clientDataJSON),
        authenticatorData: bufferToB64url(resp.authenticatorData),
        signature: bufferToB64url(resp.signature),
        userHandle: resp.userHandle ? bufferToB64url(resp.userHandle) : null,
      },
    };
  }

  function serializeAttestation(cred) {
    const resp = cred.response;
    return {
      id: cred.id,
      rawId: bufferToB64url(cred.rawId),
      type: cred.type,
      authenticatorAttachment: cred.authenticatorAttachment || null,
      response: {
        clientDataJSON: bufferToB64url(resp.clientDataJSON),
        attestationObject: bufferToB64url(resp.attestationObject),
        transports: typeof resp.getTransports === "function" ? resp.getTransports() : [],
      },
    };
  }

  async function loadPasskeyLoginOptions(statusCb = () => {}) {
    if (!window.PublicKeyCredential) {
      throw new Error("WebAuthn is not supported in this browser or requires HTTPS.");
    }
    statusCb("login_starting");
    const optResp = await fetch("/api/passkey_fido2_auth/login/options", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    const optData = await optResp.json();
    if (!optResp.ok) {
      throw new Error(optData.error || "login_options_failed");
    }

    return {
      challengeId: optData.challenge_id,
      publicKey: optData.publicKey,
    };
  }

  async function completePasskeyLogin(loginOptions, statusCb = () => {}) {
    statusCb("login_touch");
    const assertion = await navigator.credentials.get({
      publicKey: prepareGetOptions(loginOptions.publicKey),
    });
    if (!assertion) {
      throw new Error("No credential returned by authenticator.");
    }

    return {
      challenge_id: loginOptions.challengeId,
      assertion: JSON.stringify(serializeAssertion(assertion)),
    };
  }

  async function triggerPasskeyLogin(statusCb) {
    const loginOptions = await loadPasskeyLoginOptions(statusCb);
    return completePasskeyLogin(loginOptions, statusCb);
  }

  async function registerNewPasskey(label) {
    const ha = document.querySelector("home-assistant");
    const token = ha && ha.hass && ha.hass.auth && ha.hass.auth.data
      ? ha.hass.auth.data.access_token
      : null;
    if (!token) {
      throw new Error("Must be logged in to Home Assistant to register a Passkey.");
    }

    const optResp = await fetch("/api/passkey_fido2_auth/register/options", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
    });
    const optData = await optResp.json();
    if (!optResp.ok) {
      throw new Error(optData.error || "Failed to start Passkey registration.");
    }

    const attestation = await navigator.credentials.create({
      publicKey: prepareCreateOptions(optData.publicKey),
    });
    if (!attestation) {
      throw new Error("Authenticator cancelled registration.");
    }

    const verResp = await fetch("/api/passkey_fido2_auth/register/verify", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({
        challenge_id: optData.challenge_id,
        label: label || "YubiKey Security Key NFC",
        credential: serializeAttestation(attestation),
      }),
    });
    const verData = await verResp.json();
    if (!verResp.ok) {
      throw new Error(verData.error || "Passkey verification failed.");
    }
    return verData.credential;
  }

  // Expose helper globally for custom Lovelace cards / profile enrollment dialogs
  window.haPasskeyAuth = {
    triggerPasskeyLogin,
    loadPasskeyLoginOptions,
    completePasskeyLogin,
    registerNewPasskey,
    getAuthorizationContext,
    buildLoginFlowRequest,
    buildCallbackUrl,
  };
})();
