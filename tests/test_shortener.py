"""Pytest suite for Linkmark FastAPI URL shortener and QR studio."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from shortener_app.api import create_app


@pytest.fixture()
def client(tmp_path: Path):
    app = create_app(db_path=tmp_path / "test_shortener.db", async_clicks=False)
    with TestClient(app) as tc:
        yield tc


def test_health_ui_and_openapi(client: TestClient) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/styles.css").status_code == 200
    assert client.get("/app.js").status_code == 200

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    assert "/api/links" in schema.json()["paths"]


def test_create_with_utm_and_validation(client: TestClient) -> None:
    bad_scheme = client.post(
        "/api/links",
        json={"target_url": "javascript:alert(1)"},
    )
    assert bad_scheme.status_code == 400

    reserved = client.post(
        "/api/links",
        json={"target_url": "https://example.com", "custom_alias": "qr"},
    )
    assert reserved.status_code == 400

    created = client.post(
        "/api/links",
        json={
            "target_url": "https://example.com/launch?ref=home",
            "custom_alias": "launch-2026",
            "title": "Spring Launch",
            "utm_source": "newsletter",
            "utm_medium": "email",
            "utm_campaign": "q4_drop",
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["code"] == "launch-2026"
    assert "utm_source=newsletter" in body["target_url"]
    assert "utm_medium=email" in body["target_url"]
    assert "utm_campaign=q4_drop" in body["target_url"]
    assert "ref=home" in body["target_url"]


def test_redirect_lru_cache_and_analytics(client: TestClient) -> None:
    created = client.post(
        "/api/links",
        json={
            "target_url": "https://docs.python.org/3/",
            "custom_alias": "py-docs",
            "title": "Python Docs",
        },
    )
    assert created.status_code == 201

    resp = client.get(
        "/py-docs",
        follow_redirects=False,
        headers={
            "User-Agent": "Mozilla/5.0 Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://news.ycombinator.com/item?id=1",
        },
    )
    assert resp.status_code == 302
    assert resp.headers["location"] == "https://docs.python.org/3/"

    # Cache hit on second resolve
    resp2 = client.get("/py-docs", follow_redirects=False)
    assert resp2.status_code == 302

    analytics = client.get("/api/links/py-docs/analytics")
    assert analytics.status_code == 200
    report = analytics.json()
    assert report["link"]["clicks"] == 2
    assert any(b["label"] == "Chrome" for b in report["browsers"])
    assert any(r["label"] == "news.ycombinator.com" for r in report["referrers"])


def test_qr_svg_and_png_long_url(client: TestClient) -> None:
    long_url = "https://example.com/articles/" + ("very-long-segment-" * 12) + "?tracking=true"
    assert len(long_url) > 200

    res = client.post(
        "/api/links",
        json={"target_url": long_url, "custom_alias": "long-qr-test"},
    )
    assert res.status_code == 201

    svg_res = client.get("/qr/long-qr-test.svg?dark=%231D4ED8")
    assert svg_res.status_code == 200
    assert svg_res.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in svg_res.content
    assert b"#1d4ed8" in svg_res.content.lower()

    png_res = client.get("/qr/long-qr-test.png?dark=%2309090B&download=1")
    assert png_res.status_code == 200
    assert png_res.headers["content-type"] == "image/png"
    assert png_res.content.startswith(b"\x89PNG")
    assert "attachment;" in png_res.headers.get("content-disposition", "")


def test_password_gate_max_clicks_expiry_and_lifecycle(client: TestClient) -> None:
    # Password gate
    pw_res = client.post(
        "/api/links",
        json={
            "target_url": "https://example.com/secret",
            "custom_alias": "vip-room",
            "password": "correct-horse-battery",
        },
    )
    assert pw_res.status_code == 201

    gate = client.get("/vip-room", follow_redirects=False)
    assert gate.status_code == 302
    assert gate.headers["location"] == "/unlock/vip-room"

    wrong = client.post("/unlock/vip-room", data={"password": "nope"}, follow_redirects=False)
    assert wrong.status_code == 403

    right = client.post(
        "/unlock/vip-room",
        data={"password": "correct-horse-battery"},
        follow_redirects=False,
    )
    assert right.status_code == 302
    assert right.headers["location"] == "https://example.com/secret"

    # Max clicks limit
    max_res = client.post(
        "/api/links",
        json={
            "target_url": "https://example.com/once",
            "custom_alias": "one-shot",
            "max_clicks": 1,
        },
    )
    assert max_res.status_code == 201
    assert client.get("/one-shot", follow_redirects=False).status_code == 302
    assert client.get("/one-shot", follow_redirects=False).status_code == 410

    # Expired link
    past = (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat()
    exp_res = client.post(
        "/api/links",
        json={
            "target_url": "https://example.com/old",
            "custom_alias": "expired-link",
            "expires_at": past,
        },
    )
    assert exp_res.status_code == 201
    assert client.get("/expired-link", follow_redirects=False).status_code == 410

    # Pause / Resume / Delete
    paused = client.patch("/api/links/vip-room", json={"active": False})
    assert paused.status_code == 200
    assert paused.json()["active"] is False
    assert client.get("/vip-room", follow_redirects=False).status_code == 410

    deleted = client.delete("/api/links/vip-room")
    assert deleted.status_code == 200
    assert client.get("/vip-room", follow_redirects=False).status_code == 404
