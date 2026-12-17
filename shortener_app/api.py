"""FastAPI backend for Linkmark URL Shortener & Branded Redirect Engine."""

from __future__ import annotations

from contextlib import asynccontextmanager
import html
import os
from pathlib import Path
import re
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
import httpx

from .qr import render_qr_png, render_qr_svg
from .schemas import LinkCreate, LinkUpdate, PreviewUrlRequest
from .storage import URLShortenerStore, validate_target_url, verify_password

STATIC_DIR = Path(__file__).resolve().parent / "static"
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def _unlock_page_html(code: str, title: str = "", error: str = "") -> str:
    safe_code = html.escape(code)
    safe_title = html.escape(title or f"Protected link /{code}")
    error_banner = (
        f'<div class="alert" role="alert">{html.escape(error)}</div>' if error else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Unlock /{safe_code} · Linkmark</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      padding: 1.5rem;
      background: #F7F8FA;
      color: #09090B;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }}
    .card {{
      width: min(420px, 100%);
      background: #FFFFFF;
      border: 1px solid #E4E4E7;
      border-radius: 14px;
      padding: 2rem;
      box-shadow: 0 12px 32px rgba(9, 9, 11, 0.06);
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      padding: 0.25rem 0.6rem;
      border-radius: 999px;
      background: #EFF6FF;
      color: #1D4ED8;
      font-size: 0.78rem;
      font-weight: 600;
      margin-bottom: 1rem;
    }}
    h1 {{
      margin: 0 0 0.4rem;
      font-size: 1.25rem;
      font-weight: 650;
      letter-spacing: -0.02em;
    }}
    p {{
      margin: 0 0 1.25rem;
      color: #52525B;
      font-size: 0.92rem;
      line-height: 1.5;
    }}
    label {{
      display: block;
      font-size: 0.82rem;
      font-weight: 600;
      margin-bottom: 0.4rem;
    }}
    input[type="password"] {{
      width: 100%;
      padding: 0.65rem 0.8rem;
      border-radius: 8px;
      border: 1px solid #E4E4E7;
      font-size: 0.95rem;
      outline: none;
      margin-bottom: 0.9rem;
    }}
    input[type="password"]:focus {{
      border-color: #1D4ED8;
      box-shadow: 0 0 0 3px rgba(29, 78, 216, 0.14);
    }}
    button {{
      width: 100%;
      border: none;
      border-radius: 8px;
      padding: 0.72rem 1rem;
      background: #1D4ED8;
      color: #FFFFFF;
      font-weight: 600;
      font-size: 0.92rem;
      cursor: pointer;
    }}
    button:hover {{ background: #1E40AF; }}
    .alert {{
      background: #FEF2F2;
      border: 1px solid #FECACA;
      color: #B91C1C;
      border-radius: 8px;
      padding: 0.65rem 0.8rem;
      font-size: 0.86rem;
      margin-bottom: 1rem;
    }}
    .code {{
      font-family: 'JetBrains Mono', ui-monospace, monospace;
      color: #09090B;
    }}
  </style>
</head>
<body>
  <main class="card">
    <span class="badge">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
        <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
      </svg>
      Protected Link
    </span>
    <h1>{safe_title}</h1>
    <p>Enter the passphrase to continue to <span class="code">/{safe_code}</span>.</p>
    {error_banner}
    <form method="post" action="/unlock/{safe_code}">
      <label for="password">Passphrase</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required autofocus />
      <button type="submit">Continue to Destination</button>
    </form>
  </main>
</body>
</html>"""


def _status_page_html(heading: str, message: str, status_code: int) -> HTMLResponse:
    return HTMLResponse(
        content=f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(heading)} · Linkmark</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      background: #F7F8FA;
      color: #09090B;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      padding: 1.5rem;
    }}
    .card {{
      width: min(440px, 100%);
      background: #FFFFFF;
      border: 1px solid #E4E4E7;
      border-radius: 14px;
      padding: 2rem;
    }}
    .code {{
      font-family: 'JetBrains Mono', monospace;
      color: #1D4ED8;
      font-weight: 600;
      font-size: 0.85rem;
    }}
    h1 {{ margin: 0.4rem 0 0.5rem; font-size: 1.3rem; }}
    p {{ margin: 0 0 1.2rem; color: #52525B; line-height: 1.5; }}
    a {{
      display: inline-block;
      color: #1D4ED8;
      text-decoration: none;
      font-weight: 600;
      font-size: 0.9rem;
    }}
  </style>
</head>
<body>
  <main class="card">
    <div class="code">HTTP {status_code}</div>
    <h1>{html.escape(heading)}</h1>
    <p>{html.escape(message)}</p>
    <a href="/">Open Linkmark Studio</a>
  </main>
</body>
</html>""",
        status_code=status_code,
    )


def _check_link_availability(link: dict[str, Any]) -> tuple[int, str] | None:
    if not link["active"]:
        return (410, "This short link has been paused by its owner.")
    if link["is_expired"]:
        return (410, "This short link has expired.")
    if link["limit_reached"]:
        return (410, "This short link has reached its maximum click limit.")
    return None


def _short_url_for(request: Request, code: str) -> str:
    base = str(request.base_url).rstrip("/")
    return f"{base}/{code}"


def create_app(
    db_path: str | Path | None = None,
    *,
    async_clicks: bool = True,
) -> FastAPI:
    resolved_db = Path(
        db_path or os.environ.get("LINKMARK_DB", "data/shortener.db")
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store = URLShortenerStore(db_path=resolved_db, async_clicks=async_clicks)
        app.state.store = store
        try:
            yield
        finally:
            store.close()

    app = FastAPI(
        title="Linkmark URL Shortener API",
        version="2.0.0",
        description="Fast branded short links, UTM builder, ISO QR codes, and click telemetry.",
        lifespan=lifespan,
    )

    def get_store(request: Request) -> URLShortenerStore:
        return request.app.state.store

    # ── Static Frontend Routes (registered before catch-all /{code}) ────────

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/styles.css", include_in_schema=False)
    def serve_css() -> FileResponse:
        return FileResponse(STATIC_DIR / "styles.css", media_type="text/css")

    @app.get("/app.js", include_in_schema=False)
    def serve_js() -> FileResponse:
        return FileResponse(STATIC_DIR / "app.js", media_type="application/javascript")

    @app.get("/favicon.ico", include_in_schema=False)
    def serve_favicon() -> Response:
        return Response(status_code=204)

    # ── API Routes ──────────────────────────────────────────────────────────

    @app.get("/api/health")
    def health(request: Request) -> dict[str, Any]:
        store = get_store(request)
        return {"status": "ok", "cache_size": len(store.cache._data)}

    @app.get("/api/stats")
    def get_stats(request: Request) -> dict[str, Any]:
        return get_store(request).get_overview_stats()

    @app.get("/api/links")
    def list_links(
        request: Request,
        q: str | None = Query(None, description="Search alias, title, or destination URL"),
    ) -> dict[str, Any]:
        store = get_store(request)
        links = store.list_links(search=q)
        for item in links:
            item["short_url"] = _short_url_for(request, item["code"])
        return {"links": links}

    @app.post("/api/links", status_code=201)
    def create_link(payload: LinkCreate, request: Request) -> dict[str, Any]:
        store = get_store(request)
        try:
            link = store.create_link(payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        link["short_url"] = _short_url_for(request, link["code"])
        return link

    @app.patch("/api/links/{code}")
    def update_link(code: str, payload: LinkUpdate, request: Request) -> dict[str, Any]:
        store = get_store(request)
        updates = payload.model_dump(exclude_unset=True)
        try:
            link = store.update_link(code, updates)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not link:
            raise HTTPException(status_code=404, detail="Short link not found.")
        link["short_url"] = _short_url_for(request, link["code"])
        return link

    @app.delete("/api/links/{code}")
    def delete_link(code: str, request: Request) -> dict[str, Any]:
        store = get_store(request)
        if not store.delete_link(code):
            raise HTTPException(status_code=404, detail="Short link not found.")
        return {"deleted": True, "code": code}

    @app.get("/api/links/{code}/analytics")
    def get_analytics(code: str, request: Request) -> dict[str, Any]:
        store = get_store(request)
        store.flush_clicks()
        report = store.get_analytics(code)
        if not report:
            raise HTTPException(status_code=404, detail="Short link not found.")
        report["link"]["short_url"] = _short_url_for(request, code)
        return report

    @app.post("/api/preview-url")
    def preview_url(payload: PreviewUrlRequest) -> dict[str, str]:
        try:
            clean = validate_target_url(payload.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        title = ""
        try:
            with httpx.Client(timeout=3.5, follow_redirects=True) as client:
                resp = client.get(
                    clean,
                    headers={"User-Agent": "LinkmarkPreviewBot/2.0"},
                )
                content_type = resp.headers.get("content-type", "")
                if "html" in content_type.lower():
                    match = TITLE_RE.search(resp.text[:32768])
                    if match:
                        title = re.sub(r"\s+", " ", html.unescape(match.group(1))).strip()[:120]
        except Exception:
            title = ""

        return {"url": clean, "title": title}

    # ── QR Routes (segno) ───────────────────────────────────────────────────

    @app.get("/qr/{code}.svg")
    def qr_svg(
        code: str,
        request: Request,
        dark: str = Query("#09090B"),
        light: str = Query("#FFFFFF"),
        download: bool = Query(False),
    ) -> Response:
        store = get_store(request)
        if not store.resolve_code(code):
            raise HTTPException(status_code=404, detail="Short link not found.")
        svg_bytes = render_qr_svg(_short_url_for(request, code), dark=dark, light=light)
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{code}-qr.svg"'
        return Response(content=svg_bytes, media_type="image/svg+xml", headers=headers)

    @app.get("/qr/{code}.png")
    def qr_png(
        code: str,
        request: Request,
        dark: str = Query("#09090B"),
        light: str = Query("#FFFFFF"),
        download: bool = Query(False),
    ) -> Response:
        store = get_store(request)
        if not store.resolve_code(code):
            raise HTTPException(status_code=404, detail="Short link not found.")
        png_bytes = render_qr_png(_short_url_for(request, code), dark=dark, light=light)
        headers = {}
        if download:
            headers["Content-Disposition"] = f'attachment; filename="{code}-qr.png"'
        return Response(content=png_bytes, media_type="image/png", headers=headers)

    # ── Protected Link Gate & Catch-All Redirect ────────────────────────────

    @app.get("/unlock/{code}", response_class=HTMLResponse, include_in_schema=False)
    def unlock_form(code: str, request: Request) -> HTMLResponse:
        link = get_store(request).resolve_code(code)
        if not link:
            return _status_page_html("Short link not found", "This short code does not exist.", 404)
        blocked = _check_link_availability(link)
        if blocked:
            return _status_page_html("Link unavailable", blocked[1], blocked[0])
        return HTMLResponse(_unlock_page_html(code, title=link.get("title", "")))

    @app.post("/unlock/{code}", include_in_schema=False)
    def unlock_submit(
        code: str,
        request: Request,
        password: str = Form(""),
    ) -> Response:
        store = get_store(request)
        link = store.resolve_code(code)
        if not link:
            return _status_page_html("Short link not found", "This short code does not exist.", 404)
        blocked = _check_link_availability(link)
        if blocked:
            return _status_page_html("Link unavailable", blocked[1], blocked[0])

        pw_hash = link.get("password_hash") or ""
        if pw_hash and not verify_password(password, pw_hash):
            return HTMLResponse(
                _unlock_page_html(code, title=link.get("title", ""), error="Incorrect passphrase."),
                status_code=403,
            )

        client_ip = request.client.host if request.client else ""
        store.record_click(
            link,
            referrer=request.headers.get("referer", ""),
            user_agent=request.headers.get("user-agent", ""),
            client_ip=client_ip,
        )
        return RedirectResponse(url=link["target_url"], status_code=302)

    @app.get("/{code}", include_in_schema=False)
    def redirect_short_code(code: str, request: Request) -> Response:
        store = get_store(request)
        link = store.resolve_code(code)
        if not link:
            return _status_page_html("Short link not found", f"No link exists for /{code}.", 404)
        blocked = _check_link_availability(link)
        if blocked:
            return _status_page_html("Link unavailable", blocked[1], blocked[0])
        if link.get("password_protected"):
            return RedirectResponse(url=f"/unlock/{code}", status_code=302)

        client_ip = request.client.host if request.client else ""
        store.record_click(
            link,
            referrer=request.headers.get("referer", ""),
            user_agent=request.headers.get("user-agent", ""),
            client_ip=client_ip,
        )
        return RedirectResponse(url=link["target_url"], status_code=302)

    return app
