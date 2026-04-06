from __future__ import annotations

from typing import Tuple, List

from ..services.ocr_service import convert_pdf_to_images


def pdf_to_png_pages(pdf_path: str, *, dpi: int = 300, max_pages: int = 3) -> Tuple[List[str], str]:
    """
    PRD wrapper around OCR's PDF conversion helper.
    """
    return convert_pdf_to_images(pdf_path, dpi=dpi, max_pages=max_pages)

