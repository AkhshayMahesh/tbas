from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import AuditLog, Bill
from ..services import fuzzy_service, llm_service, ocr_service, tally_client


router = APIRouter(prefix="/api/v1/bills", tags=["bills"])


UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTS = {"pdf", "png", "jpg", "jpeg"}

# Bills in these statuses appear in Review & Post (PRD §7.4).
REVIEW_STATUSES_DEFAULT = (
    "EXTRACTED",
    "NEEDS_RESOLUTION",
    "RESOLVED",
    "NEEDS_TALLY_SETUP",
)


def _bill_to_dict(bill: Bill) -> dict[str, Any]:
    extracted = None
    if bill.extracted_json:
        try:
            extracted = json.loads(bill.extracted_json)
        except Exception:
            extracted = None

    resolved = None
    if bill.resolved_json:
        try:
            resolved = json.loads(bill.resolved_json)
        except Exception:
            resolved = None

    return {
        "id": bill.id,
        "filename": bill.filename,
        "file_path": bill.file_path,
        "file_type": bill.file_type,
        "status": bill.status,
        "ocr_text": bill.ocr_text,
        "ocr_provider": bill.ocr_provider,
        "extracted_json": extracted,
        "resolved_json": resolved,
        "voucher_number": bill.voucher_number,
        "tally_response": bill.tally_response,
        "error_message": bill.error_message,
        "created_at": bill.created_at.isoformat() if bill.created_at else None,
        "updated_at": bill.updated_at.isoformat() if bill.updated_at else None,
    }


def _bill_summary(bill: Bill) -> dict[str, Any]:
    extracted = {}
    if bill.extracted_json:
        try:
            extracted = json.loads(bill.extracted_json)
        except Exception:
            extracted = {}

    supplier = extracted.get("supplier_name")
    invoice_no = extracted.get("invoice_number")
    items = extracted.get("items") or []
    grand_total = extracted.get("grand_total")

    return {
        "id": bill.id,
        "filename": bill.filename,
        "status": bill.status,
        "supplier_name": supplier,
        "invoice_number": invoice_no,
        "items_count": len(items) if isinstance(items, list) else 0,
        "grand_total": grand_total,
        "updated_at": bill.updated_at.isoformat() if bill.updated_at else None,
        "created_at": bill.created_at.isoformat() if bill.created_at else None,
    }


# --- Static / collection routes MUST be registered before `/{bill_id}` ---


@router.get("")
def list_bills(
    status: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """
    Review queue: filter by comma-separated statuses, default = PRD review set.
    """
    settings = get_settings()
    if status:
        want = {s.strip().upper() for s in status.split(",") if s.strip()}
    else:
        want = set(REVIEW_STATUSES_DEFAULT)

    limit = min(max(1, limit), 500)
    rows = db.execute(select(Bill).order_by(Bill.updated_at.desc()).limit(limit * 3)).scalars().all()
    items = [_bill_summary(b) for b in rows if (b.status or "").upper() in want][:limit]

    return {
        "items": items,
        "meta": {
            "fuzzy_auto_accept": settings.FUZZY_AUTO_ACCEPT,
            "fuzzy_show_candidates": settings.FUZZY_SHOW_CANDIDATES,
        },
    }


@router.get("/audit")
def audit_log(page: int = 1, page_size: int = 20, db: Session = Depends(get_db)) -> dict[str, Any]:
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    offset = (page - 1) * page_size

    rows = (
        db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).offset(offset).limit(page_size))
        .scalars()
        .all()
    )

    return {
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "bill_id": r.bill_id,
                "action": r.action,
                "status": r.status,
                "detail": r.detail,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.post("/upload")
async def upload_bills(files: list[UploadFile] = File(...), db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    if not files:
        raise HTTPException(status_code=422, detail="At least one file is required.")

    bill_ids: list[int] = []

    for f in files:
        filename = f.filename or "upload"
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext not in ALLOWED_EXTS:
            raise HTTPException(status_code=422, detail="Unsupported file type. Allowed: .pdf .png .jpg .jpeg")

        content = await f.read()
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413, detail=f"File too large. Max allowed is {settings.MAX_UPLOAD_SIZE_MB}MB."
            )

        bill_uuid = uuid.uuid4().hex
        stored_name = f"{bill_uuid}_{Path(filename).name}"
        stored_path = UPLOAD_DIR / stored_name
        stored_path.write_bytes(content)

        bill = Bill(
            filename=filename,
            file_path=str(stored_path),
            file_type=ext,
            status="UPLOADED",
        )
        db.add(bill)
        db.flush()
        bill_ids.append(bill.id)

        db.add(
            AuditLog(
                bill_id=bill.id,
                action="UPLOAD_RECEIVED",
                status="SUCCESS",
                detail=f"Stored upload {filename}.",
            )
        )

    db.commit()
    return {"bill_ids": bill_ids}


class SkipBody(BaseModel):
    reason: Optional[str] = None


@router.post("/{bill_id}/skip")
def skip_bill(bill_id: int, body: SkipBody | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    bill.status = "SKIPPED"
    reason = (body.reason if body else None) or ""
    if reason:
        bill.error_message = reason

    db.add(
        AuditLog(
            bill_id=bill.id,
            action="SKIPPED",
            status="SUCCESS",
            detail=reason or "Bill skipped by user.",
        )
    )
    db.commit()
    return {"success": True, "status": bill.status}


@router.get("/{bill_id}/image")
def get_bill_image(bill_id: int, db: Session = Depends(get_db)) -> FileResponse:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    if not Path(bill.file_path).exists():
        raise HTTPException(status_code=404, detail="File not found on disk.")

    media_type = None
    if bill.file_type == "pdf":
        media_type = "application/pdf"
    elif bill.file_type in {"png"}:
        media_type = "image/png"
    elif bill.file_type in {"jpg", "jpeg"}:
        media_type = "image/jpeg"

    return FileResponse(bill.file_path, media_type=media_type)


@router.post("/{bill_id}/process")
def process_one_bill(bill_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    bill.status = "OCR_DONE"
    db.add(
        AuditLog(
            bill_id=bill.id,
            action="OCR_STARTED",
            status="SUCCESS",
            detail="OCR started.",
        )
    )
    db.commit()

    temp_dir: Optional[str] = None
    try:
        ocr_result = ocr_service.extract_text_from_file(bill.file_path)
        bill.ocr_text = ocr_result.get("ocr_text")
        bill.ocr_provider = ocr_result.get("provider_used")
        temp_dir = ocr_result.get("temp_dir")

        db.add(bill)
        db.flush()

        image_paths = ocr_result.get("image_paths") or []
        if not image_paths:
            raise RuntimeError("OCR produced no image paths for LLM.")

        llm_data = llm_service.extract_bill_data(bill.ocr_text or "", image_paths)
        if llm_data.get("error"):
            bill.status = "FAILED"
            bill.error_message = llm_data.get("error")
            db.add(
                AuditLog(
                    bill_id=bill.id,
                    action="LLM_CALLED",
                    status="FAILED",
                    detail=bill.error_message,
                )
            )
            db.commit()
            return {"success": False, "status": bill.status, "error": bill.error_message}

        bill.extracted_json = json.dumps(llm_data)

        master = tally_client.fetch_master_data()
        resolved = fuzzy_service.resolve_bill(
            extracted=llm_data,
            master=master,
            auto_threshold=settings.FUZZY_AUTO_ACCEPT,
            show_threshold=settings.FUZZY_SHOW_CANDIDATES,
        )
        bill.resolved_json = json.dumps(resolved)

        needs_new = False
        needs_amb = bool(resolved.get("needs_resolution"))
        supplier_match = (resolved.get("supplier") or {}).get("match") or {}
        if supplier_match.get("is_new"):
            needs_new = True
        for it in resolved.get("items") or []:
            m = it.get("match") or {}
            if m.get("is_new"):
                needs_new = True

        if needs_new:
            bill.status = "NEEDS_TALLY_SETUP"
        elif needs_amb:
            bill.status = "NEEDS_RESOLUTION"
        else:
            bill.status = "RESOLVED"

        db.add(
            AuditLog(
                bill_id=bill.id,
                action="LLM_CALLED",
                status="SUCCESS",
                detail="OCR + LLM + fuzzy match completed.",
            )
        )
        db.commit()

        out: dict[str, Any] = {"success": True, "status": bill.status}
        ocr_warnings = ocr_result.get("warnings")
        if ocr_warnings:
            out["ocr_warnings"] = ocr_warnings
        return out
    except Exception as e:
        bill.status = "FAILED"
        bill.error_message = str(e)
        db.add(
            AuditLog(
                bill_id=bill.id,
                action="PROCESS_FAILED",
                status="FAILED",
                detail=bill.error_message,
            )
        )
        db.commit()
        return {"success": False, "status": bill.status, "error": bill.error_message}
    finally:
        if temp_dir:
            try:
                ocr_service.cleanup_temp_dir(temp_dir)
            except Exception:
                pass


@router.get("/{bill_id}")
def get_bill(bill_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")
    return _bill_to_dict(bill)
