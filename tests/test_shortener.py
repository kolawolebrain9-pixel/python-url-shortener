"""Unit and HTTP integration tests for python-url-shortener."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

from shortener_app.qrcode_svg import encode_qr_matrix, render_qr_svg
from shortener_app.server import create_server


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TestURLShortener(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.server = create_server(
            "127.0.0.1",
            0,
            db_path=Path(self.tmp.name) / "short.db",
            async_clicks=True,
        )
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.no_redirect = build_opener(_NoRedirectHandler())

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _api(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(
            f"{self.base}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _no_redirect_fetch(
        self, path: str, method: str = "GET", data: bytes | None = None, headers: dict | None = None
    ) -> tuple[int, dict[str, str], str]:
        req = Request(f"{self.base}{path}", data=data, method=method, headers=headers or {})
        try:
            with self.no_redirect.open(req) as resp:
                return resp.status, dict(resp.headers), resp.read().decode("utf-8")
        except HTTPError as err:
            body = err.read().decode("utf-8")
            hdrs = dict(err.headers)
            code = err.code
            err.close()
            return code, hdrs, body

    def test_qr_encoder_and_svg(self) -> None:
        matrix = encode_qr_matrix("https://example.com/abc1234")
        self.assertEqual(len(matrix), len(matrix[0]))
        self.assertGreaterEqual(len(matrix), 21)
        svg = render_qr_svg("https://example.com/abc1234")
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("</svg>", svg)

    def test_create_redirect_cache_and_analytics(self) -> None:
        # Block unsafe javascript: URL
        with self.assertRaises(HTTPError) as ctx:
            self._api("POST", "/api/links", {"target_url": "javascript:alert(1)"})
        self.assertEqual(ctx.exception.code, 400)
        ctx.exception.close()

        # Create custom alias link
        status, link = self._api(
            "POST",
            "/api/links",
            {
                "target_url": "https://github.com/kolawolebrain9-pixel",
                "custom_alias": "my-github",
                "title": "GitHub Profile",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(link["code"], "my-github")

        # Hit redirect twice -> verify HTTP 302 and LRU cache hit
        for _ in range(2):
            code, hdrs, _ = self._no_redirect_fetch(
                "/my-github",
                headers={
                    "Referer": "https://news.ycombinator.com/item?id=1",
                    "User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/120.0 Safari/537.36",
                },
            )
            self.assertEqual(code, 302)
            self.assertEqual(hdrs.get("Location"), "https://github.com/kolawolebrain9-pixel")

        status, stats = self._api("GET", "/api/stats")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(stats["cache"]["hits"], 1)
        self.assertEqual(stats["total_clicks"], 2)

        status, analytics = self._api("GET", "/api/links/my-github/analytics")
        self.assertEqual(status, 200)
        self.assertEqual(analytics["link"]["clicks"], 2)
        self.assertEqual(analytics["referrers"][0]["label"], "news.ycombinator.com")
        self.assertEqual(analytics["browsers"][0]["label"], "Chrome")
        self.assertEqual(analytics["devices"][0]["label"], "Mobile")

        # QR endpoint returns SVG
        with urlopen(f"{self.base}/qr/my-github.svg") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("<svg", resp.read().decode("utf-8"))

    def test_password_max_clicks_and_expiration(self) -> None:
        # Password protected + max 1 click
        _, link = self._api(
            "POST",
            "/api/links",
            {
                "target_url": "https://example.com/secret",
                "custom_alias": "vault-link",
                "password": "correct-horse-battery",
                "max_clicks": 1,
            },
        )
        # Visiting short code redirects to /unlock/vault-link
        code, hdrs, _ = self._no_redirect_fetch("/vault-link")
        self.assertEqual(code, 302)
        self.assertEqual(hdrs.get("Location"), "/unlock/vault-link")

        # Wrong password -> 401
        code, _, _ = self._no_redirect_fetch(
            "/unlock/vault-link",
            method="POST",
            data=urlencode({"password": "wrong"}).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(code, 401)

        # Correct password -> 302 to target
        code, hdrs, _ = self._no_redirect_fetch(
            "/unlock/vault-link",
            method="POST",
            data=urlencode({"password": "correct-horse-battery"}).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(code, 302)
        self.assertEqual(hdrs.get("Location"), "https://example.com/secret")

        # After flushing async clicks, 2nd attempt hits max_clicks -> 410 Gone
        self.server.store.flush_clicks()
        code, _, _ = self._no_redirect_fetch("/vault-link")
        self.assertEqual(code, 410)

        # Expired link -> 410 Gone
        past = (datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        self._api(
            "POST",
            "/api/links",
            {
                "target_url": "https://example.com/old",
                "custom_alias": "expired-link",
                "expires_at": past,
            },
        )
        code, _, _ = self._no_redirect_fetch("/expired-link")
        self.assertEqual(code, 410)


if __name__ == "__main__":
    unittest.main()
