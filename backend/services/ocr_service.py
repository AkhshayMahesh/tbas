from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path
from typing import Literal, Optional

from ..config import get_settings

Mistral = None
try:
    from mistralai.client.sdk import Mistral as _Mistral  # type: ignore

    Mistral = _Mistral
except Exception:  # pragma: no cover
    try:
        from mistralai import Mistral as _MistralLegacy  # type: ignore

        Mistral = _MistralLegacy
    except Exception:
        Mistral = None

try:
    import pytesseract  # type: ignore
except Exception:  # pragma: no cover
    pytesseract = None

try:
    from PIL import Image, ImageEnhance  # type: ignore
except Exception:  # pragma: no cover
    Image = None
    ImageEnhance = None

try:
    import pdf2image  # type: ignore
except Exception:  # pragma: no cover
    pdf2image = None


def _tesseract_packages_available() -> bool:
    return pytesseract is not None and Image is not None and ImageEnhance is not None


def _read_image_as_base64(image_path: str) -> str:
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return b64


def _image_mime_from_path(image_path: str) -> str:
    ext = image_path.rsplit(".", 1)[-1].lower()
    return "image/png" if ext == "png" else "image/jpeg"


def _mistral_ocr_markdown_from_result(result: object) -> str:
    """Join markdown from all OCR pages (SDK response object)."""
    pages = getattr(result, "pages", None) or []
    chunks: list[str] = []
    for page in pages:
        md = getattr(page, "markdown", None) or ""
        if md.strip():
            chunks.append(md.strip())
    return "\n\n".join(chunks).strip()


def run_mistral_ocr(image_path: str) -> str:
    """
    Primary OCR provider (Mistral). Returns raw OCR text.
    """
    if Mistral is None:
        raise RuntimeError("mistralai package not installed; cannot run Mistral OCR.")

    settings = get_settings()
    if not settings.MISTRAL_API_KEY:
        raise RuntimeError("MISTRAL_API_KEY missing in settings.")

    client = Mistral(api_key=settings.MISTRAL_API_KEY)
    b64 = _read_image_as_base64(image_path)
    mime = _image_mime_from_path(image_path)
    result = client.ocr.process(
        model="mistral-ocr-latest",
        document={"type": "image_url", "image_url": f"data:{mime};base64,{b64}"},
    )
    return _mistral_ocr_markdown_from_result(result)


def _pdf_total_pages(pdf_path: str) -> Optional[int]:
    if pdf2image is None:
        return None
    try:
        info = pdf2image.pdfinfo_from_path(pdf_path)
        return int(info.get("Pages", 0))
    except Exception:
        return None


def run_tesseract_ocr(image_path: str) -> str:
    """
    Fallback OCR provider (Tesseract). Returns raw OCR text.
    """
    if not _tesseract_packages_available():
        raise RuntimeError(
            "Tesseract OCR needs Python packages: `pip install pytesseract Pillow` in this app's venv. "
            "You also need the system `tesseract` program (e.g. `tesseract-ocr` and `tesseract-ocr-hin` on Debian/Ubuntu) "
            "because OCR uses lang `eng+hin`."
        )

    img = Image.open(image_path)
    # PRD edge-case hint: improve contrast for dark/low-contrast scans.
    try:
        img = ImageEnhance.Contrast(img).enhance(1.5)
    except Exception:
        # Best-effort; proceed even if enhancement fails.
        pass
    return pytesseract.image_to_string(img, lang="eng+hin", config="--oem 3 --psm 6")


def convert_pdf_to_images(pdf_path: str, *, dpi: int = 300, max_pages: int = 3) -> tuple[list[str], str]:
    """
    Converts first `max_pages` of a PDF to PNG images.

    Returns:
      (image_paths, temp_dir)
    """
    if pdf2image is None:
        raise RuntimeError("pdf2image package not installed; cannot convert PDFs.")

    # Temp dir is returned so caller can keep images available for subsequent LLM extraction.
    temp_dir = tempfile.mkdtemp(prefix="tbas_ocr_")

    # Convert only first N pages; PRD says warn if input has more than 3.
    images = pdf2image.convert_from_path(pdf_path, dpi=dpi, first_page=1, last_page=max_pages)
    image_paths: list[str] = []

    for i, img in enumerate(images, start=1):
        out_path = os.path.join(temp_dir, f"page_{i}.png")
        # PIL images have a `.save()` method.
        img.save(out_path, "PNG")
        image_paths.append(out_path)

    return image_paths, temp_dir


def cleanup_temp_dir(temp_dir: str) -> None:
    """
    Best-effort cleanup for temp OCR images.
    """
    if not temp_dir:
        return
    try:
        # tmp dirs contain only OCR images; safe to remove.
        for p in Path(temp_dir).glob("*"):
            try:
                p.unlink()
            except Exception:
                pass
        Path(temp_dir).rmdir()
    except Exception:
        pass


def extract_text_from_file(file_path: str) -> dict:
    """
    Main entry point.

    Returns:
      {
        "ocr_text": "...raw extracted text...",
        "provider_used": "mistral" | "tesseract",
        "pages": <int>,
        "image_paths": ["tmp/page_1.png", ...],
        "temp_dir": <optional str for cleanup>,
        "warnings": [str, ...]  # e.g. PDF had more pages than processed
      }
    """
    settings = get_settings()
    path = Path(file_path)
    ext = path.suffix.lower().lstrip(".")

    image_paths: list[str] = []
    temp_dir: Optional[str] = None
    warnings: list[str] = []
    max_pdf_pages = 3

    if ext == "pdf":
        total_pdf_pages = _pdf_total_pages(str(path))
        if total_pdf_pages is not None and total_pdf_pages > max_pdf_pages:
            warnings.append(
                f"PDF has {total_pdf_pages} pages; only the first {max_pdf_pages} were converted for OCR/LLM."
            )
        image_paths, temp_dir = convert_pdf_to_images(str(path), dpi=300, max_pages=max_pdf_pages)
    elif ext in {"png", "jpg", "jpeg"}:
        image_paths = [str(path)]
    else:
        raise ValueError(f"Unsupported file type for OCR: .{ext}")

    pages_text: list[str] = []
    provider_used: Literal["mistral", "tesseract"]

    provider = settings.OCR_PROVIDER
    if provider == "mistral":
        try:
            for p in image_paths:
                pages_text.append(run_mistral_ocr(p))
            provider_used = "mistral"
        except Exception as mistral_err:
            # PRD fallback: if Mistral fails (network/quota/etc) use Tesseract.
            if not _tesseract_packages_available():
                raise RuntimeError(
                    f"Mistral OCR failed ({mistral_err!s}). "
                    "Tesseract fallback is not available: install `pytesseract` and `Pillow` "
                    "(`pip install pytesseract Pillow`) and the system `tesseract` binary."
                ) from mistral_err
            pages_text = [run_tesseract_ocr(p) for p in image_paths]
            provider_used = "tesseract"
    else:
        pages_text = [run_tesseract_ocr(p) for p in image_paths]
        provider_used = "tesseract"

    ocr_text = "\n".join([t for t in pages_text if t]).strip()

    # `temp_dir` is returned for caller cleanup (pipeline can remove after LLM step).
    result = {
        "ocr_text": ocr_text,
        "provider_used": provider_used,
        "pages": len(image_paths),
        "image_paths": image_paths,
    }
    if temp_dir:
        result["temp_dir"] = temp_dir
    if warnings:
        result["warnings"] = warnings
    return result

