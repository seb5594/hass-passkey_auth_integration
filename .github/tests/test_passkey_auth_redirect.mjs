import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { performance } from "node:perf_hooks";
import { gzipSync } from "node:zlib";
import vm from "node:vm";

const scriptUrl = new URL(
  "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-redirect.js",
  import.meta.url,
);
const script = await readFile(scriptUrl, "utf8");
const previousGlobalScript = await readFile(
  new URL(
    "../../custom_components/passkey_fido2_auth/frontend/passkey-auth-login.js",
    import.meta.url,
  ),
  "utf8",
);

function loadBridge(pathname, href = `https://ha.example${pathname}`) {
  const listeners = new Map();
  const location = {
    pathname,
    href,
    assigned: null,
    assign(value) {
      this.assigned = value;
    },
  };
  const document = {
    addEventListener(type, handler, capture) {
      listeners.set(type, { handler, capture });
    },
  };
  const window = { location, document };
  vm.runInNewContext(script, { window, URL });
  return { window, location, listeners };
}

test("the native passkey provider opens the dedicated page with OAuth and PKCE intact", () => {
  const query = new URLSearchParams({
    response_type: "code",
    redirect_uri: "https://ha.example/?auth_callback=1&source=mobile",
    client_id: "https://ha.example/",
    state: "state+/=with-special-chars",
    code_challenge: "trNLd_Z5BU1TVa_g2Uh-QqVHVFcuHDCOme7Hf9jnD7c",
    code_challenge_method: "S256",
  });
  const bridge = loadBridge("/auth/authorize", `https://ha.example/auth/authorize?${query}#remember-me`);
  const event = {
    detail: { type: "passkey_fido2_auth", id: null },
    prevented: false,
    stopped: false,
    preventDefault() {
      this.prevented = true;
    },
    stopImmediatePropagation() {
      this.stopped = true;
    },
  };

  const listener = bridge.listeners.get("pick-auth-provider");
  assert.ok(listener);
  assert.equal(listener.capture, true);
  listener.handler(event);

  assert.equal(event.prevented, true);
  assert.equal(event.stopped, true);
  const target = new URL(bridge.location.assigned);
  assert.equal(target.pathname, "/auth/passkey_fido2_auth");
  assert.equal(target.hash, "#remember-me");
  for (const [key, value] of query) assert.equal(target.searchParams.get(key), value);
});

test("other authentication providers stay on Home Assistant's native flow", () => {
  const bridge = loadBridge("/auth/authorize", "https://ha.example/auth/authorize?state=oauth-state");
  const event = {
    detail: { type: "homeassistant", id: null },
    preventDefault() {
      throw new Error("must not prevent the password provider");
    },
    stopImmediatePropagation() {
      throw new Error("must not stop the password provider");
    },
  };

  bridge.listeners.get("pick-auth-provider").handler(event);
  assert.equal(bridge.location.assigned, null);
});

test("the bridge only listens on the standard authorize route", () => {
  const bridge = loadBridge("/lovelace/overview");
  assert.equal(bridge.listeners.size, 0);
});

test("the provider redirect remains a small, fast global frontend script", (t) => {
  const sourceBytes = Buffer.byteLength(script);
  const baselineBytes = Buffer.byteLength(previousGlobalScript);
  const gzipBytes = gzipSync(script).length;
  const baselineGzipBytes = gzipSync(previousGlobalScript).length;
  const measure = (source) => {
    const listeners = new Map();
    const window = {
      location: { pathname: "/auth/authorize", href: "https://ha.example/auth/authorize" },
      document: { addEventListener: (type, handler) => listeners.set(type, handler) },
    };
    const context = vm.createContext({ window, URL, URLSearchParams, atob, btoa });
    const compiled = new vm.Script(source);
    const samples = [];
    for (let index = 0; index < 1200; index++) {
      delete window.__haPasskeyAuthLoaded;
      delete window.__haPasskeyAuthRedirectLoaded;
      const started = performance.now();
      compiled.runInContext(context);
      samples.push(performance.now() - started);
    }
    samples.sort((left, right) => left - right);
    return {
      p50: samples[600],
      p95: samples[Math.floor(samples.length * 0.95)],
    };
  };
  const before = measure(previousGlobalScript);
  const after = measure(script);
  t.diagnostic(
    `global script before/after: ${baselineBytes}/${sourceBytes} bytes (${baselineGzipBytes}/${gzipBytes} gzip); ` +
      `V8 execution p50 ${before.p50.toFixed(4)}/${after.p50.toFixed(4)}ms, ` +
      `p95 ${before.p95.toFixed(4)}/${after.p95.toFixed(4)}ms over 1,200 runs each`,
  );
  assert.ok(sourceBytes <= 1500, `global bridge is ${sourceBytes} bytes (limit: 1500)`);
  assert.ok(sourceBytes < baselineBytes * 0.2, "global script must be at least 80% smaller");
  assert.ok(gzipBytes < baselineGzipBytes * 0.3, "compressed global script must be at least 70% smaller");
  assert.ok(after.p95 < 5, `global bridge p95 is ${after.p95.toFixed(4)}ms (limit: 5ms)`);
});
