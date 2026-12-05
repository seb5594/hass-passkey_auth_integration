"""Tests for the route-local Core authorize script compatibility hook."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from aiohttp import web

from custom_components.passkey_fido2_auth import (
    _async_patch_authorize_route,
    _inject_authorize_script,
    _restore_authorize_route,
)


def test_authorize_script_is_injected_once_before_body_close() -> None:
    document = "<html><body>Login</body></html>"
    helper_url = "/passkey_fido2_auth_static/passkey-auth-login.js"
    bridge_url = "/passkey_fido2_auth_static/passkey-auth-redirect.js"

    patched = _inject_authorize_script(document, helper_url, bridge_url)

    assert patched.count(helper_url) == 1
    assert patched.count(bridge_url) == 1
    assert patched.index(helper_url) < patched.index(bridge_url)
    assert patched.index(bridge_url) < patched.lower().index("</body>")
    assert _inject_authorize_script(patched, helper_url, bridge_url) == patched


def test_authorize_script_leaves_unexpected_documents_untouched() -> None:
    document = "<html><p>No body tag</p></html>"

    assert _inject_authorize_script(document, "/helper.js", "/bridge.js") == document


def test_route_patch_caches_file_and_restores_original_handler(tmp_path) -> None:
    authorize_file = tmp_path / "authorize.html"
    authorize_file.write_text("<html><body>Core login</body></html>", encoding="utf-8")
    reads = 0

    class FakeHass:
        data: dict[str, object] = {}

        async def async_add_executor_job(self, function, *args):
            nonlocal reads
            reads += 1
            return await asyncio.to_thread(function, *args)

    async def original(request):
        return web.FileResponse(
            authorize_file,
            headers={
                "Content-Disposition": 'attachment; filename="authorize"',
                "Content-Type": "application/octet-stream",
            },
        )

    async def run_test() -> None:
        app = web.Application()
        app.router.add_get("/auth/authorize", original)
        router = app.router
        route = next(
            route
            for resource in router._resources
            if resource.canonical == "/auth/authorize"
            for route in resource
            if route.method == "GET"
        )
        hass = FakeHass()

        installed = await _async_patch_authorize_route(
            hass,
            router,
            "/passkey_fido2_auth_static/passkey-auth-login.js",
            "/passkey_fido2_auth_static/passkey-auth-redirect.js",
        )
        assert installed is True
        assert route._handler is not original

        first = await route._handler(SimpleNamespace(method="GET"))
        second = await route._handler(SimpleNamespace(method="GET"))

        assert first.status == 200
        assert second.status == 200
        assert first.content_type == "text/html"
        assert first.charset == "utf-8"
        assert "Content-Disposition" not in first.headers
        assert b"passkey-auth-login.js" in first.body
        assert b"passkey-auth-redirect.js" in first.body
        assert first.body.count(b"data-passkey-fido2-auth-bridge") == 1
        assert second.body.count(b"data-passkey-fido2-auth-bridge") == 1
        assert reads == 1

        _restore_authorize_route(hass)
        assert route._handler is original

    asyncio.run(run_test())


def test_route_patch_skips_when_core_route_api_is_missing() -> None:
    class FakeHass:
        data: dict[str, object] = {}

    async def run_test() -> None:
        assert await _async_patch_authorize_route(
            FakeHass(), SimpleNamespace(), "/helper.js", "/bridge.js"
        ) is False

    asyncio.run(run_test())
