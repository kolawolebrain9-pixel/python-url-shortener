"""CLI entry point for the Linkmark URL Shortener application."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import threading
import webbrowser


def _ensure_venv() -> None:
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        return
    except ImportError:
        venv_python = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
        if venv_python.exists() and Path(sys.executable).resolve() != venv_python.resolve():
            os.execv(str(venv_python), [str(venv_python), *sys.argv])
        raise


def main() -> None:
    _ensure_venv()
    import uvicorn
    from shortener_app.api import create_app

    parser = argparse.ArgumentParser(description="Run Linkmark URL Shortener.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8003)
    parser.add_argument("--db", default="data/shortener.db")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print(f"Linkmark running at {url} (Docs: {url}/docs)")
    if not args.no_browser:
        threading.Timer(0.9, lambda: webbrowser.open(url)).start()

    app = create_app(db_path=args.db)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
