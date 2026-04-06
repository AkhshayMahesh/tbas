import pytest

from backend.config import get_settings
from backend.services import llm_service


@pytest.fixture(autouse=True)
def _settings_env(monkeypatch):
    monkeypatch.setenv("TALLY_HOST", "http://127.0.0.1")
    monkeypatch.setenv("OCR_PROVIDER", "tesseract")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-openai")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_json_fence_stripping_and_parse():
    raw = "```json\n{\"supplier_name\": \"X\", \"invoice_number\": \"INV-1\", \"invoice_date\": \"2024-01-01\", \"items\": [], \"subtotal\": 0, \"total_tax\": 0, \"round_off\": 0, \"grand_total\": 0, \"payment_terms\": null, \"notes\": null}\n```"
    data = llm_service._json_loads(raw)
    assert data["supplier_name"] == "X"


def test_gemini_retry_then_openai_fallback(monkeypatch):
    calls = {"gemini": 0, "openai": 0, "sleeps": 0}

    def fail_gemini(_ocr_text, _image_path):
        calls["gemini"] += 1
        raise RuntimeError("gemini down")

    def ok_openai(_ocr_text, _image_path):
        calls["openai"] += 1
        return {"supplier_name": "S", "invoice_number": "INV-1", "invoice_date": "2024-01-01", "items": []}

    monkeypatch.setattr(llm_service, "extract_with_gemini", fail_gemini)
    monkeypatch.setattr(llm_service, "extract_with_openai", ok_openai)
    monkeypatch.setattr(llm_service.time, "sleep", lambda _s: calls.__setitem__("sleeps", calls["sleeps"] + 1))

    data = llm_service.extract_bill_data("ocr", "img.png")
    assert data["supplier_name"] == "S"
    assert calls["gemini"] == 2
    assert calls["openai"] == 1
    assert calls["sleeps"] == 1


def test_extract_bill_data_passes_image_path_list_to_gemini(monkeypatch):
    captured: dict = {}

    def capture(_ocr_text, image_path):
        captured["image_path"] = image_path
        return {
            "supplier_name": "S",
            "invoice_number": "INV-1",
            "invoice_date": "2024-01-01",
            "items": [],
            "subtotal": 0,
            "total_tax": 0,
            "round_off": 0,
            "grand_total": 0,
            "payment_terms": None,
            "notes": None,
        }

    monkeypatch.setattr(llm_service, "extract_with_gemini", capture)
    llm_service.extract_bill_data("ocr", ["p1.png", "p2.png"])
    assert captured["image_path"] == ["p1.png", "p2.png"]


def test_validate_extraction_warnings():
    data = {
        "invoice_number": None,
        "invoice_date": None,
        "items": [{"name": "A", "quantity": None, "rate": 10, "total_amount": 100}],
        "grand_total": 50,
    }
    warnings = llm_service.validate_extraction(data)
    assert "Missing invoice_number" in warnings
    assert "Missing invoice_date" in warnings
    assert "Any item with null quantity or null rate" in warnings

