"""HTTP redirect server, password unlock page, SVG QR endpoint, and JSON REST API."""

from __future__ import annotations

import html
import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .qrcode_svg import render_qr_svg
from .storage import URLShortenerStore, verify_password

STATIC_DIR = Path(__file__).parent / "static"


def _unlock_page_html(code: str, error_msg: str = "") -> str:
    err_html = (
        f'<p style="color:#ef4444;margin-bottom:12px;font-size:0.9rem;">{html.escape(error_msg)}</p>'
        if error_msg
        else ""
    )
    safe_code = html.escape(code)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Unlock Link — ShortPulse</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc;
           display: grid; place-items: center; min-height: 100vh; margin: 0; padding: 16px; }}
    .box {{ background: #1e293b; border: 1px solid #334155; border-radius: 14px;
            padding: 28px; width: 100%; max-width: 380px; text-align: center; }}
    input {{ width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 8px;
             border: 1px solid #475569; background: #0f172a; color: #fff; margin-bottom: 12px; }}
    button {{ width: 100%; padding: 10px; border: none; border-radius: 8px;
              background: #6366f1; color: #fff; font-weight: 600; cursor: pointer; }}
    button:hover {{ background: #4f46e5; }}
  </style>
</head>
<body>
  <div class="box">
    <h2>🔒 Protected Short Link</h2>
    <p style="color:#94a3b8;font-size:0.9rem;">Enter the password to access <code>/{safe_code}</code></p>
    {err_html}
    <form method="POST" action="/unlock/{safe_code}">
      <input type="password" name="password" placeholder="Password" required autofocus />
      <button type="submit">Unlock &amp; Redirect</button>
    </form>
  </div>
</body>
</html>"""


def _status_page_html(title: str, message: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — ShortPulse</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc;
           display: grid; place-items: center; min-height: 100vh; margin: 0; }}
    .box {{ background: #1e293b; border: 1px solid #334155; border-radius: 14px;
            padding: 32px; max-width: 420px; text-align: center; }}
    a {{ color: #818cf8; text-decoration: none; font-weight: 600; }}
  </style>
</head>
<body>
  <div class="box">
    <h2>{html.escape(title)}</h2>
    <p style="color:#94a3b8;margin:10px 0 18px;">{html.escape(message)}</p>
    <a href="/">← Back to ShortPulse Dashboard</a>
  </div>
</body>
</html>"""


class ShortenerHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: URLShortenerStore,
        public_base_url: str | None = None,
    ) -> None:
        self.store = store
        self.public_base_url = public_base_url.rstrip("/") if public_base_url else None
        super().__init__(server_address, ShortenerRequestHandler)

    def server_close(self) -> None:
        self.store.close()
        super().server_close()


class ShortenerRequestHandler(BaseHTTPRequestHandler):
    server: ShortenerHTTPServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _base_url(self) -> str:
        if self.server.public_base_url:
            return self.server.public_base_url
        host = self.headers.get("Host") or f"127.0.0.1:{self.server.server_address[1]}"
        return f"http://{host}"

    def _send_bytes(
        self,
        body: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        self._send_bytes(
            json.dumps(payload).encode("utf-8"),
            "application/json; charset=utf-8",
            status=status,
        )

    def _send_html(self, body: str, status: int = HTTPStatus.OK) -> None:
        self._send_bytes(body.encode("utf-8"), "text/html; charset=utf-8", status=status)

    def _send_redirect(self, target_url: str) -> None:
        self.send_response(HTTPStatus.FOUND)  # HTTP 302 so browsers always report clicks
        self.send_header("Location", target_url)
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_body_bytes(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_body_bytes()
        if not raw:
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def _enrich_link(self, link: dict[str, Any]) -> dict[str, Any]:
        base = self._base_url()
        out = dict(link)
        out["short_url"] = f"{base}/{link['code']}"
        out["qr_url"] = f"/qr/{link['code']}.svg"
        return out

    def _serve_static(self, rel_path: str) -> bool:
        clean = "index.html" if rel_path in ("", "/") else rel_path.lstrip("/")
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            return False
        ctype, _ = mimetypes.guess_type(str(target))
        self._send_bytes(target.read_bytes(), ctype or "application/octet-stream")
        return True

    def _check_link_usable(self, link: dict[str, Any]) -> tuple[bool, int, str, str]:
        if not link["active"]:
            return False, HTTPStatus.GONE, "Link Paused", "This short link has been paused by its owner."
        if link["is_expired"]:
            return False, HTTPStatus.GONE, "Link Expired", "This short link has expired and is no longer available."
        if link["limit_reached"]:
            return False, HTTPStatus.GONE, "Click Limit Reached", "This short link has reached its maximum allowed clicks."
        return True, HTTPStatus.OK, "", ""

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        store = self.server.store

        # Dashboard & static assets
        if path in ("/", "/index.html", "/styles.css", "/app.js"):
            self._serve_static(path)
            return

        # REST API
        if path == "/api/links":
            search = query.get("search", [None])[0]
            links = [self._enrich_link(l) for l in store.list_links(search=search)]
            self._send_json({"links": links})
            return

        if path == "/api/stats":
            self._send_json(store.get_overview_stats())
            return

        m = re.fullmatch(r"/api/links/([A-Za-z0-9_-]+)/analytics", path)
        if m:
            analytics = store.get_analytics(m.group(1))
            if not analytics:
                self._send_json({"error": "Link not found"}, status=HTTPStatus.NOT_FOUND)
                return
            analytics["link"] = self._enrich_link(analytics["link"])
            self._send_json(analytics)
            return

        # SVG QR Code endpoint
        m = re.fullmatch(r"/qr/([A-Za-z0-9_-]+)\.svg", path)
        if m:
            link = store.resolve_code(m.group(1))
            if not link:
                self._send_json({"error": "Link not found"}, status=HTTPStatus.NOT_FOUND)
                return
            short_url = f"{self._base_url()}/{link['code']}"
            svg = render_qr_svg(short_url)
            self._send_bytes(
                svg.encode("utf-8"),
                "image/svg+xml; charset=utf-8",
                extra_headers={
                    "Content-Disposition": f'inline; filename="qr-{link["code"]}.svg"'
                },
            )
            return

        # Password unlock form
        m = re.fullmatch(r"/unlock/([A-Za-z0-9_-]+)", path)
        if m:
            link = store.resolve_code(m.group(1))
            if not link:
                self._send_html(
                    _status_page_html("Link Not Found", "This short link does not exist."),
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            self._send_html(_unlock_page_html(link["code"]))
            return

        # Short code redirect (`GET /<code>`)
        m = re.fullmatch(r"/([A-Za-z0-9_-]+)", path)
        if m:
            code = m.group(1)
            link = store.resolve_code(code)
            if not link:
                self._send_html(
                    _status_page_html("Link Not Found", f"No short link matches '/{code}'."),
                    status=HTTPStatus.NOT_FOUND,
                )
                return

            ok, status, title, msg = self._check_link_usable(link)
            if not ok:
                self._send_html(_status_page_html(title, msg), status=status)
                return

            if link["password_protected"]:
                self._send_redirect(f"/unlock/{code}")
                return

            store.record_click(
                link,
                referrer=self.headers.get("Referer", ""),
                user_agent=self.headers.get("User-Agent", ""),
                client_ip=self.client_address[0] if self.client_address else "",
            )
            self._send_redirect(link["target_url"])
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        store = self.server.store

        # Password unlock submission
        m = re.fullmatch(r"/unlock/([A-Za-z0-9_-]+)", path)
        if m:
            code = m.group(1)
            link = store.resolve_code(code)
            if not link:
                self._send_html(
                    _status_page_html("Link Not Found", "This short link does not exist."),
                    status=HTTPStatus.NOT_FOUND,
                )
                return
            ok, status, title, msg = self._check_link_usable(link)
            if not ok:
                self._send_html(_status_page_html(title, msg), status=status)
                return

            raw = self._read_body_bytes().decode("utf-8", errors="ignore")
            ctype = self.headers.get("Content-Type", "")
            if "application/json" in ctype:
                try:
                    pw = str(json.loads(raw).get("password", ""))
                except json.JSONDecodeError:
                    pw = ""
            else:
                pw = parse_qs(raw).get("password", [""])[0]

            if not link.get("password_hash") or not verify_password(pw, link["password_hash"]):
                self._send_html(
                    _unlock_page_html(code, "Incorrect password. Please try again."),
                    status=HTTPStatus.UNAUTHORIZED,
                )
                return

            store.record_click(
                link,
                referrer=self.headers.get("Referer", ""),
                user_agent=self.headers.get("User-Agent", ""),
                client_ip=self.client_address[0] if self.client_address else "",
            )
            self._send_redirect(link["target_url"])
            return

        # REST API: Create short link
        if path == "/api/links":
            try:
                body = self._read_json()
                link = store.create_link(body)
                self._send_json(self._enrich_link(link), status=HTTPStatus.CREATED)
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)

    def do_PATCH(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/links/([A-Za-z0-9_-]+)", path)
        if not m:
            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)
            return
        try:
            body = self._read_json()
            updated = self.server.store.update_link(m.group(1), body)
        except (ValueError, json.JSONDecodeError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        if not updated:
            self._send_json({"error": "Link not found"}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json(self._enrich_link(updated))

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/links/([A-Za-z0-9_-]+)", path)
        if not m:
            self._send_json({"error": "Endpoint not found"}, status=HTTPStatus.NOT_FOUND)
            return
        if not self.server.store.delete_link(m.group(1)):
            self._send_json({"error": "Link not found"}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json({"deleted": True})


def create_server(
    host: str = "127.0.0.1",
    port: int = 8003,
    db_path: str | Path = "data/shortener.db",
    public_base_url: str | None = None,
    async_clicks: bool = True,
) -> ShortenerHTTPServer:
    store = URLShortenerStore(db_path=db_path, async_clicks=async_clicks)
    return ShortenerHTTPServer((host, port), store=store, public_base_url=public_base_url)
