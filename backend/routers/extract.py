from __future__ import annotations

import json
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Bill, AuditLog


router = APIRouter(prefix="/api/v1/extract", tags=["extract"])


class SupplierResolution(BaseModel):
    action: Literal["use_existing", "create_new"]
    tally_name: Optional[str] = None
    new_name: Optional[str] = None


class ItemResolution(BaseModel):
    extracted_name: str
    action: Literal["use_existing", "create_new"]
    tally_name: Optional[str] = None
    new_name: Optional[str] = None


class ResolvePayload(BaseModel):
    supplier_resolution: SupplierResolution
    item_resolutions: list[ItemResolution]


def _deep_merge_extracted(existing: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    merged = {**existing, **payload}
    if "items" in payload:
        merged["items"] = payload["items"]
    return merged


@router.patch("/{bill_id}")
def patch_extracted_fields(bill_id: int, payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    existing: dict[str, Any] = {}
    if bill.extracted_json:
        try:
            existing = json.loads(bill.extracted_json)
        except Exception:
            existing = {}

    merged = _deep_merge_extracted(existing, payload)
    bill.extracted_json = json.dumps(merged)

    if bill.status in {"UPLOADED", "OCR_DONE"}:
        bill.status = "EXTRACTED"

    db.add(bill)
    db.commit()
    return {"success": True}


@router.post("/{bill_id}/resolve")
def resolve_ambiguities(bill_id: int, payload: ResolvePayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    if not bill.resolved_json:
        raise HTTPException(status_code=400, detail="This bill has no resolution candidates yet.")

    fuzzy_result = json.loads(bill.resolved_json)

    needs_tally_setup = False

    # Supplier resolution
    if payload.supplier_resolution.action == "use_existing":
        fuzzy_result.setdefault("supplier", {}).setdefault("match", {})
        fuzzy_result["supplier"]["match"]["matched_name"] = payload.supplier_resolution.tally_name
        fuzzy_result["supplier"]["match"]["is_auto"] = True
        fuzzy_result["supplier"]["match"]["is_ambiguous"] = False
        fuzzy_result["supplier"]["match"]["is_new"] = False
    else:
        needs_tally_setup = True
        fuzzy_result.setdefault("supplier", {}).setdefault("match", {})
        fuzzy_result["supplier"]["match"]["matched_name"] = None
        fuzzy_result["supplier"]["match"]["is_auto"] = False
        fuzzy_result["supplier"]["match"]["is_ambiguous"] = False
        fuzzy_result["supplier"]["match"]["is_new"] = True
        fuzzy_result["supplier"]["new_name"] = payload.supplier_resolution.new_name

    # Item resolutions
    items = fuzzy_result.get("items") or []
    for ir in payload.item_resolutions:
        for item in items:
            if item.get("extracted_name") == ir.extracted_name:
                if ir.action == "use_existing":
                    item.setdefault("match", {})
                    item["match"]["matched_name"] = ir.tally_name
                    item["match"]["is_auto"] = True
                    item["match"]["is_ambiguous"] = False
                    item["match"]["is_new"] = False
                else:
                    needs_tally_setup = True
                    item.setdefault("match", {})
                    item["match"]["matched_name"] = None
                    item["match"]["is_auto"] = False
                    item["match"]["is_ambiguous"] = False
                    item["match"]["is_new"] = True
                    item["new_name"] = ir.new_name

    bill.resolved_json = json.dumps(fuzzy_result)
    bill.status = "NEEDS_TALLY_SETUP" if needs_tally_setup else "RESOLVED"

    db.add(bill)
    db.flush()

    # Audit logging (best-effort; avoid blocking).
    try:
        db.add(
            AuditLog(
                bill_id=bill.id,
                action="RESOLVED",
                status="SUCCESS",
                detail="User disambiguation submitted.",
            )
        )
        db.commit()
    except Exception:
        db.rollback()

    return {"success": True, "status": bill.status}

