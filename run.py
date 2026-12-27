"""Start ApplyPilot locally: `python run.py` (then open http://127.0.0.1:8000)."""

from __future__ import annotations

import argparse
import os


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the ApplyPilot local web app.")
    parser.add_argument("--host", default=None, help="Bind host (default 127.0.0.1; keep it local)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default 8000)")
    parser.add_argument("--headed", action="store_true", help="Show the automation browser window")
    args = parser.parse_args()

    if args.host:
        os.environ["APPLYPILOT_HOST"] = args.host
    if args.port:
        os.environ["APPLYPILOT_PORT"] = str(args.port)
    if args.headed:
        os.environ["APPLYPILOT_HEADLESS"] = "false"

    import uvicorn

    from app.config import Settings
    from app.main import create_app

    settings = Settings()
    app = create_app(settings)
    print(f"\n  ApplyPilot: {settings.public_base_url}\n  Data dir:   {settings.data_dir}\n  Press Ctrl+C to stop.\n")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
