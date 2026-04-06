from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import tally_client


router = APIRouter(prefix="/api/v1/tally", tags=["tally"])


TALLY_OFFLINE_MESSAGE = (
    "Tally is not reachable. Please ensure Tally is open and the XML gateway is enabled "
    "(F12 \u2192 Configure \u2192 Enable ODBC Server)."
)


@router.get("/status")
def status() -> dict:
    try:
        return tally_client.test_connection()
    except Exception as e:
        # PRD user-facing text plus the real error (connection refused, LINEERROR, WSL/localhost, etc.).
        technical = str(e).strip() or e.__class__.__name__
        try:
            gateway = tally_client._gateway_url()
            technical = f"{technical} (gateway URL: {gateway})"
        except Exception:
            pass
        raise HTTPException(
            status_code=503,
            detail=f"{TALLY_OFFLINE_MESSAGE} — {technical}",
        ) from e


@router.get("/master")
def get_master_data() -> dict:
    return tally_client.fetch_master_data()


@router.post("/master/refresh")
def refresh_master_data() -> dict:
    return tally_client.refresh_master_data()

