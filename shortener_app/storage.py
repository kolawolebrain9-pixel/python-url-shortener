"""SQLite storage, LRU redirect cache, PBKDF2 passwords, and async click analytics."""

from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime
import hashlib
import hmac
import queue
import re
import secrets
import sqlite3
import string
import threading
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

BASE62_ALPHABET = string.ascii_letters + string.digits
ALIAS_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
RESERVED_CODES = {
    "api",
    "static",
    "unlock",
    "qr",
    "health",
    "favicon.ico",
    "styles.css",
    "app.js",
    "index.html",
}


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def validate_target_url(url: str) -> str:
    clean = url.strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Target URL must start with http:// or https:// and include a valid domain.")
    if len(clean) > 2048:
        raise ValueError("Target URL exceeds maximum length of 2048 characters.")
    return clean


def apply_utm_params(
    url: str,
    utm_source: str = "",
    utm_medium: str = "",
    utm_campaign: str = "",
) -> str:
    """Validate target URL and append non-empty UTM campaign parameters."""
    clean = validate_target_url(url)
    utm_fields = {
        "utm_source": utm_source.strip(),
        "utm_medium": utm_medium.strip(),
        "utm_campaign": utm_campaign.strip(),
    }
    updates = {k: v for k, v in utm_fields.items() if v}
    if not updates:
        return clean

    parsed = urlparse(clean)
    existing_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    existing_params.update(updates)
    rebuilt = urlunparse(parsed._replace(query=urlencode(existing_params)))
    return validate_target_url(rebuilt)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def parse_user_agent(ua: str) -> tuple[str, str]:
    """Classify User-Agent into (browser, device_type)."""
    low = (ua or "").lower()
    if "bot" in low or "spider" in low or "crawl" in low or "curl" in low or "python" in low:
        device = "Bot / CLI"
    elif "mobile" in low or "iphone" in low or "android" in low:
        device = "Mobile"
    elif "ipad" in low or "tablet" in low:
        device = "Tablet"
    else:
        device = "Desktop"

    if "edg/" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "chrome/" in low and "safari/" in low:
        browser = "Chrome"
    elif "firefox/" in low:
        browser = "Firefox"
    elif "safari/" in low:
        browser = "Safari"
    elif "curl" in low:
        browser = "cURL"
    elif "python" in low:
        browser = "Python"
    else:
        browser = "Other"

    return browser, device


class RedirectLRUCache:
    """Thread-safe in-memory LRU cache for fast short-code redirect lookups."""

    def __init__(self, maxsize: int = 1024) -> None:
        self.maxsize = maxsize
        self._data: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, code: str) -> dict[str, Any] | None:
        with self._lock:
            val = self._data.get(code)
            if val is None:
                self.misses += 1
                return None
            self.hits += 1
            self._data.move_to_end(code)
            return dict(val)

    def put(self, code: str, link: dict[str, Any]) -> None:
        with self._lock:
            self._data[code] = dict(link)
            self._data.move_to_end(code)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def invalidate(self, code: str) -> None:
        with self._lock:
            self._data.pop(code, None)

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "size": len(self._data),
                "capacity": self.maxsize,
                "hits": self.hits,
                "misses": self.misses,
            }


class URLShortenerStore:
    """SQLite persistence + LRU redirect cache + async background click logger."""

    def __init__(
        self,
        db_path: str | Path = "data/shortener.db",
        cache_size: int = 1024,
        async_clicks: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache = RedirectLRUCache(maxsize=cache_size)
        self._async_clicks = async_clicks
        self._click_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._init_db()
        if async_clicks:
            self._worker = threading.Thread(target=self._click_worker, daemon=True)
            self._worker.start()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    target_url TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    clicks INTEGER NOT NULL DEFAULT 0,
                    max_clicks INTEGER,
                    expires_at TEXT,
                    password_hash TEXT,
                    created_at TEXT NOT NULL,
                    last_clicked_at TEXT
                );

                CREATE TABLE IF NOT EXISTS click_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    link_id INTEGER NOT NULL,
                    referrer TEXT NOT NULL DEFAULT 'Direct',
                    browser TEXT NOT NULL DEFAULT 'Other',
                    device TEXT NOT NULL DEFAULT 'Desktop',
                    ip_hash TEXT NOT NULL DEFAULT '',
                    clicked_at TEXT NOT NULL,
                    FOREIGN KEY (link_id) REFERENCES links(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_links_code ON links(code);
                CREATE INDEX IF NOT EXISTS idx_clicks_link_id ON click_events(link_id);
                """
            )

    def close(self) -> None:
        if self._worker and self._worker.is_alive():
            self._click_queue.put(None)
            self._worker.join(timeout=2)

    def flush_clicks(self) -> None:
        """Block until all queued async click events are persisted."""
        if self._async_clicks:
            self._click_queue.join()

    def _click_worker(self) -> None:
        while True:
            event = self._click_queue.get()
            try:
                if event is None:
                    return
                self._persist_click(event)
            except Exception:  # noqa: BLE001
                pass
            finally:
                self._click_queue.task_done()

    def _persist_click(self, event: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO click_events (link_id, referrer, browser, device, ip_hash, clicked_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event["link_id"],
                    event["referrer"],
                    event["browser"],
                    event["device"],
                    event["ip_hash"],
                    event["clicked_at"],
                ),
            )
            conn.execute(
                "UPDATE links SET clicks = clicks + 1, last_clicked_at = ? WHERE id = ?",
                (event["clicked_at"], event["link_id"]),
            )
        # Keep cached click counter roughly fresh or invalidate when max_clicks set
        if event.get("has_max_clicks"):
            self.cache.invalidate(event["code"])

    def _serialize_link(self, row: sqlite3.Row, include_hash: bool = False) -> dict[str, Any]:
        now = datetime.now()
        expires_at = row["expires_at"]
        is_expired = False
        if expires_at:
            try:
                is_expired = datetime.fromisoformat(expires_at) <= now
            except ValueError:
                pass
        max_clicks = row["max_clicks"]
        limit_reached = max_clicks is not None and row["clicks"] >= max_clicks

        data = {
            "id": row["id"],
            "code": row["code"],
            "target_url": row["target_url"],
            "title": row["title"],
            "active": bool(row["active"]),
            "clicks": row["clicks"],
            "max_clicks": max_clicks,
            "expires_at": expires_at,
            "is_expired": is_expired,
            "limit_reached": limit_reached,
            "password_protected": bool(row["password_hash"]),
            "created_at": row["created_at"],
            "last_clicked_at": row["last_clicked_at"],
        }
        if include_hash:
            data["password_hash"] = row["password_hash"]
        return data

    def _generate_unique_code(self, conn: sqlite3.Connection, length: int = 7) -> str:
        for _ in range(20):
            code = "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))
            if code.lower() in RESERVED_CODES:
                continue
            exists = conn.execute("SELECT 1 FROM links WHERE code = ?", (code,)).fetchone()
            if not exists:
                return code
        raise RuntimeError("Failed to generate a unique short code.")

    # ── CRUD ────────────────────────────────────────────────────────────────

    def create_link(self, data: dict[str, Any]) -> dict[str, Any]:
        target_url = apply_utm_params(
            str(data.get("target_url", "")),
            utm_source=str(data.get("utm_source") or ""),
            utm_medium=str(data.get("utm_medium") or ""),
            utm_campaign=str(data.get("utm_campaign") or ""),
        )
        title = str(data.get("title", "")).strip()[:120]
        custom_alias = str(data.get("custom_alias", "")).strip()

        if custom_alias:
            if not ALIAS_PATTERN.fullmatch(custom_alias):
                raise ValueError(
                    "Custom alias must be 3–40 characters (letters, numbers, hyphens, underscores)."
                )
            if custom_alias.lower() in RESERVED_CODES:
                raise ValueError(f"Alias '{custom_alias}' is reserved.")

        max_clicks_raw = data.get("max_clicks")
        max_clicks: int | None = None
        if max_clicks_raw not in (None, ""):
            max_clicks = int(max_clicks_raw)
            if max_clicks < 1:
                raise ValueError("Max clicks must be at least 1.")

        expires_at = str(data.get("expires_at") or "").strip() or None
        if expires_at:
            try:
                datetime.fromisoformat(expires_at)
            except ValueError as exc:
                raise ValueError("Invalid expiration date format.") from exc

        raw_pw = str(data.get("password") or "").strip()
        pw_hash = hash_password(raw_pw) if raw_pw else None
        now = _now_iso()

        with self._connect() as conn:
            code = custom_alias or self._generate_unique_code(conn)
            try:
                cur = conn.execute(
                    """
                    INSERT INTO links (
                        code, target_url, title, active, clicks, max_clicks,
                        expires_at, password_hash, created_at
                    ) VALUES (?, ?, ?, 1, 0, ?, ?, ?, ?)
                    """,
                    (code, target_url, title, max_clicks, expires_at, pw_hash, now),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Short code '{code}' is already in use.") from exc
            link_id = cur.lastrowid

        link = self.get_link_by_id(link_id)
        assert link is not None
        return link

    def list_links(self, search: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if search and search.strip():
                like = f"%{search.strip()}%"
                rows = conn.execute(
                    """
                    SELECT * FROM links
                    WHERE code LIKE ? OR target_url LIKE ? OR title LIKE ?
                    ORDER BY id DESC
                    """,
                    (like, like, like),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM links ORDER BY id DESC").fetchall()
            return [self._serialize_link(r) for r in rows]

    def get_link_by_id(self, link_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM links WHERE id = ?", (link_id,)).fetchone()
            return self._serialize_link(row) if row else None

    def resolve_code(self, code: str) -> dict[str, Any] | None:
        """Look up a short code via the LRU cache first, falling back to SQLite."""
        cached = self.cache.get(code)
        if cached is not None:
            # Re-evaluate expiry dynamically against current time
            if cached.get("expires_at"):
                try:
                    cached["is_expired"] = datetime.fromisoformat(cached["expires_at"]) <= datetime.now()
                except ValueError:
                    pass
            return cached

        with self._connect() as conn:
            row = conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            link = self._serialize_link(row, include_hash=True)
            self.cache.put(code, link)
            return link

    def update_link(self, code: str, data: dict[str, Any]) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            active = int(bool(data["active"])) if "active" in data else row["active"]
            title = str(data["title"]).strip()[:120] if "title" in data else row["title"]
            target_url = (
                validate_target_url(str(data["target_url"]))
                if "target_url" in data
                else row["target_url"]
            )
            conn.execute(
                "UPDATE links SET active = ?, title = ?, target_url = ? WHERE code = ?",
                (active, title, target_url, code),
            )
        self.cache.invalidate(code)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
            return self._serialize_link(row) if row else None

    def delete_link(self, code: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM links WHERE code = ?", (code,))
            deleted = cur.rowcount > 0
        if deleted:
            self.cache.invalidate(code)
        return deleted

    # ── Click Recording & Analytics ─────────────────────────────────────────

    def record_click(
        self,
        link: dict[str, Any],
        *,
        referrer: str = "",
        user_agent: str = "",
        client_ip: str = "",
    ) -> None:
        ref_host = "Direct"
        if referrer:
            parsed = urlparse(referrer)
            ref_host = parsed.netloc or referrer[:80]
        browser, device = parse_user_agent(user_agent)
        # Store only a privacy-preserving truncated SHA-256 hash of client IP
        ip_hash = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:16] if client_ip else ""

        event = {
            "link_id": link["id"],
            "code": link["code"],
            "has_max_clicks": link.get("max_clicks") is not None,
            "referrer": ref_host,
            "browser": browser,
            "device": device,
            "ip_hash": ip_hash,
            "clicked_at": _now_iso(),
        }
        if self._async_clicks:
            self._click_queue.put(event)
        else:
            self._persist_click(event)

    def get_analytics(self, code: str) -> dict[str, Any] | None:
        self.flush_clicks()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
            if not row:
                return None
            link = self._serialize_link(row)
            lid = row["id"]

            referrers = [
                {"label": r["referrer"], "count": r["cnt"]}
                for r in conn.execute(
                    "SELECT referrer, COUNT(*) AS cnt FROM click_events WHERE link_id = ? GROUP BY referrer ORDER BY cnt DESC LIMIT 10",
                    (lid,),
                ).fetchall()
            ]
            browsers = [
                {"label": r["browser"], "count": r["cnt"]}
                for r in conn.execute(
                    "SELECT browser, COUNT(*) AS cnt FROM click_events WHERE link_id = ? GROUP BY browser ORDER BY cnt DESC",
                    (lid,),
                ).fetchall()
            ]
            devices = [
                {"label": r["device"], "count": r["cnt"]}
                for r in conn.execute(
                    "SELECT device, COUNT(*) AS cnt FROM click_events WHERE link_id = ? GROUP BY device ORDER BY cnt DESC",
                    (lid,),
                ).fetchall()
            ]
            by_day = [
                {"day": r["day"], "count": r["cnt"]}
                for r in conn.execute(
                    "SELECT SUBSTR(clicked_at, 1, 10) AS day, COUNT(*) AS cnt FROM click_events WHERE link_id = ? GROUP BY day ORDER BY day ASC LIMIT 30",
                    (lid,),
                ).fetchall()
            ]
            recent = [
                dict(r)
                for r in conn.execute(
                    "SELECT referrer, browser, device, clicked_at FROM click_events WHERE link_id = ? ORDER BY id DESC LIMIT 20",
                    (lid,),
                ).fetchall()
            ]
            unique_visitors = conn.execute(
                "SELECT COUNT(DISTINCT ip_hash) FROM click_events WHERE link_id = ? AND ip_hash != ''",
                (lid,),
            ).fetchone()[0]

            return {
                "link": link,
                "unique_visitors": unique_visitors,
                "referrers": referrers,
                "browsers": browsers,
                "devices": devices,
                "clicks_by_day": by_day,
                "recent_clicks": recent,
            }

    def get_overview_stats(self) -> dict[str, Any]:
        self.flush_clicks()
        with self._connect() as conn:
            total_links = conn.execute("SELECT COUNT(*) FROM links").fetchone()[0]
            active_links = conn.execute("SELECT COUNT(*) FROM links WHERE active = 1").fetchone()[0]
            total_clicks = conn.execute("SELECT COALESCE(SUM(clicks), 0) FROM links").fetchone()[0]
        return {
            "total_links": total_links,
            "active_links": active_links,
            "total_clicks": total_clicks,
            "cache": self.cache.stats(),
        }
