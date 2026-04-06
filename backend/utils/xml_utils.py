from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Optional


def localname(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def extract_first_lineerror(xml_text: str) -> Optional[str]:
    """
    Extracts Tally <LINEERROR> text from an XML response.
    """
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None

    for node in root.iter():
        if localname(node.tag).upper() == "LINEERROR":
            return (node.text or "").strip()
    return None

