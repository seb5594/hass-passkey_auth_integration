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

function loadHelpers() {
  const window = {};
  vm.runInNewContext(frontendScript, { window, URLSearchParams, URL });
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
  assert.equal(context.storeToken, true);
  assert.equal(context.codeChallenge, undefined);
});

test("forwards the original OAuth client and PKCE values to Home Assistant", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&redirect_uri=https%3A%2F%2Fha.example%2F%3Fauth_callback%3D1&response_type=code&code_challenge=trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c&code_challenge_method=S256",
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
    "?client_id=https%3A%2F%2Fha.example%2F&response_type=code",
    "https://ha.example",
  );
  const request = helpers.buildLoginFlowRequest(context, "passkey_fido2_auth");

  assert.equal(request.response_type, undefined);
  assert.equal(request.handler[0], "passkey_fido2_auth");
});

test("rejects malformed or unsupported PKCE parameters instead of downgrading", () => {
  const helpers = loadHelpers();
  const context = helpers.getAuthorizationContext(
    "?client_id=https%3A%2F%2Fha.example%2F&code_challenge=short&code_challenge_method=S256",
    "https://ha.example",
  );

  assert.throws(
    () => helpers.buildLoginFlowRequest(context, "passkey_fido2_auth"),
    /invalid_pkce_parameters/,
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
