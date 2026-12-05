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

function loadBridge(path, href, fetch) {
  const listeners = new Map();
  const elements = [];
  function createElement(tagName) {
    const element = {
      tagName: String(tagName).toUpperCase(),
      id: "",
      style: {},
      attributes: {},
      children: [],
      parent: null,
      textContent: "",
      append(...children) {
        for (const child of children) {
          child.parent = this;
          this.children.push(child);
        }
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
  };

  vm.runInNewContext(helperSource, context);
  vm.runInNewContext(bridgeSource, context);
  return { window, location, listeners, document, navigator };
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
        publicKey: { challenge: "AQID", allowCredentials: [] },
      });
    }
    if (url === "/auth/login_flow/flow-1") {
      return jsonResponse({ type: "create_entry", result: "auth-code" });
    }
    throw new Error(`Unexpected request: ${url}`);
  };
  const { location, listeners, navigator, document } = loadBridge(
    "/auth/authorize",
    authorizationUrl(),
    fetch,
  );
  const originalGet = navigator.credentials.get;
  navigator.credentials.get = async (...args) => {
    credentialPromptStarted = true;
    assert.ok(document.getElementById("ha-passkey-auth-overlay"));
    assert.ok(document.getElementById("ha-passkey-auth-spinner"));
    assert.equal(
      document.getElementById("ha-passkey-auth-logo").src,
      "/passkey_fido2_auth_static/passkey-login-logo.png",
    );
    assert.match(
      document.getElementById("ha-passkey-auth-loading-style").textContent,
      /backdrop-filter:\s*blur\(9px\)/,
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

test("keeps the original login page if browser activation expires", async () => {
  const deleted = [];
  const fetch = async (url, init = {}) => {
    if (url === "/.well-known/oauth-authorization-server") {
      return jsonResponse({ code_challenge_methods_supported: ["S256"] });
    }
    if (url === "/auth/login_flow") return jsonResponse({ flow_id: "flow-3" });
    if (url === "/api/passkey_fido2_auth/login/options") {
      return jsonResponse({
        challenge_id: "challenge-3",
        publicKey: { challenge: "AQID", allowCredentials: [] },
      });
    }
    if (url === "/auth/login_flow/flow-3" && init.method === "DELETE") {
      deleted.push(url);
      return jsonResponse({});
    }
    throw new Error("Unexpected request: " + url);
  };
  const bridge = loadBridge("/auth/authorize", authorizationUrl(), fetch);
  bridge.navigator.userActivation.isActive = false;
  let promptStarted = false;
  bridge.navigator.credentials.get = async () => {
    promptStarted = true;
    return null;
  };

  await bridge.listeners.get("pick-auth-provider").callback({
    detail: { type: "passkey_fido2_auth" },
    preventDefault() {},
    stopImmediatePropagation() {},
  });

  assert.equal(bridge.location.pathname, "/auth/authorize");
  assert.equal(bridge.location.href, authorizationUrl());
  assert.equal(bridge.location.assigned, null);
  assert.equal(bridge.document.getElementById("ha-passkey-auth-overlay"), null);
  assert.equal(promptStarted, false);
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
          publicKey: { challenge: "AQID", allowCredentials: [] },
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
