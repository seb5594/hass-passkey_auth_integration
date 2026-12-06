import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const frontendScript = await readFile(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-login.js",
    import.meta.url,
  ),
  "utf8",
);
const loginPageScript = await readFile(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-login-page.js",
    import.meta.url,
  ),
  "utf8",
);

function loadHelpers() {
  const window = {};
  vm.runInNewContext(frontendScript, { window, URLSearchParams, URL, btoa });
  return window.haPasskeyAuth;
}

test("keeps OAuth state, redirect URI, and PKCE from an authorize URL", () => {
  const helpers = loadHelpers();
  const params = new URLSearchParams({
    response_type: "code",
    redirect_uri: "https://ha.example/?auth_callback=1&source=mobile",
    client_id: "https://ha.example/",
    state: "state-with-special-chars+/=",
    code_challenge: "pkce-challenge-value",
    code_challenge_method: "S256",
  });
  const context = helpers.getAuthorizationContext(
    `?${params}`,
    "https://ha.example",
  );

  assert.deepEqual(JSON.parse(JSON.stringify(context)), {
    clientId: "https://ha.example/",
    redirectUri: "https://ha.example/?auth_callback=1&source=mobile",
    state: "state-with-special-chars+/=",
    codeChallenge: "pkce-challenge-value",
    codeChallengeMethod: "S256",
    responseType: "code",
    storeToken: true,
  });
});

test("uses the standalone defaults when no OAuth parameters are present", () => {
  const context = loadHelpers().getAuthorizationContext(
    "",
    "https://ha.example",
  );

  assert.equal(context.clientId, "https://ha.example/");
  assert.equal(context.redirectUri, "https://ha.example/?auth_callback=1");
  assert.deepEqual(JSON.parse(atob(context.state)), {
    hassUrl: "https://ha.example",
    clientId: "https://ha.example/",
  });
  assert.equal(context.storeToken, true);
  assert.equal(context.codeChallenge, undefined);

  const callback = new URL(
    loadHelpers().buildCallbackUrl(
      context.redirectUri,
      "issued-code",
      context.state,
      context.storeToken,
    ),
  );
  assert.equal(callback.searchParams.get("state"), context.state);
  assert.equal(callback.searchParams.get("code"), "issued-code");
  assert.equal(callback.searchParams.get("storeToken"), "true");
});

test("forwards the original OAuth client and PKCE values to Home Assistant", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&redirect_uri=https%3A%2F%2Fha.example%2F%3Fauth_callback%3D1&response_type=code&state=encoded-oauth-state&code_challenge=trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c&code_challenge_method=S256",
    "https://ha.example",
  );

  assert.deepEqual(
    JSON.parse(
      JSON.stringify(
        helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
      ),
    ),
    {
      client_id: "https://ha.example/",
      redirect_uri: "https://ha.example/?auth_callback=1",
      handler: ["passkey_fido2_auth", null],
      code_challenge: "trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c",
      code_challenge_method: "S256",
    },
  );
});

test("omits response_type because authorization-code is the Core default", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&response_type=code&state=oauth-state",
    "https://ha.example",
  );
  const request = helpers.buildLoginFlowRequest(context, "passkey_fido2_auth");

  assert.equal(request.response_type, undefined);
  assert.equal(request.handler[0], "passkey_fido2_auth");
});

test("rejects malformed or unsupported PKCE parameters instead of downgrading", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&state=oauth-state&code_challenge=short&code_challenge_method=S256",
    "https://ha.example",
  );

  assert.throws(
    () => helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
    /invalid_pkce_parameters/,
  );
});

test("requires OAuth state whenever PKCE is enabled", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&code_challenge=trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c&code_challenge_method=S256",
    "https://ha.example",
  );

  assert.throws(
    () => helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
    /oauth_state_missing/,
  );
});

test("rejects OAuth authorization URLs without state even when PKCE is absent", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&redirect_uri=https%3A%2F%2Fha.example%2F%3Fauth_callback%3D1",
    "https://ha.example",
  );

  assert.throws(
    () => helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
    /oauth_state_missing/,
  );
});

test("rejects response types other than authorization code", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&response_type=token",
    "https://ha.example",
  );

  assert.throws(
    () => helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
    /unsupported_response_type/,
  );
});

test("does not add empty OAuth fields to a standalone login flow", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext("", "https://ha.example");
  const request = helpers.buildLoginFlowRequest(
    context,
    "passkey_fido2_auth",
  );

  assert.deepEqual(JSON.parse(JSON.stringify(request)), {
    client_id: "https://ha.example/",
    redirect_uri: "https://ha.example/?auth_callback=1",
    handler: ["passkey_fido2_auth", null],
  });
});

test("honors an explicit request not to store a token", () => {
  const context = loadHelpers().getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&storeToken=false",
    "https://ha.example",
  );

  assert.equal(context.storeToken, false);
});

test("returns to the original callback with its query and auth data intact", () => {
  const callback = loadHelpers().buildCallbackUrl(
    "https://ha.example/?auth_callback=1&source=mobile",
    "auth-code+/=",
    "original-state+/=",
    true,
  );
  const target = new URL(callback);

  assert.equal(target.origin, "https://ha.example");
  assert.equal(target.searchParams.get("auth_callback"), "1");
  assert.equal(target.searchParams.get("source"), "mobile");
  assert.equal(target.searchParams.get("code"), "auth-code+/=");
  assert.equal(target.searchParams.get("state"), "original-state+/=");
  assert.equal(target.searchParams.get("storeToken"), "true");
});

test("does not retain a stale storeToken flag for opt-out callbacks", () => {
  const callback = loadHelpers().buildCallbackUrl(
    "https://ha.example/?auth_callback=1&storeToken=true",
    "auth-code",
    null,
    false,
  );

  assert.equal(new URL(callback).searchParams.has("storeToken"), false);
});

test("uses preloaded options immediately, preserves state, and cleans up failures", async () => {
  const button = {
    disabled: false,
    addEventListener(_type, handler) {
      this.click = handler;
    },
  };
  const status = { textContent: "" };
  const error = { hidden: true, textContent: "" };
  const redirect = { url: null };
  const calls = [];
  let resolveFlow;
  let resolveOptions;
  let rejectOptions;
  let flowCount = 0;
  const deletedFlowIds = [];
  const messages = {
    en: {
      login_starting: "Preparing passkey sign-in…",
      login_touch: "Follow the device prompt.",
      login_submitting: "Checking your passkey…",
      login_error: "Passkey sign-in failed.",
    },
  };
  const context = {
    window: {
      isSecureContext: true,
      PublicKeyCredential: function PublicKeyCredential() {},
      location: {
        search:
          "?response_type=code&client_id=https%3A%2F%2Fha.example%2F&redirect_uri=https%3A%2F%2Fha.example%2F%3Fauth_callback%3D1&state=oauth-state&code_challenge=trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c&code_challenge_method=S256",
        origin: "https://ha.example",
        replace(url) {
          redirect.url = url;
        },
      },
    },
    document: {
      getElementById(id) {
        return {
          "passkey-login": button,
          "login-status": status,
          "login-error": error,
        }[id];
      },
      documentElement: { lang: "" },
      querySelectorAll() {
        return [];
      },
    },
    navigator: {
      language: "en",
      credentials: {
        async get({ publicKey }) {
          assert.ok(publicKey.challenge instanceof ArrayBuffer);
          assert.equal(Object.hasOwn(publicKey, "allowCredentials"), false);
          const bytes = (value) => new Uint8Array(value).buffer;
          return {
            id: "credential-id",
            rawId: bytes([1, 2, 3]),
            type: "public-key",
            response: {
              clientDataJSON: bytes([1]),
              authenticatorData: bytes([2]),
              signature: bytes([3]),
              userHandle: null,
            },
          };
        },
      },
    },
    URL,
    URLSearchParams,
    Uint8Array,
    ArrayBuffer,
    atob,
    btoa,
    encodeURIComponent,
    fetch(url, init) {
      calls.push({ url, init });
      if (url.endsWith("passkey-panel-translations.json")) {
        return Promise.resolve({ ok: true, json: async () => messages });
      }
      if (url === "/.well-known/oauth-authorization-server") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ code_challenge_methods_supported: ["S256"] }),
        });
      }
      if (url === "/auth/login_flow") {
        return new Promise((resolve) => {
          const flowId = `flow-${++flowCount}`;
          resolveFlow = () => resolve({
            ok: true,
            json: async () => ({ flow_id: flowId }),
          });
        });
      }
      if (url === "/api/passkey_fido2_auth/login/options") {
        return new Promise((resolve, reject) => {
          resolveOptions = () => resolve({
            ok: true,
            json: async () => ({
              challenge_id: "challenge-1",
              publicKey: { challenge: "AQID" },
            }),
          });
          rejectOptions = reject;
        });
      }
      if (url === "/auth/login_flow/flow-1") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ type: "create_entry", result: "issued-code" }),
        });
      }
      if (init.method === "DELETE" && url.startsWith("/auth/login_flow/")) {
        deletedFlowIds.push(url);
        return Promise.resolve({ ok: true });
      }
      throw new Error(`Unexpected request: ${url}`);
    },
  };
  vm.runInNewContext(frontendScript, context);
  vm.runInNewContext(loginPageScript, context);
  await new Promise((resolve) => setTimeout(resolve, 0));

  resolveOptions();
  await context.window.haPasskeyAuth.preloadPasskeyLoginOptions();

  const signIn = button.click();
  assert.equal(status.textContent, "Follow the device prompt.");
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(
    calls
      .filter((call) => ["/auth/login_flow", "/api/passkey_fido2_auth/login/options"].includes(call.url))
      .map((call) => call.url),
    ["/api/passkey_fido2_auth/login/options", "/auth/login_flow"],
  );

  resolveFlow();
  await signIn;

  const callback = new URL(redirect.url);
  assert.equal(callback.searchParams.get("code"), "issued-code");
  assert.equal(callback.searchParams.get("state"), "oauth-state");

  button.disabled = false;
  const failedSignIn = button.click();
  await new Promise((resolve) => setTimeout(resolve, 0));
  rejectOptions(new Error("request_timeout"));
  await failedSignIn;
  assert.equal(error.hidden, false);
  assert.equal(button.disabled, false);

  resolveFlow();
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.deepEqual(deletedFlowIds, ["/auth/login_flow/flow-2"]);
});

test("blocks the standard login flow when Home Assistant cannot enforce S256 PKCE", async () => {
  const button = {
    disabled: false,
    addEventListener(_type, handler) {
      this.click = handler;
    },
  };
  const error = { hidden: true, textContent: "" };
  const calls = [];
  const messages = {
    en: {
      login_pkce_required: "Update Home Assistant Core to use secure passkey sign-in.",
    },
  };
  const context = {
    window: {
      location: {
        search: `?code_challenge=${"A".repeat(43)}&code_challenge_method=S256`,
        origin: "https://ha.example",
      },
      haPasskeyAuth: {
        getAuthorizationContext() {
          return {
            codeChallenge: "A".repeat(43),
            codeChallengeMethod: "S256",
          };
        },
      },
    },
    document: {
      getElementById(id) {
        return { "passkey-login": button, "login-status": { textContent: "" }, "login-error": error }[id];
      },
      documentElement: { lang: "" },
      querySelectorAll() {
        return [];
      },
    },
    navigator: { language: "en" },
    URL,
    URLSearchParams,
    fetch(url) {
      calls.push(url);
      if (url.endsWith("passkey-panel-translations.json")) {
        return Promise.resolve({ ok: true, json: async () => messages });
      }
      if (url === "/.well-known/oauth-authorization-server") {
        return Promise.resolve({ ok: true, json: async () => ({}) });
      }
      throw new Error(`Unexpected request: ${url}`);
    },
  };

  vm.runInNewContext(loginPageScript, context);
  await new Promise((resolve) => setTimeout(resolve, 10));

  assert.equal(button.disabled, true);
  assert.equal(error.hidden, false);
  assert.equal(error.textContent, messages.en.login_pkce_required);
  assert.ok(calls.includes("/.well-known/oauth-authorization-server"));
  assert.equal(calls.some((url) => url === "/auth/login_flow"), false);
  assert.equal(calls.some((url) => url === "/api/passkey_fido2_auth/login/options"), false);
});
