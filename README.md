# Python URL Shortener (ShortPulse)

A zero-dependency, self-hosted Python URL shortener featuring production-grade redirect architecture, real-time click analytics, password-protected links, expiration & click limits, and scannable SVG QR codes.

## Architecture & Features

- **Cryptographic Base62 Short Codes**: Non-sequential 7-character Base62 slugs via `secrets.choice`, plus optional **custom aliases** (e.g., `/portfolio`).
- **In-Memory LRU Redirect Cache**: Thread-safe LRU cache sits in front of SQLite for fast `GET /<code>` lookups, with automatic invalidation on updates/deletes.
- **Accurate Click Tracking (`HTTP 302`)**: Uses `302 Found` + `Cache-Control: no-store` so browsers never bypass click tracking.
- **Asynchronous Click Logging**: Background worker queue logs click events (privacy-hashed IP, referrer domain, browser, device type, timestamp) without blocking redirect responses.
- **Security & Controls**:
  - Strict `http://` / `https://` validation (blocks `javascript:` and `data:` schemes).
  - Optional **expiration date/time** and **max-clicks limit**.
  - Optional **PBKDF2-SHA256 password-protected links** with a clean unlock page (`/unlock/<code>`).
  - Pause/resume and delete controls.
- **Pure-Python SVG QR Codes**: Built-in ISO/IEC 18004 QR code encoder (Reed-Solomon GF(256)) serving crisp downloadable SVG QR codes at `/qr/<code>.svg`.

## Quick Start

Requires **Python 3.10+** (no third-party packages required).

```bash
git clone https://github.com/kolawolebrain9-pixel/python-url-shortener.git
cd python-url-shortener
python3 app.py
```

Opens at `http://127.0.0.1:8003`. For production deployment under a custom domain:

```bash
python3 app.py --host 0.0.0.0 --port 8080 --base-url https://sho.rt --no-browser
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
