from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional, Union

from ..config import get_settings

try:
    from groq import Groq                    # type: ignore
    from groq import APIStatusError as GroqAPIStatusError  # type: ignore
except Exception:  # pragma: no cover
    Groq = None
    GroqAPIStatusError = None

try:
    from google import genai                   # type: ignore
    from google.genai import types as gtypes   # type: ignore
    from google.genai import errors as gerrors # type: ignore
except Exception:  # pragma: no cover
    genai = None
    gtypes = None
    gerrors = None


# ---------------------------------------------------------------------------
# Supported model names
# ---------------------------------------------------------------------------
_GROQ_VISION_MODEL      = "meta-llama/llama-4-scout-17b-16e-instruct"
_RECOMMENDED_GEMINI_MODEL = "gemini-2.5-flash"
_KNOWN_GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
)

# Groq base64 hard limit is 4 MB per request.
_GROQ_BASE64_LIMIT_BYTES = 4 * 1024 * 1024


SYSTEM_PROMPT = """
You are a precise data extraction engine for Indian retail purchase bills.
You receive: (1) OCR-extracted text from a bill, (2) the bill image.
Your job is to extract structured purchase data and return ONLY a valid JSON
object — no preamble, no markdown, no explanation.

Return this exact schema:
{
  "supplier_name": "string — exact name on bill",
  "supplier_gstin": "string or null",
  "supplier_address": "string or null",
  "invoice_number": "string",
  "invoice_date": "YYYY-MM-DD — convert any date format",
  "items": [
    {
      "name": "exact product name on bill",
      "hsn_code": "string or null",
      "quantity": number,
      "unit": "NOS or KGS or MTR or LTR or PKT or BOX or as printed",
      "rate": number,
      "discount_percent": number or 0,
      "taxable_amount": number,
      "cgst_percent": number or 0,
      "sgst_percent": number or 0,
      "igst_percent": number or 0,
      "total_amount": number
    }
  ],
  "subtotal": number,
  "total_tax": number,
  "round_off": number or 0,
  "grand_total": number,
  "payment_terms": "string or null",
  "notes": "string or null"
}
If any field cannot be determined, use null. Never guess amounts.
For dates, always normalise to YYYY-MM-DD regardless of input format.
"""


_MARKDOWN_FENCE_RE = re.compile(r"^```json|^```|```$", flags=re.MULTILINE)


def _strip_markdown_fences(raw: str) -> str:
    return _MARKDOWN_FENCE_RE.sub("", raw).strip()


def _json_loads(raw: str) -> dict[str, Any]:
    return json.loads(_strip_markdown_fences(raw))


def _normalize_image_paths(image_path: Union[str, Sequence[str]]) -> list[str]:
    if isinstance(image_path, str):
        return [image_path]
    return [str(p) for p in image_path if p]


def _mime_for_image_path(image_path: str) -> str:
    ext = image_path.rsplit(".", 1)[-1].lower()
    if ext in {"jpg", "jpeg"}:
        return "image/jpeg"
    if ext == "png":
        return "image/png"
    if ext == "webp":
        return "image/webp"
    return "image/png"


def _parse_llm_json_or_raise(raw: str) -> dict[str, Any]:
    try:
        return _json_loads(raw)
    except json.JSONDecodeError as e:
        err = RuntimeError(f"LLM returned invalid JSON: {e}")
        setattr(err, "raw_llm_response", raw)
        raise err


def _is_http_404(exc: BaseException) -> bool:
    """True when the exception represents an HTTP 404 (model not found / retired)."""
    if GroqAPIStatusError is not None and isinstance(exc, GroqAPIStatusError):
        return exc.status_code == 404
    if gerrors is not None and isinstance(exc, gerrors.ClientError):
        return getattr(exc, "status_code", None) == 404
    return "404" in str(exc)


# ---------------------------------------------------------------------------
# Groq extraction  (primary)
# ---------------------------------------------------------------------------

def extract_with_groq(ocr_text: str, image_path: Union[str, Sequence[str]]) -> dict[str, Any]:
    """
    Extract bill data using Groq's Llama-4 Scout vision model.

    Images are sent as base64-encoded data URIs.
    Groq enforces a 4 MB limit on base64 request payloads and a maximum of
    5 images per request — both are validated before the API call.
    JSON mode (response_format={"type": "json_object"}) is enabled so the
    model is constrained to return valid JSON directly.
    """
    if Groq is None:
        raise RuntimeError("groq package not installed; cannot call Groq API.")

    settings = get_settings()
    if not settings.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY missing in settings.")

    paths = _normalize_image_paths(image_path)

    # Enforce Groq's 5-image-per-request limit.
    if len(paths) > 5:
        raise RuntimeError(
            f"Groq allows a maximum of 5 images per request; {len(paths)} were provided."
        )

    # Build the user content block: text prompt + one image_url entry per image.
    user_content: list[dict[str, Any]] = [
        {"type": "text", "text": f"OCR TEXT:\n{ocr_text}\n\nPlease extract the purchase data."}
    ]

    total_b64_bytes = 0
    for p in paths:
        img_bytes = Path(p).read_bytes()
        b64 = base64.b64encode(img_bytes).decode()
        mime = _mime_for_image_path(p)

        # Check cumulative base64 payload against Groq's 4 MB limit.
        total_b64_bytes += len(b64)
        if total_b64_bytes > _GROQ_BASE64_LIMIT_BYTES:
            raise RuntimeError(
                f"Total base64 image payload exceeds Groq's 4 MB limit "
                f"({total_b64_bytes / 1024 / 1024:.2f} MB). "
                "Reduce image size or resolution before sending."
            )

        user_content.append({
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{b64}"},
        })

    client = Groq(api_key=settings.GROQ_API_KEY)

    try:
        response = client.chat.completions.create(
            model=_GROQ_VISION_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": user_content},
            ],
            temperature=0,
            max_completion_tokens=4096,
            # JSON mode: constrains the model to emit only a valid JSON object.
            response_format={"type": "json_object"},
        )
    except Exception as exc:
        if _is_http_404(exc):
            raise RuntimeError(
                f"Groq model '{_GROQ_VISION_MODEL}' not found (HTTP 404). "
                "The model ID may have changed — check https://console.groq.com/docs/models."
            ) from exc
        raise

    raw = response.choices[0].message.content or ""
    if not raw:
        raise RuntimeError("Groq returned an empty response.")

    return _parse_llm_json_or_raise(raw)


# ---------------------------------------------------------------------------
# Gemini extraction  (fallback)
# ---------------------------------------------------------------------------

def extract_with_gemini(ocr_text: str, image_path: Union[str, Sequence[str]]) -> dict[str, Any]:
    """
    Fallback extraction using Google Gemini via the google-genai SDK.
    Only called when Groq fails.
    """
    if genai is None or gtypes is None:
        raise RuntimeError("google-genai package not installed; cannot call Gemini.")

    settings = get_settings()
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY missing in settings.")

    model_name: str = settings.LLM_MODEL_GEMINI
    client = genai.Client(api_key=settings.GEMINI_API_KEY)

    paths = _normalize_image_paths(image_path)
    contents: list[Any] = [
        gtypes.Part.from_text(
            text=f"OCR TEXT:\n{ocr_text}\n\nPlease extract the purchase data."
        )
    ]
    for p in paths:
        contents.append(
            gtypes.Part.from_bytes(
                data=Path(p).read_bytes(),
                mime_type=_mime_for_image_path(p),
            )
        )

    config = gtypes.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.0,
        response_mime_type="application/json",
        safety_settings=[
            gtypes.SafetySetting(
                category=gtypes.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=gtypes.HarmBlockThreshold.BLOCK_NONE,
            ),
            gtypes.SafetySetting(
                category=gtypes.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=gtypes.HarmBlockThreshold.BLOCK_NONE,
            ),
            gtypes.SafetySetting(
                category=gtypes.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=gtypes.HarmBlockThreshold.BLOCK_NONE,
            ),
            gtypes.SafetySetting(
                category=gtypes.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=gtypes.HarmBlockThreshold.BLOCK_NONE,
            ),
        ],
    )

    try:
        response = client.models.generate_content(
            model=model_name,
            contents=contents,
            config=config,
        )
    except Exception as exc:
        if _is_http_404(exc):
            raise RuntimeError(
                f"Gemini model '{model_name}' not found (HTTP 404). "
                f"Update LLM_MODEL_GEMINI in settings to a current model, "
                f"e.g. '{_RECOMMENDED_GEMINI_MODEL}'. "
                f"Supported models: {', '.join(_KNOWN_GEMINI_MODELS)}."
            ) from exc
        raise

    if not response.candidates:
        feedback = getattr(response, "prompt_feedback", None)
        raise RuntimeError(
            f"Gemini returned no candidates. "
            f"Prompt block reason: {getattr(feedback, 'block_reason', 'unknown')}"
        )

    candidate = response.candidates[0]
    finish_reason = candidate.finish_reason
    acceptable = {gtypes.FinishReason.STOP, gtypes.FinishReason.MAX_TOKENS}
    if finish_reason not in acceptable:
        raise RuntimeError(
            f"Gemini generation did not complete normally "
            f"(finish_reason={finish_reason}). No usable output."
        )

    content_parts = getattr(getattr(candidate, "content", None), "parts", None) or []
    raw = "".join(
        part.text for part in content_parts if getattr(part, "text", None)
    ).strip()

    if not raw:
        raise RuntimeError("Gemini returned an empty text response.")

    return _parse_llm_json_or_raise(raw)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def extract_bill_data(ocr_text: str, image_path: Union[str, Sequence[str]]) -> dict[str, Any]:
    """
    Extract structured bill data from OCR text + image(s).

    Provider waterfall:
      1. Groq  (meta-llama/llama-4-scout-17b-16e-instruct) — primary
           → retried once on transient failure (not on 404)
      2. Gemini (LLM_MODEL_GEMINI from settings)            — fallback

    Returns a parsed JSON dict on success, or on total failure:
      { "error": "<message>", "raw_response": "<raw>" }
    """
    last_error: Optional[str] = None
    last_raw:   Optional[str] = None

    def _raw_from_exc(exc: BaseException) -> Optional[str]:
        return getattr(exc, "raw_llm_response", None)

    # 1) Try Groq — retry once on transient errors, bail immediately on 404.
    for attempt in range(2):
        try:
            return extract_with_groq(ocr_text, image_path)
        except Exception as e:
            last_error = str(e)
            last_raw   = _raw_from_exc(e) or last_raw
            if _is_http_404(e.__cause__ or e):
                break  # No point retrying a missing model.
            if attempt == 0:
                time.sleep(2)

    # 2) Groq failed — try Gemini as fallback.
    settings = get_settings()
    if settings.GEMINI_API_KEY:
        for attempt in range(2):
            try:
                return extract_with_gemini(ocr_text, image_path)
            except Exception as e:
                last_error = str(e)
                last_raw   = _raw_from_exc(e) or last_raw
                if _is_http_404(e.__cause__ or e):
                    break
                if attempt == 0:
                    time.sleep(2)

    return {"error": last_error or "All providers failed", "raw_response": last_raw or ""}


# ---------------------------------------------------------------------------
# Post-extraction validation
# ---------------------------------------------------------------------------

def validate_extraction(data: dict[str, Any]) -> list[str]:
    warnings: list[str] = []

    if not data.get("invoice_number"):
        warnings.append("Missing invoice_number")
    if not data.get("invoice_date"):
        warnings.append("Missing invoice_date")

    items = data.get("items") or []
    if not isinstance(items, list) or len(items) == 0:
        warnings.append("items list is empty")

    for it in items if isinstance(items, list) else []:
        if it.get("quantity") is None or it.get("rate") is None:
            warnings.append("One or more items have null quantity or null rate")
            break

    grand_total_raw = data.get("grand_total")
    if grand_total_raw is not None:
        try:
            grand_total = float(grand_total_raw)
            item_sum = sum(
                float(it["total_amount"])
                for it in (items if isinstance(items, list) else [])
                if it.get("total_amount") is not None
            )
            if abs(grand_total - item_sum) > 2:
                warnings.append(
                    f"grand_total ({grand_total}) does not match sum of item "
                    f"total_amounts ({item_sum:.2f}) within ±2 rupees"
                )
        except (TypeError, ValueError):
            pass

    return warnings