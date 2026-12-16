"""Cross-platform launcher for LocalMind AI FastAPI backend (works in dev, CLI, and Tauri sidecar)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# Support both source checkout and PyInstaller frozen executable layouts
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(BASE_DIR / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description="LocalMind AI Local FastAPI Backend")
    parser.add_argument("--host", default=os.getenv("LOCALMIND_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("LOCALMIND_PORT", "8000")))
    parser.add_argument("--llama-port", type=int, default=int(os.getenv("LOCALMIND_LLAMA_PORT", "8081")))
    parser.add_argument("--data-dir", type=str, default=None)
    parser.add_argument("--models-dir", type=str, default=None)
    parser.add_argument("--research-dir", type=str, default=None)
    parser.add_argument("--embedding-dir", type=str, default=None)
    parser.add_argument("--llama-bin", type=str, default=None)
    parser.add_argument("--auth-token", type=str, default=None)
    args = parser.parse_args()

    # Bind strictly to loopback addresses only for privacy & security
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError(f"Refusing non-loopback host binding: {args.host!r}")

    os.environ["LOCALMIND_HOST"] = args.host
    os.environ["LOCALMIND_PORT"] = str(args.port)
    os.environ["LOCALMIND_LLAMA_PORT"] = str(args.llama_port)
    if args.data_dir:
        os.environ["LOCALMIND_DATA_DIR"] = args.data_dir
    if args.models_dir:
        os.environ["LOCALMIND_MODELS_DIR"] = args.models_dir
    if args.research_dir:
        os.environ["LOCALMIND_RESEARCH_DIR"] = args.research_dir
    if args.embedding_dir:
        os.environ["LOCALMIND_EMBEDDING_MODEL_DIR"] = args.embedding_dir
    if args.llama_bin:
        os.environ["LOCALMIND_LLAMA_SERVER_BIN"] = args.llama_bin
    if args.auth_token:
        os.environ["LOCALMIND_AUTH_TOKEN"] = args.auth_token

    import uvicorn
    from app.core.config import Settings
    from app.main import create_app

    settings = Settings.from_env()
    logs_dir = settings.effective_logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)

    handlers: list[logging.Handler] = [
        logging.FileHandler(logs_dir / "backend.log", encoding="utf-8")
    ]
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    logger = logging.getLogger("localmind.launcher")
    logger.info("Starting LocalMind AI backend on http://%s:%d", settings.host, settings.port)

    try:
        fastapi_app = create_app()
        # log_config=None avoids uvicorn calling sys.stdout.isatty() in frozen/hidden-console processes.
        uvicorn.run(
            fastapi_app,
            host=settings.host,
            port=settings.port,
            reload=False,
            log_config=None,
            log_level=settings.log_level.lower(),
        )
    except Exception:
        logger.exception("Fatal error in LocalMind AI backend")
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
