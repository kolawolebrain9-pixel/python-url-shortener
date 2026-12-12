#!/usr/bin/env python3
"""Entry point for running ShortPulse (python-url-shortener)."""

from __future__ import annotations

import argparse
import threading
import webbrowser
from pathlib import Path

from shortener_app.server import create_server


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="ShortPulse — Self-hosted Python URL Shortener with Analytics & QR Codes."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8003)
    parser.add_argument("--db", default="data/shortener.db")
    parser.add_argument(
        "--base-url",
        default=None,
        help="Optional public domain base URL (e.g. https://sho.rt).",
    )
    parser.add_argument("--no-browser", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    server = create_server(
        host=args.host,
        port=args.port,
        db_path=Path(args.db),
        public_base_url=args.base_url,
    )
    url = f"http://{args.host}:{args.port}"
    print(f"ShortPulse URL Shortener running at {url} (db: {args.db})")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
