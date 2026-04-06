import re
import xml.etree.ElementTree as ET

from backend.services.voucher_builder import build_purchase_voucher_xml


def _localname(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _get_balance_relevant_amounts(xml_text: str) -> list[float]:
    """Party, tax, round-off (ALLLEDGERENTRIES) plus per-line purchase (ACCOUNTINGALLOCATIONS)."""
    root = ET.fromstring(xml_text)
    amounts: list[float] = []
    for node in root.iter():
        ln = _localname(node.tag)
        if ln not in ("ALLLEDGERENTRIES.LIST", "ACCOUNTINGALLOCATIONS.LIST"):
            continue
        for c in node:
            if _localname(c.tag) == "AMOUNT" and c.text:
                amounts.append(float(c.text))
    return amounts


def _get_first_text(xml_text: str, local_tag: str) -> str:
    root = ET.fromstring(xml_text)
    for node in root.iter():
        if _localname(node.tag) == local_tag and node.text:
            return node.text.strip()
    return ""


def test_amounts_balanced():
    resolved = {
        "supplier": {"tally_name": "Sri Murugan Trading Co."},
        "invoice_number": "INV-2024-001",
        "invoice_date": "15/01/2024",
        "round_off": 0,
        "items": [
            {
                "tally_name": "Lux Soap 100g",
                "quantity": 50,
                "unit": "NOS",
                "rate": 200,
                "discount_percent": 0,
                "taxable_amount": 10000,
                "cgst_percent": 9,
                "sgst_percent": 9,
                "igst_percent": 0,
            }
        ],
    }
    master = {
        "tax_ledgers": [
            {"name": "IGST @18%", "type": "IGST", "rate": 18},
            {"name": "CGST @9%", "type": "CGST", "rate": 9},
            {"name": "SGST @9%", "type": "SGST", "rate": 9},
        ]
    }

    xml = build_purchase_voucher_xml(resolved, master, company_name="Test Company")
    amounts = _get_balance_relevant_amounts(xml)
    assert abs(sum(amounts)) < 0.01


def test_date_format():
    resolved = {
        "supplier": {"tally_name": "Sri Murugan Trading Co."},
        "invoice_number": "INV-2024-001",
        "invoice_date": "15/01/2024",
        "round_off": 0,
        "items": [
            {
                "tally_name": "Lux Soap 100g",
                "quantity": 50,
                "unit": "NOS",
                "rate": 200,
                "discount_percent": 0,
                "taxable_amount": 10000,
                "cgst_percent": 0,
                "sgst_percent": 0,
                "igst_percent": 0,
            }
        ],
    }
    master = {"tax_ledgers": []}

    xml = build_purchase_voucher_xml(resolved, master, company_name="Test Company")
    assert _get_first_text(xml, "DATE") == "20240115"


def test_xml_injection_blocked():
    resolved = {
        "supplier": {"tally_name": "Sri <Murugan> Trading Co."},
        "invoice_number": "INV-2024-001",
        "invoice_date": "15/01/2024",
        "round_off": 0,
        "items": [
            {
                "tally_name": "Lux Soap 100g",
                "quantity": 50,
                "unit": "NOS",
                "rate": 200,
                "discount_percent": 0,
                "taxable_amount": 10000,
                "cgst_percent": 9,
                "sgst_percent": 9,
                "igst_percent": 0,
            }
        ],
    }
    master = {
        "tax_ledgers": [
            {"name": "CGST @9%", "type": "CGST", "rate": 9},
            {"name": "SGST @9%", "type": "SGST", "rate": 9},
        ]
    }

    xml = build_purchase_voucher_xml(resolved, master, company_name="Test Company")
    assert "&lt;Murugan&gt;" in xml
    assert "<Murugan>" not in xml


def test_igst_vs_cgst_sgst():
    resolved = {
        "supplier": {"tally_name": "Sri Murugan Trading Co."},
        "invoice_number": "INV-2024-001",
        "invoice_date": "15/01/2024",
        "round_off": 0,
        "items": [
            {
                "tally_name": "Lux Soap 100g",
                "quantity": 50,
                "unit": "NOS",
                "rate": 200,
                "discount_percent": 0,
                "taxable_amount": 10000,
                "cgst_percent": 0,
                "sgst_percent": 0,
                "igst_percent": 18,
            }
        ],
    }
    master = {
        "tax_ledgers": [
            {"name": "IGST @18%", "type": "IGST", "rate": 18},
            {"name": "CGST @9%", "type": "CGST", "rate": 9},
            {"name": "SGST @9%", "type": "SGST", "rate": 9},
        ]
    }

    xml = build_purchase_voucher_xml(resolved, master, company_name="Test Company")
    # Ensure no CGST/SGST ledger lines.
    assert "CGST" not in xml
    assert "SGST" not in xml
    assert "IGST @18%" in xml

