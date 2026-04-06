from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import AuditLog, Bill
from ..services import tally_client, voucher_builder


router = APIRouter(prefix="/api/v1/vouchers", tags=["vouchers"])


def _build_resolved_for_voucher(bill: Bill, resolved: dict[str, Any], extracted: dict[str, Any]) -> dict[str, Any]:
    supplier_match = ((resolved.get("supplier") or {}).get("match") or {})
    supplier_tally_name = supplier_match.get("matched_name")
    if not supplier_tally_name:
        raise ValueError("Supplier tally name not resolved/selected.")

    voucher_items: list[dict[str, Any]] = []
    for it in resolved.get("items") or []:
        match = it.get("match") or {}
        item_tally_name = match.get("matched_name")
        if not item_tally_name:
            raise ValueError("One or more item tally names not resolved/selected.")

        voucher_items.append(
            {
                "tally_name": item_tally_name,
                "quantity": it.get("quantity"),
                "unit": it.get("unit"),
                "rate": it.get("rate"),
                "discount_percent": it.get("discount_percent"),
                "taxable_amount": it.get("taxable_amount"),
                "cgst_percent": it.get("cgst_percent", 0),
                "sgst_percent": it.get("sgst_percent", 0),
                "igst_percent": it.get("igst_percent", 0),
            }
        )

    return {
        "supplier": {"tally_name": supplier_tally_name},
        "invoice_number": extracted.get("invoice_number"),
        "invoice_date": extracted.get("invoice_date"),
        "round_off": extracted.get("round_off", 0),
        "notes": extracted.get("notes"),
        "items": voucher_items,
    }


@router.post("/{bill_id}/preview")
def preview_voucher(bill_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    if not bill.extracted_json or not bill.resolved_json:
        raise HTTPException(status_code=400, detail="Bill has not been processed/resolved yet.")

    extracted = json.loads(bill.extracted_json)
    resolved = json.loads(bill.resolved_json)

    master = tally_client.fetch_master_data()
    company_name = "Your Company Name"

    resolved_for_voucher = _build_resolved_for_voucher(bill, resolved=resolved, extracted=extracted)

    xml_text = voucher_builder.build_purchase_voucher_xml(resolved_for_voucher, master, company_name=company_name)

    return {
        "success": True,
        "voucher_xml": xml_text,
        "voucher_preview": {
            "reference": resolved_for_voucher.get("invoice_number"),
            "date": resolved_for_voucher.get("invoice_date"),
            "supplier": resolved_for_voucher.get("supplier", {}).get("tally_name"),
            "items_count": len(resolved_for_voucher.get("items") or []),
        },
    }


@router.post("/{bill_id}/post")
def post_voucher(bill_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    bill = db.get(Bill, bill_id)
    if not bill:
        raise HTTPException(status_code=404, detail="Bill not found")

    if bill.status != "RESOLVED":
        raise HTTPException(status_code=409, detail="Bill is not ready to be posted to Tally.")

    if not bill.extracted_json or not bill.resolved_json:
        raise HTTPException(status_code=400, detail="Bill has no extracted/resolution data.")

    extracted = json.loads(bill.extracted_json)
    resolved = json.loads(bill.resolved_json)
    master = tally_client.fetch_master_data()

    resolved_for_voucher = _build_resolved_for_voucher(bill, resolved=resolved, extracted=extracted)

    xml_text = voucher_builder.build_purchase_voucher_xml(
        resolved_for_voucher,
        master,
        company_name="Test Company",
    )

    tally_resp = tally_client.post_voucher(xml_text)
    bill.tally_response = json.dumps(tally_resp)
    print(f"Voucher posted to Tally: {tally_resp.get('response')}")

    if tally_resp.get("success"):
        bill.status = "POSTED"
        bill.voucher_number = tally_resp.get("voucher_number")
        bill.error_message = None
        db.add(
            AuditLog(
                bill_id=bill.id,
                action="POSTED",
                status="SUCCESS",
                detail=f"Voucher posted to Tally: {bill.voucher_number}",
            )
        )
        db.commit()
        
        return {"success": True, "voucher_number": bill.voucher_number}

    bill.status = "FAILED"
    bill.error_message = tally_resp.get("error")
    db.add(
        AuditLog(
            bill_id=bill.id,
            action="POSTED",
            status="FAILED",
            detail=bill.error_message or "Unknown Tally error",
        )
    )
    db.commit()
    return {"success": False, "error": bill.error_message}

