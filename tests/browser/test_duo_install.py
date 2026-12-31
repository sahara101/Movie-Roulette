"""Install the actual root worker on an ephemeral, loopback-only origin."""
from threading import Thread

import pytest
from flask import Flask, render_template, send_from_directory
from werkzeug.serving import make_server

from duo_viewport import POSES, check_geometry, resize

expect = pytest.importorskip("playwright.sync_api").expect


def test_installed_worker_recovers_without_saving_library_or_api_data(browser, app):
    # Playwright's network emulation for service workers is Chromium-specific.
    if browser.browser_type.name != "chromium":
        pytest.skip("Offline service worker emulation requires Chromium")
    site = Flask("install", static_folder=app.static_folder, template_folder=app.template_folder)

    @site.get("/")
    @site.get("/library")
    def start():
        return ("<!doctype html><head>" + render_template("_pwa.html") +
                "</head><body><h1>Sample library</h1></body>", {"Cache-Control": "private, no-store"})

    @site.get("/service-worker.js")
    def worker():
        return send_from_directory(site.static_folder, "js/service-worker.js", max_age=0)

    @site.get("/api/movies")
    def library():
        return {"movies": ["Sample movie"]}

    with make_server("127.0.0.1", 0, site, threaded=True) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        context = browser.new_context(base_url=origin)
        try:
            page = context.new_page()
            page.add_init_script("Object.defineProperty(navigator, 'standalone', {value: true})")
            page.set_default_timeout(10000)
            page.goto("/")
            page.wait_for_function("() => !!navigator.serviceWorker.controller")
            page.goto("/library")
            assert page.evaluate("fetch('/api/movies').then(r => r.json())") == {"movies": ["Sample movie"]}
            keys = page.evaluate("""async () => {
                const keys = await caches.keys();
                const cache = await caches.open(keys.find(k => k.startsWith('movie-roulette-static-')));
                return (await cache.keys()).map(r => new URL(r.url).pathname);
            }""")
            assert all(key.startswith("/static/") for key in keys)
            assert {"/static/offline.html", "/static/js/duo.js", "/static/style/duo.css"} <= set(keys)
            context.set_offline(True)
            page.goto("/library?from=home")
            expect(page.get_by_role("heading")).to_have_text("Connection lost")
            assert page.evaluate("fetch('/api/movies').then(() => false, () => true)")
            for pose in POSES:
                resize(page, pose)
                check_geometry(page, "button", pose)
                if pose in POSES[5:9]:
                    expect(page.locator(".screen-status span")).to_have_text(["Movie Roulette", "Offline"])
                else:
                    expect(page.locator(".screen-status")).to_have_count(0)
            context.set_offline(False)
            page.get_by_role("button", name="Try again").click()
            expect(page.get_by_role("heading")).to_have_text("Sample library")
            expect(page.locator(".screen-status")).to_have_count(0)
        finally:
            context.close()
            server.shutdown()
            thread.join(timeout=3)
