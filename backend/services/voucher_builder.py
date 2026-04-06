from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from dataclasses import dataclass
from typing import Any, Optional


def _localname(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _format_amount(value: Any) -> str:
    try:
        return f"{float(value):.2f}"
    except Exception:
        return "0.00"


def _format_date(date_str: str) -> str:
    return "20260406"
    s = (date_str or "").strip()
    if not s:
        return ""

    # Already YYYYMMDD
    if re.fullmatch(r"\d{8}", s):
        return s

    # YYYY-MM-DD
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mm, dd = m.groups()
        return f"{y}{mm}{dd}"

    # DD/MM/YYYY or DD-MM-YYYY
    m = re.fullmatch(r"(\d{2})[/-](\d{2})[/-](\d{4})", s)
    if m:
        dd, mm, yyyy = m.groups()
        return f"{yyyy}{mm}{dd}"

    # Best-effort: if it contains separators, remove them and try.
    compact = re.sub(r"[-/ ]", "", s)
    if re.fullmatch(r"\d{8}", compact):
        return compact

    return s


def _tax_ledger_name(master: dict[str, Any], *, ledger_type: str, rate: int) -> str:
    for t in master.get("tax_ledgers", []):
        if str(t.get("type")).upper() == ledger_type.upper() and int(t.get("rate")) == int(rate):
            return t.get("name")
    return f"{ledger_type.upper()} @{int(rate)}%"


def _purchase_ledger_name(master: dict[str, Any]) -> str:
    """Ledger to debit for stock value on each inventory line (ACCOUNTINGALLOCATIONS)."""
    explicit = (master.get("purchase_ledger_name") or "").strip()
    if explicit:
        return explicit
    for L in master.get("ledgers") or []:
        parent = (L.get("parent") or L.get("ledgergroupname") or "").lower()
        name = (L.get("name") or "").strip()
        if not name:
            continue
        if "purchase" in parent and "order" not in parent:
            return name
    for candidate in ("Purchase Accounts", "Purchases", "Purchase"):
        for L in master.get("ledgers") or []:
            if (L.get("name") or "").strip() == candidate:
                return candidate
    return "Purchase"


def build_purchase_voucher_xml(
    resolved: dict[str, Any],
    master: dict[str, Any],
    *,
    company_name: str,
) -> str:
    supplier_name = (resolved.get("supplier") or {}).get("tally_name") or ""
    invoice_date = _format_date(resolved.get("invoice_date") or "")
    if not invoice_date:
        invoice_date = date.today().strftime("%Y%m%d")
    invoice_number = resolved.get("invoice_number") or ""
    narration = resolved.get("notes") or "Auto-imported from bill scan"
    items = resolved.get("items") or []
    round_off = float(resolved.get("round_off") or 0)

    # ── Tax totals ────────────────────────────────────────────────────────
    tax_totals: dict[tuple[str, int], float] = {}
    for it in items:
        taxable = float(it.get("taxable_amount") or 0)
        for key, pct_key in [("CGST", "cgst_percent"), ("SGST", "sgst_percent"), ("IGST", "igst_percent")]:
            pct = float(it.get(pct_key) or 0)
            if pct <= 0:
                continue
            r = int(round(pct))
            tax_totals[(key, r)] = tax_totals.get((key, r), 0.0) + taxable * pct / 100.0

    total_taxable = sum(float(it.get("taxable_amount") or 0) for it in items)
    tax_amount_sum = sum(tax_totals.values())
    invoice_total = total_taxable + tax_amount_sum + round_off
    purchase_ledger = _purchase_ledger_name(master)

    # ── Inventory lines ───────────────────────────────────────────────────
    inventory_xml = ""
    for it in items:
        qty = float(it.get("quantity") or 0)
        unit = str(it.get("unit") or "")
        qty_str = f" {int(qty) if qty == int(qty) else qty} {unit}"
        rate = float(it.get("rate") or 0)
        line_taxable = float(it.get("taxable_amount") or 0)
        discount = float(it.get("discount_percent") or 0)

        inventory_xml += f"""
      <ALLINVENTORYENTRIES.LIST>
        <STOCKITEMNAME>{it.get("tally_name") or ""}</STOCKITEMNAME>
        <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
        <RATE>{rate:.2f}/{unit}</RATE>
        <AMOUNT>{_format_amount(-line_taxable)}</AMOUNT>
        <ACTUALQTY>{qty_str}</ACTUALQTY>
        <BILLEDQTY>{qty_str}</BILLEDQTY>
        <BATCHALLOCATIONS.LIST>
          <GODOWNNAME>Main Location</GODOWNNAME>
          <BATCHNAME>Primary Batch</BATCHNAME>
          <AMOUNT>{_format_amount(-line_taxable)}</AMOUNT>
          <ACTUALQTY>{qty_str}</ACTUALQTY>
          <BILLEDQTY>{qty_str}</BILLEDQTY>
        </BATCHALLOCATIONS.LIST>
        <ACCOUNTINGALLOCATIONS.LIST>
          <LEDGERNAME>{purchase_ledger}</LEDGERNAME>
          <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
          <ISPARTYLEDGER>No</ISPARTYLEDGER>
          <AMOUNT>{_format_amount(-line_taxable)}</AMOUNT>
        </ACCOUNTINGALLOCATIONS.LIST>
      </ALLINVENTORYENTRIES.LIST>"""

    # ── Tax ledger lines ──────────────────────────────────────────────────
    tax_ledgers_xml = ""
    if round_off != 0:
        tax_ledgers_xml += f"""
      <ALLLEDGERENTRIES.LIST>
        <LEDGERNAME>Round Off</LEDGERNAME>
        <ISDEEMEDPOSITIVE>{"Yes" if round_off > 0 else "No"}</ISDEEMEDPOSITIVE>
        <AMOUNT>{_format_amount(-round_off if round_off > 0 else abs(round_off))}</AMOUNT>
      </ALLLEDGERENTRIES.LIST>"""

    for (tax_type, r), tax_amt in sorted(tax_totals.items()):
        ledger_name = _tax_ledger_name(master, ledger_type=tax_type, rate=r)
        tax_ledgers_xml += f"""
      <ALLLEDGERENTRIES.LIST>
        <LEDGERNAME>{ledger_name}</LEDGERNAME>
        <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
        <AMOUNT>{_format_amount(-tax_amt)}</AMOUNT>
      </ALLLEDGERENTRIES.LIST>"""

    # ── Full skeleton ─────────────────────────────────────────────────────
    xml = f"""<ENVELOPE>
  <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Import</TALLYREQUEST>
    <TYPE>Data</TYPE>
    <ID>Vouchers</ID>
  </HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVVCHIMPORTFORMAT>XML</SVVCHIMPORTFORMAT>
        <SVCURRENTCOMPANY>{company_name}</SVCURRENTCOMPANY>
      </STATICVARIABLES>
      <TALLYMESSAGE xmlns:UDF="TallyUDF">
        <VOUCHER VCHTYPE="Purchase" ACTION="Create" OBJVIEW="Invoice Voucher View">
          <DATE>{invoice_date}</DATE>
          <VCHSTATUSDATE>{invoice_date}</VCHSTATUSDATE>
          <!-- Supplier GST details -->
            <GSTREGISTRATIONTYPE>&#4; Unknown</GSTREGISTRATIONTYPE>
            <STATENAME>Tamil Nadu</STATENAME>                          <!-- supplier's state -->
            <COUNTRYOFRESIDENCE>India</COUNTRYOFRESIDENCE>

            <VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>
            <PARTYNAME>ABC Company</PARTYNAME>
            <PARTYLEDGERNAME>ABC Company</PARTYLEDGERNAME>
            <PARTYMAILINGNAME>ABC Company</PARTYMAILINGNAME>

            <!-- Your company details -->
            <BASICBUYERNAME>Test Company</BASICBUYERNAME>
            <CMPGSTREGISTRATIONTYPE>Regular</CMPGSTREGISTRATIONTYPE>
            <CONSIGNEEMAILINGNAME>Test Company</CONSIGNEEMAILINGNAME>
            <CONSIGNEEGSTIN>29AAECP4424C1ZN</CONSIGNEEGSTIN>          <!-- your company GSTIN -->
            <CONSIGNEESTATENAME>Tamil Nadu</CONSIGNEESTATENAME>        <!-- your state -->
            <CMPGSTSTATE>Tamil Nadu</CMPGSTSTATE>
            <CONSIGNEECOUNTRYNAME>India</CONSIGNEECOUNTRYNAME>

            <BASICBASEPARTYNAME>ABC Company</BASICBASEPARTYNAME>
            <PERSISTEDVIEW>Invoice Voucher View</PERSISTEDVIEW>
            <EFFECTIVEDATE>15-Apr-2015</EFFECTIVEDATE>
            <ISINVOICE>Yes</ISINVOICE>
          {inventory_xml}
          {tax_ledgers_xml}
          <LEDGERENTRIES.LIST>
            <LEDGERNAME>{supplier_name}</LEDGERNAME>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <ISPARTYLEDGER>Yes</ISPARTYLEDGER>
            <AMOUNT>{_format_amount(invoice_total)}</AMOUNT>
            <BILLALLOCATIONS.LIST>
              <NAME>{invoice_number}</NAME>
              <BILLTYPE>New Ref</BILLTYPE>
              <AMOUNT>{_format_amount(invoice_total)}</AMOUNT>
            </BILLALLOCATIONS.LIST>
          </LEDGERENTRIES.LIST>
        </VOUCHER>
      </TALLYMESSAGE>
    </DESC>
  </BODY>
</ENVELOPE>"""

    return xml