# Linkmark — Branded URL Shortener, UTM Builder & QR Studio

A FastAPI + SQLite URL shortener featuring a Cobalt & White SaaS Studio UI, live UTM campaign builder, ISO/IEC 18004 QR code customization (`segno` SVG & PNG), PBKDF2 password-protected links, click/date expiration limits, and real-time click telemetry.

## Features

- **Link Composer & Title Fetcher**: Create custom branded aliases (`/launch-2026`) or Base62 short codes, fetch destination HTML `<title>` metadata via `POST /api/preview-url`, and prevent invalid schemes (`javascript:`, `data:`) or reserved paths.
- **Live UTM Campaign Builder**: Append `utm_source`, `utm_medium`, and `utm_campaign` query parameters cleanly with live destination preview.
- **ISO QR Studio (`segno`)**: Generate scannable vector SVG and crisp PNG QR codes (`GET /qr/{code}.svg`, `GET /qr/{code}.png`) with customizable foreground swatches and hex picker.
- **Access & Lifecycle Controls**: Pause/resume routes on demand, enforce `max_clicks` caps and ISO expiration timestamps (`HTTP 410`), and gate sensitive destinations behind salted PBKDF2-HMAC-SHA256 passphrases (`/unlock/{code}`).
- **Telemetry & Fast Redirects**: In-memory thread-safe `RedirectLRUCache` paired with background SQLite click logging, 14-day interactive SVG timeline charts, and referrer/browser/device breakdowns.
- **FastAPI OpenAPI Docs**: Full Pydantic v2 schemas and interactive Swagger UI at `/docs`.

## Setup & Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

By default, Linkmark launches at `http://127.0.0.1:8003` (API docs at `http://127.0.0.1:8003/docs`).

## Tests

```bash
.venv/bin/pytest -v
```
