from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import init_db
from .routers.tally import router as tally_router
from .routers.bills import router as bills_router
from .routers.extract import router as extract_router
from .routers.vouchers import router as vouchers_router
from .services import tally_client


def _configure_logging() -> None:
    settings = get_settings()

    log_level = getattr(logging, str(settings.LOG_LEVEL).upper(), logging.INFO)
    logger = logging.getLogger()
    logger.setLevel(log_level)

    # Prevent duplicate handlers in case of reload.
    if logger.handlers:
        return

    from pythonjsonlogger import jsonlogger

    formatter = jsonlogger.JsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")

    # Console
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(log_level)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    # Rotating file
    import pathlib

    pathlib.Path("logs").mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        "logs/tbas.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)


_configure_logging()

app = FastAPI(title="Tally Bill Automation System (TBAS)", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tally_router)
app.include_router(bills_router)
app.include_router(extract_router)
app.include_router(vouchers_router)


@app.on_event("startup")
def _startup() -> None:
    settings = get_settings()
    init_db()

    tally_client.configure(
        tally_host=str(settings.TALLY_HOST).rstrip("/"),
        tally_port=settings.TALLY_PORT,
        timeout_seconds=settings.TALLY_TIMEOUT_SECONDS,
    )

    # PRD: on application startup call tally_client.test_connection().
    try:
        app.state.tally_status = tally_client.test_connection()
    except Exception as e:
        app.state.tally_status = {"ok": False, "error": str(e)}
        # Do not crash the server; frontend can show offline banner and keep OCR/LLM going.
        logging.getLogger(__name__).warning("Tally connection failed on startup: %s", e)

