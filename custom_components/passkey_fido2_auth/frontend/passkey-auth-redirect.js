/* Route the native Home Assistant provider choice to the WebAuthn login page. */
(function () {
  const DOMAIN = "passkey_fido2_auth";
  const currentPath = window.location.pathname.replace(/\/+$/, "");
  const loginPath = currentPath.replace(
    /\/auth\/authorize$/,
    `/auth/${DOMAIN}`,
  );

  if (
    loginPath === currentPath ||
    window.__haPasskeyAuthRedirectLoaded ||
    !window.document?.addEventListener
  ) {
    return;
  }

  window.__haPasskeyAuthRedirectLoaded = true;
  window.document.addEventListener(
    "pick-auth-provider",
    (event) => {
      if (event.detail?.type !== DOMAIN) return;

      // Home Assistant emits this composed event when a user selects a provider.
      // Stop Core from starting the text-form login flow; the dedicated page
      // drives navigator.credentials.get() and preserves the OAuth/PKCE query.
      event.preventDefault();
      event.stopImmediatePropagation();

      const target = new URL(window.location.href);
      target.pathname = loginPath;
      window.location.assign(target.toString());
    },
    true,
  );
})();
