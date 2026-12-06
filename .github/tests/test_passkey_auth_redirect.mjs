import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import test from "node:test";

const helperSource = readFileSync(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-login.js",
    import.meta.url,
  ),
  "utf8",
);
const bridgeSource = readFileSync(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-redirect.js",
    import.meta.url,
  ),
  "utf8",
);

function loadBridge(path, href, fetch, setupNativeFlow = null, providerPicker = null) {
  const listeners = new Map();
  const elements = [];
  function findDescendant(element, selector) {
    for (const child of element.children) {
      const matches = selector.startsWith("#")
        ? child.id === selector.slice(1)
        : selector === ".action"
          ? child.className === "action"
          : selector === "ha-auth-form"
            ? child.tagName === "HA-AUTH-FORM"
            : selector === "ha-button:not(#ha-passkey-mfa-action)"
              ? child.tagName === "HA-BUTTON" && child.id !== "ha-passkey-mfa-action"
              : false;
      if (matches) return child;
      const nested = findDescendant(child, selector);
      if (nested) return nested;
    }
    return null;
  }
  function createElement(tagName) {
    const element = {
      tagName: String(tagName).toUpperCase(),
      id: "",
      className: "",
      style: {},
      attributes: {},
      children: [],
      parent: null,
      eventListeners: new Map(),
      textContent: "",
      append(...children) {
        for (const child of children) {
          child.parent = this;
          this.children.push(child);
        }
      },
      querySelector(selector) {
        return findDescendant(this, selector);
      },
      addEventListener(name, callback) {
        this.eventListeners.set(name, callback);
      },
      remove() {
        if (!this.parent) return;
        const index = this.parent.children.indexOf(this);
        if (index >= 0) this.parent.children.splice(index, 1);
        this.parent = null;
      },
      setAttribute(name, value) {
        this.attributes[name] = value;
      },
    };
    elements.push(element);
    return element;
  }
  const parsedUrl = new URL(href);
  const location = {
    pathname: path,
    href,
    search: parsedUrl.search,
    origin: parsedUrl.origin,
    assigned: null,
    replaced: null,
    assign(url) {
      this.assigned = url;
    },
    replace(url) {
      this.replaced = url;
    },
  };
  const body = createElement("body");
  const head = createElement("head");
  const nativeFlow = setupNativeFlow
    ? setupNativeFlow({ createElement })
    : null;
  const document = {
    body,
    head,
    documentElement: { lang: "en" },
    addEventListener(name, callback, capture) {
      listeners.set(name, { callback, capture });
    },
    getElementById(id) {
      return elements.find((element) => element.id === id && element.parent) || null;
    },
    querySelector(selector) {
      if (selector === "ha-authorize ha-auth-flow") return nativeFlow;
      if (selector === "ha-authorize ha-pick-auth-provider") return providerPicker;
      return null;
    },
    createElement(tagName) {
      return createElement(tagName);
    },
  };
  const navigator = {
    language: "en",
    userActivation: { isActive: true },
    credentials: {
      async get({ publicKey }) {
        assert.ok(publicKey.challenge instanceof ArrayBuffer);
        assert.equal(Object.hasOwn(publicKey, "allowCredentials"), false);
        return {
          id: "credential-id",
          rawId: Uint8Array.from([1, 2, 3]).buffer,
          type: "public-key",
          authenticatorAttachment: "platform",
          response: {
            clientDataJSON: Uint8Array.from([4]).buffer,
            authenticatorData: Uint8Array.from([5]).buffer,
            signature: Uint8Array.from([6]).buffer,
            userHandle: null,
          },
        };
      },
    },
  };
  const window = {
    location,
    document,
    navigator,
    isSecureContext: true,
    PublicKeyCredential: function PublicKeyCredential() {},
  };
  const context = {
    window,
    document,
    navigator,
    fetch,
    URL,
    URLSearchParams,
    Uint8Array,
    ArrayBuffer,
    atob,
    btoa,
    encodeURIComponent,
    MutationObserver: class MutationObserver {
      constructor(callback) {
        this.callback = callback;
      }
      observe() {}
      disconnect() {}
    },
  };

  vm.runInNewContext(helperSource, context);
  vm.runInNewContext(bridgeSource, context);
  return { window, location, listeners, document, navigator, nativeFlow };
}

function jsonResponse(body, ok = true) {
  return { ok, json: async () => body };
}

function authorizationUrl() {
  const params = new URLSearchParams({
    response_type: "code",
    redirect_uri: "https://ha.example/?auth_callback=1&source=mobile",
    client_id: "https://ha.example/",
    state: "encoded-state+/=",
    code_challenge: "trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c",
    code_challenge_method: "S256",
  });
  return `https://ha.example/auth/authorize?${params}#remember-me`;
}

test("starts WebAuthn from the provider-selection click and preserves OAuth/PKCE", async () => {
  const calls = [];
  let credentialPromptStarted = false;
  const fetch = async (url, init = {}) => {
    calls.push({ url, init });
    if (url === "/.well-known/oauth-authorization-server") {
      return jsonResponse({ code_challenge_methods_supported: ["S256"] });
    }
    if (url === "/auth/login_flow") {
      return jsonResponse({ flow_id: "flow-1" });
    }
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({
        challenge_id: "challenge-1",
        publicKey: { challenge: "AQID" },
      });
    }
    if (url === "/auth/login_flow/flow-1") {
      return jsonResponse({ type: "create_entry", result: "auth-code" });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const { window, location, listeners, navigator, document } = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
    null,
    { authProviders: [{ type: "passkey_fido2_auth" }] },
  );
  await window.haPasskeyAuth?.preloadPasskeyLoginOptions?.();
  const originalGet = navigator.credentials.get;
  navigator.credentials.get = async (...args) => {
    credentialPromptStarted = true;
    assert.ok(document.getElementById("ha-passkey-auth-overlay"));
    assert.ok(document.getElementById("ha-passkey-auth-spinner"));
    assert.equal(
      document.getElementById("ha-passkey-auth-logo").src,
      "/passkey_fido2_auth_static/logo.png",
    );
    assert.deepEqual(
      document.getElementById("ha-passkey-auth-card").children.map((child) => child.id),
      ["ha-passkey-auth-spinner", "ha-passkey-auth-logo", "ha-passkey-auth-status"],
    );
    assert.match(
      document.getElementById("ha-passkey-auth-loading-style").textContent,
      /backdrop-filter:\s*blur\(9px\)/,
    );
    assert.match(
      document.getElementById("ha-passkey-auth-loading-style").textContent,
      /#ha-passkey-auth-card\s*\{[^}]*width:\s*min\(100%,\s*520px\)/s,
    );
    assert.match(
      document.getElementById("ha-passkey-auth-loading-style").textContent,
      /#ha-passkey-auth-logo\s*\{[^}]*width:\s*min\(100%,\s*440px\)[^}]*height:\s*auto[^}]*max-height:\s*min\(38vh,\s*220px\)/s,
    );
    assert.match(
      document.getElementById("ha-passkey-auth-loading-style").textContent,
      /#ha-passkey-auth-logo\s*\{[^}]*animation:\s*none/s,
    );
    return originalGet(...args);
  };
  const event = {
    detail: { type: "passkey_fido2_auth" },
    prevented: false,
    stopped: false,
    preventDefault() {
      this.prevented = true;
    },
    stopImmediatePropagation() {
      this.stopped = true;
    },
  };

  await listeners.get("pick-auth-provider").callback(event);

  const request = calls.find((call) => call.url === "/auth/login_flow");
  const loginRequest = JSON.parse(request.init.body);
  assert.equal(loginRequest.handler[0], "passkey_fido2_auth");
  assert.equal(loginRequest.code_challenge, "trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c");
  assert.equal(credentialPromptStarted, true);
  assert.equal(event.prevented, true);
  assert.equal(event.stopped, true);
  assert.equal(location.assigned, null);
  assert.equal(document.getElementById("ha-passkey-auth-overlay"), null);

  const callback = new URL(location.replaced);
  assert.equal(callback.pathname, "/");
  assert.equal(callback.searchParams.get("auth_callback"), "1");
  assert.equal(callback.searchParams.get("source"), "mobile");
  assert.equal(callback.searchParams.get("code"), "auth-code");
  assert.equal(callback.searchParams.get("state"), "encoded-state+/=");
  assert.equal(callback.searchParams.get("storeToken"), "true");
});

test("keeps the original Home Assistant login page after preparation errors", async () => {
  const deleted = [];
  const fetch = async (url, init = {}) => {
    if (url === "/.well-known/oauth-authorization-server") {
      return jsonResponse({ code_challenge_methods_supported: ["S256"] });
    }
    if (url === "/auth/login_flow") return jsonResponse({ flow_id: "flow-2" });
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({ error: "no_credentials_registered" }, false);
    }
    if (url === "/auth/login_flow/flow-2" && init.method === "DELETE") {
      deleted.push(url);
      return jsonResponse({});
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const { location, listeners, document } = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
  );

  await listeners.get("pick-auth-provider").callback({
    detail: { type: "passkey_fido2_auth" },
    preventDefault() {},
    stopImmediatePropagation() {},
  });

  assert.equal(location.pathname, "/auth/authorize");
  assert.equal(location.href, authorizationUrl());
  assert.equal(location.assigned, null);
  assert.equal(location.replaced, null);
  assert.equal(document.getElementById("ha-passkey-auth-overlay"), null);
  assert.deepEqual(deleted, ["/auth/login_flow/flow-2"]);
});

test("starts the WebAuthn chooser from the click even if activation expires afterward", async () => {
  const deleted = [];
  const fetch = async (url, init = {}) => {
    if (url === "/.well-known/oauth-authorization-server") {
      return jsonResponse({ code_challenge_methods_supported: ["S256"] });
    }
    if (url === "/auth/login_flow") return jsonResponse({ flow_id: "flow-3" });
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({
        challenge_id: "challenge-3",
        publicKey: { challenge: "AQID" },
      });
    }
    if (url === "/auth/login_flow/flow-3" && init.method === "DELETE") {
      deleted.push(url);
      return jsonResponse({});
    }
    throw new Error("Unexpected request: " + url);
  };
  const bridge = loadBridge("/auth/authorize", authorizationUrl(), fetch);
  await bridge.window.haPasskeyAuth.preloadPasskeyLoginOptions();
  let promptStarted = false;
  let resolveCredential;
  bridge.navigator.credentials.get = () => {
    promptStarted = true;
    return new Promise((resolve) => {
      resolveCredential = resolve;
    });
  };

  const signIn = bridge.listeners.get("pick-auth-provider").callback({
    detail: { type: "passkey_fido2_auth" },
    preventDefault() {},
    stopImmediatePropagation() {},
  });
  assert.equal(promptStarted, true);
  bridge.navigator.userActivation.isActive = false;
  resolveCredential(null);
  await signIn;

  assert.equal(bridge.location.pathname, "/auth/authorize");
  assert.equal(bridge.location.href, authorizationUrl());
  assert.equal(bridge.location.assigned, null);
  assert.equal(bridge.document.getElementById("ha-passkey-auth-overlay"), null);
  assert.equal(promptStarted, true);
  assert.deepEqual(deleted, ["/auth/login_flow/flow-3"]);
});

for (const errorName of ["AbortError", "NotAllowedError"]) {
  test(`returns to the original login form after ${errorName}`, async () => {
    const deleted = [];
    const fetch = async (url, init = {}) => {
      if (url === "/.well-known/oauth-authorization-server") {
        return jsonResponse({ code_challenge_methods_supported: ["S256"] });
      }
      if (url === "/auth/login_flow") return jsonResponse({ flow_id: "flow-cancel" });
      if (url === "/api/passkey_fido2_auth/login/options") {
        return jsonResponse({
          challenge_id: "challenge-cancel",
          publicKey: { challenge: "AQID" },
        });
      }
      if (url === "/auth/login_flow/flow-cancel" && init.method === "DELETE") {
        deleted.push(url);
        return jsonResponse({});
      }
      throw new Error(`Unexpected request: ${url}`);
    };
    const bridge = loadBridge("/auth/authorize", authorizationUrl(), fetch);
    bridge.navigator.credentials.get = async () => {
      throw new DOMException("User cancelled the passkey prompt", errorName);
    };

    await bridge.listeners.get("pick-auth-provider").callback({
      detail: { type: "passkey_fido2_auth" },
      preventDefault() {},
      stopImmediatePropagation() {},
    });

    assert.equal(bridge.location.pathname, "/auth/authorize");
    assert.equal(bridge.location.href, authorizationUrl());
    assert.equal(bridge.location.assigned, null);
    assert.equal(bridge.location.replaced, null);
    assert.equal(bridge.document.getElementById("ha-passkey-auth-overlay"), null);
    assert.deepEqual(deleted, ["/auth/login_flow/flow-cancel"]);
  });
}

test("does not intercept other providers or install outside the authorize route", () => {
  const fetch = async () => jsonResponse({});
  const { location, listeners } = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
  );

  listeners.get("pick-auth-provider").callback({
    detail: { type: "homeassistant" },
  });
  assert.equal(location.assigned, null);

  const fallback = loadBridge(
    "/auth/passkey_fido2_auth",
    "https://ha.example/auth/passkey_fido2_auth",
    fetch,
  );
  assert.equal(fallback.listeners.has("pick-auth-provider"), false);
});

test("installs the provider event handler only once", () => {
  const fetch = async () => jsonResponse({});
  const bridge = loadBridge("/auth/authorize", authorizationUrl(), fetch);
  vm.runInNewContext(bridgeSource, {
    window: bridge.window,
    document: bridge.document,
    navigator: bridge.navigator,
    fetch,
    URL,
    URLSearchParams,
  });

  assert.equal(bridge.listeners.size, 1);
});

function setupCoreMfaFlow({ createElement }) {
  const flow = createElement("ha-auth-flow");
  flow.clientId = "https://ha.example/";
  flow.redirectUri = "https://ha.example/?auth_callback=1&source=mobile";
  flow.oauth2State = "encoded-state+/=";
  flow._storeToken = true;
  flow.step = {
    type: "form",
    step_id: "mfa",
    flow_id: "mfa-flow-1",
    description_placeholders: { mfa_module_id: "passkey_fido2_auth" },
    data_schema: [],
  };

  const form = createElement("ha-auth-form");
  const action = createElement("div");
  action.className = "action";
  const next = createElement("ha-button");
  next.id = "native-next";
  action.append(next);
  flow.append(form, action);
  return flow;
}

test("renders a native passkey action in Core's light-DOM MFA flow", async () => {
  const requestBodies = [];
  const fetch = async (url, init = {}) => {
    if (url.endsWith("passkey-panel-translations.json")) {
      return jsonResponse({ en: { mfa_action: "Verify with a passkey" } });
    }
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({
        challenge_id: "mfa-challenge-1",
        publicKey: { challenge: "AQID" },
      });
    }
    if (url === "/auth/login_flow/mfa-flow-1") {
      requestBodies.push(JSON.parse(init.body));
      return jsonResponse({ type: "create_entry", result: "mfa-auth-code" });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const bridge = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
    setupCoreMfaFlow,
  );
  const flow = bridge.nativeFlow;
  const action = flow.querySelector(".action");
  const form = flow.querySelector("ha-auth-form");
  const next = action.querySelector("ha-button:not(#ha-passkey-mfa-action)");
  const button = action.querySelector("#ha-passkey-mfa-action");

  assert.ok(button);
  assert.equal(button.textContent, "Verify with a passkey");
  assert.equal(form.style.display, "none");
  assert.equal(next.style.display, "none");

  await button.eventListeners.get("click")();

  assert.equal(requestBodies.length, 1);
  assert.equal(requestBodies[0].client_id, "https://ha.example/");
  const passkeyResponse = JSON.parse(requestBodies[0].passkey_response);
  assert.equal(passkeyResponse.challenge_id, "mfa-challenge-1");
  assert.equal(passkeyResponse.assertion.id, "credential-id");
  const callback = new URL(bridge.location.replaced);
  assert.equal(callback.searchParams.get("code"), "mfa-auth-code");
  assert.equal(callback.searchParams.get("state"), "encoded-state+/=");
  assert.equal(callback.searchParams.get("storeToken"), "true");
});

test("keeps the native MFA screen available when WebAuthn is cancelled", async () => {
  const fetch = async (url) => {
    if (url.endsWith("passkey-panel-translations.json")) {
      return jsonResponse({ en: { mfa_action: "Verify with a passkey" } });
    }
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({
        challenge_id: "mfa-challenge-2",
        publicKey: { challenge: "AQID" },
      });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const bridge = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
    setupCoreMfaFlow,
  );
  bridge.navigator.credentials.get = async () => {
    const error = new Error("Prompt cancelled");
    error.name = "NotAllowedError";
    throw error;
  };
  const action = bridge.nativeFlow.querySelector(".action");
  const button = action.querySelector("#ha-passkey-mfa-action");

  await button.eventListeners.get("click")();

  assert.equal(bridge.nativeFlow.step.step_id, "mfa");
  assert.ok(action.querySelector("#ha-passkey-mfa-action"));
  assert.equal(action.querySelector("ha-button:not(#ha-passkey-mfa-action)").style.display, "none");
  assert.equal(bridge.document.getElementById("ha-passkey-auth-overlay"), null);
  assert.equal(bridge.location.replaced, null);
});
