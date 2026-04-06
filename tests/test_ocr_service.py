from pathlib import Path

import pytest

from backend.config import get_settings
from backend.services import ocr_service


@pytest.fixture(autouse=True)
def _settings_env(monkeypatch):
    # Minimal config required by Settings validator.
    monkeypatch.setenv("TALLY_HOST", "http://127.0.0.1")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("OCR_PROVIDER", "tesseract")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_extract_text_from_pdf_converts_first_3_pages(tmp_path, monkeypatch):
    # Create a dummy PDF file path (content is irrelevant since we mock pdf2image).
    pdf_path = tmp_path / "bill.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n% dummy")

    class DummyImage:
        def __init__(self, page_num: int):
            self.page_num = page_num

        def save(self, out_path, fmt):
            # Ensure file exists for downstream steps.
            Path(out_path).write_bytes(f"png for page {self.page_num}".encode("utf-8"))

    # Mock pdf2image to return more than 3 pages.
    def mock_convert_from_path(path, dpi, first_page, last_page):
        assert path == str(pdf_path)
        assert dpi == 300
        assert first_page == 1
        assert last_page == 3
        return [DummyImage(i) for i in range(1, last_page + 1)]

    monkeypatch.setattr(ocr_service, "pdf2image", type("P", (), {"convert_from_path": mock_convert_from_path}))

    # Mock OCR providers to avoid requiring Tesseract/Pillow.
    monkeypatch.setattr(ocr_service, "run_tesseract_ocr", lambda p: f"text-{Path(p).stem}")

    result = ocr_service.extract_text_from_file(str(pdf_path))

    assert result["provider_used"] == "tesseract"
    assert result["pages"] == 3
    assert len(result["image_paths"]) == 3
    assert "text-page_1" in result["ocr_text"] or "text-page_1" in result["ocr_text"].replace("-", "_")


def test_mistral_failure_falls_back_to_tesseract(tmp_path, monkeypatch):
    img_path = tmp_path / "bill.jpg"
    img_path.write_bytes(b"not really an image")

    monkeypatch.setenv("OCR_PROVIDER", "mistral")
    monkeypatch.setenv("MISTRAL_API_KEY", "dummy")
    get_settings.cache_clear()

    # Mistral OCR fails.
    def fail_mistral(_):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(ocr_service, "run_mistral_ocr", fail_mistral)
    monkeypatch.setattr(ocr_service, "run_tesseract_ocr", lambda _: "tesseract-text")

    result = ocr_service.extract_text_from_file(str(img_path))
    assert result["provider_used"] == "tesseract"
    assert result["ocr_text"] == "tesseract-text"
    assert result["pages"] == 1
    assert result["image_paths"] == [str(img_path)]


def test_pdf_extra_pages_emits_warning(tmp_path, monkeypatch):
    pdf_path = tmp_path / "bill.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n% dummy")

    monkeypatch.setattr(ocr_service, "_pdf_total_pages", lambda _p: 10)

    class DummyImage:
        def __init__(self, page_num: int):
            self.page_num = page_num

        def save(self, out_path, fmt):
            Path(out_path).write_bytes(b"png")

    def mock_convert_from_path(path, dpi, first_page, last_page):
        return [DummyImage(i) for i in range(1, last_page + 1)]

    monkeypatch.setattr(ocr_service, "pdf2image", type("P", (), {"convert_from_path": mock_convert_from_path}))
    monkeypatch.setattr(ocr_service, "run_tesseract_ocr", lambda p: f"t-{Path(p).stem}")

    result = ocr_service.extract_text_from_file(str(pdf_path))
    assert result.get("warnings")
    assert "10" in result["warnings"][0] and "3" in result["warnings"][0]

