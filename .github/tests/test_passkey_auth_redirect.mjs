import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import test from "node:test";

const source = readFileSync(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-redirect.js",
    import.meta.url,
  ),
  "utf8",
);

function loadBridge(path, href) {
  const listeners = new Map();
  const location = {
    pathname: path,
    href,
    assigned: null,
    assign(url) {
      this.assigned = url;
    },
  };
  const window = {
    location,
    document: {
      addEventListener(name, callback, capture) {
        listeners.set(name, { callback, capture });
      },
    },
  };

  vm.runInNewContext(source, { window, URL });
  return { window, location, listeners };
}

test("redirects the passkey provider and preserves OAuth state and PKCE", () => {
  const query =
    "client_id=https%3A%2F%2Fha.example%2F&redirect_uri=https%3A%2F%2Fha.example%2F%3Fauth_callback%3D1&response_type=code&state=encoded-state&code_challenge=trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c&code_challenge_method=S256";
  const { location, listeners } = loadBridge(
    "/auth/authorize",
    `https://ha.example/auth/authorize?${query}#remember-me`,
  );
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

  listeners.get("pick-auth-provider").callback(event);

  const target = new URL(location.assigned);
  assert.equal(target.pathname, "/auth/passkey_fido2_auth");
  assert.equal(target.search, `?${query}`);
  assert.equal(target.hash, "#remember-me");
  assert.equal(event.prevented, true);
  assert.equal(event.stopped, true);
  assert.equal(listeners.get("pick-auth-provider").capture, true);
});

test("ignores other authentication providers", () => {
  const { location, listeners } = loadBridge(
    "/auth/authorize",
    "https://ha.example/auth/authorize?state=keep-me",
  );

  listeners.get("pick-auth-provider").callback({
    detail: { type: "homeassistant" },
  });

  assert.equal(location.assigned, null);
});

test("does not register outside the standard authorize route", () => {
  const { listeners } = loadBridge(
    "/auth/passkey_fido2_auth",
    "https://ha.example/auth/passkey_fido2_auth",
  );

  assert.equal(listeners.has("pick-auth-provider"), false);
});

test("does not install the same bridge twice", () => {
  const { window, listeners } = loadBridge(
    "/auth/authorize",
    "https://ha.example/auth/authorize",
  );
  vm.runInNewContext(source, { window, URL });

  assert.equal(listeners.size, 1);
});
