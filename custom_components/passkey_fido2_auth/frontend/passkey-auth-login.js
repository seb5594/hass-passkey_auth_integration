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

  async function triggerPasskeyLogin(statusCb) {
    if (!window.PublicKeyCredential) {
      throw new Error("WebAuthn is not supported in this browser or requires HTTPS.");
    }
    statusCb("Contacting Home Assistant Passkey service...");
    const optResp = await fetch("/api/passkey_fido2_auth/login/options", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    const optData = await optResp.json();
    if (!optResp.ok) {
      throw new Error(optData.message || optData.error || "No Passkeys registered.");
    }

    statusCb("Touch your YubiKey (USB / NFC) or verify Passkey...");
    const assertion = await navigator.credentials.get({
      publicKey: prepareGetOptions(optData.publicKey),
    });
    if (!assertion) {
      throw new Error("No credential returned by authenticator.");
    }

    return {
      challenge_id: optData.challenge_id,
      assertion: JSON.stringify(serializeAssertion(assertion)),
    };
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
    registerNewPasskey,
  };

  // Enhance Home Assistant's native /auth/authorize login screen if present
  function injectLoginHelperBanner() {
    if (!window.location.pathname.startsWith("/auth/authorize")) return;
    if (document.getElementById("ha-passkey-login-box")) return;

    const host = document.querySelector("ha-authorize") || document.body;
    if (!host) return;

    const box = document.createElement("div");
    box.id = "ha-passkey-login-box";
    box.style.cssText =
      "max-width:400px;margin:16px auto;padding:14px 16px;border-radius:12px;" +
      "background:var(--card-background-color,#1c1c1c);color:var(--primary-text-color,#fff);" +
      "border:1px solid rgba(132,189,0,0.45);box-shadow:0 4px 16px rgba(0,0,0,0.25);" +
      "font-family:var(--paper-font-body1_-_font-family,sans-serif);text-align:center;";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = "🔑 Sign in with Passkey / YubiKey (NFC & USB)";
    btn.style.cssText =
      "width:100%;padding:10px 14px;border:none;border-radius:8px;cursor:pointer;" +
      "background:#84bd00;color:#111;font-weight:700;font-size:14px;";

    const status = document.createElement("div");
    status.style.cssText = "margin-top:8px;font-size:12px;opacity:0.85;";

    const attr = document.createElement("div");
    attr.style.cssText = "margin-top:10px;font-size:11px;opacity:0.75;";
    attr.innerHTML =
      'Passkey support provided by <a href="https://github.com/seb5594" target="_blank" rel="noopener noreferrer" style="color:#03a9f4;text-decoration:none;font-weight:600;">seb5594</a>';

    btn.onclick = async () => {
      try {
        const result = await triggerPasskeyLogin((msg) => {
          status.textContent = msg;
        });
        status.textContent = "Verified! Submitting login flow...";
        // Populate Home Assistant's PasskeyLoginFlow fields if active in Shadow DOM
        const findInputs = (root) => {
          let inputs = Array.from(root.querySelectorAll("input"));
          root.querySelectorAll("*").forEach((el) => {
            if (el.shadowRoot) inputs = inputs.concat(findInputs(el.shadowRoot));
          });
          return inputs;
        };
        const inputs = findInputs(document);
        const cidInput = inputs.find((i) => i.name === "challenge_id");
        const assInput = inputs.find((i) => i.name === "assertion");
        if (cidInput && assInput) {
          cidInput.value = result.challenge_id;
          cidInput.dispatchEvent(new Event("input", { bubbles: true }));
          assInput.value = result.assertion;
          assInput.dispatchEvent(new Event("input", { bubbles: true }));
          const submitBtn = Array.from(document.querySelectorAll("mwc-button, ha-button, button")).find(
            (b) => (b.textContent || "").toLowerCase().includes("next") || (b.textContent || "").toLowerCase().includes("weiter")
          );
          if (submitBtn) submitBtn.click();
        } else {
          status.textContent =
            "Select 'Passkey / YubiKey (WebAuthn)' in the provider dropdown below, then tap again.";
        }
      } catch (err) {
        status.textContent = err.message || String(err);
      }
    };

    box.append(btn, status, attr);
    host.appendChild(box);
  }

  setInterval(injectLoginHelperBanner, 800);
})();
