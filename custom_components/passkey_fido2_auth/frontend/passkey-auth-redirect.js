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

      // The dedicated page owns WebAuthn and OAuth/PKCE. Stop Core from opening
      // its generic text form and carry the complete authorization URL across.
      event.preventDefault();
      event.stopImmediatePropagation();

      const target = new URL(window.location.href);
      target.pathname = loginPath;
      window.location.assign(target.toString());
    },
    true,
  );
})();
