"""PDF invoice extraction module.

Handles extracting structured data from PDF invoices using:
  1. Direct text extraction for PDFs with embedded text layers.
  2. OCR via LLM vision API for scanned PDFs (no text layer).
"""

import base64
import io
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from PIL import Image
from pypdf import PdfReader

logger = logging.getLogger(__name__)


def _load_config() -> Dict[str, Any]:
    """Load YAML config from the pipeline root directory."""
    try:
        import yaml
    except ImportError:
        yaml = None  # type: ignore[assignment]
    config_path = Path(__file__).resolve().parent / "config.yaml"
    if yaml:
        with open(config_path, "r") as f:
            return yaml.safe_load(f)
    # Minimal fallback if pyyaml not installed
    import json
    import os

    return {
        "llm": {
            "endpoint": os.getenv("LLM_ENDPOINT", "https://api.openai.com/v1"),
            "model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
            "api_key": os.getenv("LLM_API_KEY", ""),
            "temperature": 0.0,
        },
        "extraction": {
            "use_ocr_fallback": True,
            "max_retries": 2,
            "min_text_length": 20,
        },
    }


def resolve_api_key(config: Dict[str, Any]) -> str:
    """Resolve the API key, supporting ${ENV_VAR} syntax."""
    raw_key = config.get("llm", {}).get("api_key", "")
    match = re.match(r"\$\{(\w+)\}", str(raw_key))
    if match:
        import os

        return os.getenv(match.group(1), "")
    return str(raw_key)


def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract raw text from a PDF using its embedded text layer.

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        Extracted text as a string, or empty string if extraction fails.
    """
    try:
        reader = PdfReader(pdf_path)
        text_parts: list[str] = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        return "\n".join(text_parts).strip()
    except Exception as exc:
        logger.warning("Failed to extract text from PDF: %s", exc)
        return ""


def encode_image(image: Image.Image) -> str:
    """Encode a PIL Image to a base64 data URI (JPEG)."""
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return base64.b64encode(buffer.getvalue()).decode("utf-8")


def pdf_to_images(pdf_path: str) -> list[Image.Image]:
    """Convert PDF pages to PIL Image objects.

    Requires pdf2image (poppler-utils must be installed on the system).

    Args:
        pdf_path: Path to the PDF file.

    Returns:
        List of PIL Image objects, one per page.
    """
    try:
        from pdf2image import convert_from_path

        images = convert_from_path(pdf_path, fmt="jpeg", jpegopt={"quality": 85})
        if images:
            logger.info("Converted %d pages from %s", len(images), pdf_path)
            return images
        logger.warning("No images generated from %s", pdf_path)
        return []
    except ImportError:
        logger.error("pdf2image not installed; cannot convert PDF to images.")
        return []
    except Exception as exc:
        logger.error("Failed to convert PDF to images: %s", exc)
        return []


def call_llm_vision(
    images: list[Image.Image],
    config: Dict[str, Any],
    prompt: str,
    retry: bool = False,
) -> str:
    """Send image(s) to an OpenAI-compatible vision API and return raw response.

    Args:
        images: List of PIL Image objects to analyze.
        config: Pipeline configuration dictionary.
        prompt: Text prompt to send alongside images.
        retry: If True, use the stricter retry prompt.

    Returns:
        Raw text response from the LLM.
    """
    endpoint = config["llm"]["endpoint"].rstrip("/") + "/chat/completions"
    model = config["llm"]["model"]
    temperature = config["llm"].get("temperature", 0.0)
    api_key = resolve_api_key(config)

    if not api_key:
        logger.warning("No API key configured; returning mock response.")
        return _mock_vision_response()

    strict_prompt = (
        prompt
        if not retry
        else (
            prompt
            + "\n\nIMPORTANT: Return ONLY valid JSON. No markdown fences, no extra text. "
            "The response must start with { and end with }."
        )
    )

    # Build content array
    content: list[dict] = [{"type": "text", "text": strict_prompt}]
    for img in images:
        b64 = encode_image(img)
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            }
        )

    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": content,
            }
        ],
        "temperature": temperature,
    }

    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.error("LLM vision API call failed: %s", exc)
        return ""


def _mock_vision_response() -> str:
    """Return a mock JSON response for testing without API access."""
    return json.dumps(
        {
            "vendor_name": "Mock Vendor Inc.",
            "vendor_address": "123 Test St, Test City, TC 12345",
            "invoice_number": "INV-MOCK-001",
            "invoice_date": "2024-01-15",
            "due_date": "2024-02-14",
            "subtotal": 1000.00,
            "tax_amount": 80.00,
            "total_amount": 1080.00,
            "currency": "USD",
            "line_items": [
                {
                    "description": "Mock Service A",
                    "quantity": 2,
                    "unit_price": 250.00,
                    "amount": 500.00,
                },
                {
                    "description": "Mock Service B",
                    "quantity": 1,
                    "unit_price": 500.00,
                    "amount": 500.00,
                },
            ],
            "payment_terms": "Net 30",
        }
    )


def parse_llm_json(raw: str) -> Optional[Dict[str, Any]]:
    """Parse JSON from an LLM response, handling markdown fences and minor issues.

    Args:
        raw: Raw text response from the LLM.

    Returns:
        Parsed dictionary, or None if parsing fails.
    """
    if not raw:
        return None

    # Remove markdown code fences
    cleaned = re.sub(r"```(?:json)?\s*", "", raw).strip()

    # Find the first { and last }
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        logger.warning("No JSON object found in LLM response.")
        return None

    json_str = cleaned[start : end + 1]

    try:
        result = json.loads(json_str)
        if isinstance(result, dict):
            return result
        logger.warning("Parsed JSON is not a dict: %s", type(result))
        return None
    except json.JSONDecodeError as exc:
        logger.warning("JSON parsing failed: %s", exc)
        return None


def extract_invoice(pdf_path: str, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extract structured data from an invoice PDF.

    Works in two modes:
      1. Text extraction: For PDFs with embedded text, extract directly.
      2. Vision extraction: For scanned PDFs (no/minimal text), convert pages
         to images and send to an LLM vision API.

    Args:
        pdf_path: Path to the PDF invoice file.
        config: Pipeline configuration; loaded from config.yaml if None.

    Returns:
        Dictionary with extracted invoice data, or an error dict.
    """
    if config is None:
        config = _load_config()

    extraction_config = config.get("extraction", {})
    max_retries = extraction_config.get("max_retries", 2)
    min_text_length = extraction_config.get("min_text_length", 20)
    use_ocr_fallback = extraction_config.get("use_ocr_fallback", True)

    logger.info("Processing invoice: %s", pdf_path)

    # Step 1: Try direct text extraction
    text = extract_text_from_pdf(pdf_path)
    has_text_layer = len(text) >= min_text_length

    prompt = (
        "Extract the following from this invoice in JSON: vendor_name, vendor_address, "
        "invoice_number, invoice_date, due_date, subtotal, tax_amount, total_amount, "
        "currency, line_items (array of {description, quantity, unit_price, amount}), "
        "payment_terms. Return valid JSON only."
    )

    raw_response: Optional[str] = None

    if has_text_layer and use_ocr_fallback:
        # Send text-based prompt to LLM (non-vision) if we have text
        logger.info("Using text-based LLM extraction for %s", pdf_path)
        raw_response = _call_llm_text(text, prompt, config)
    elif not has_text_layer and use_ocr_fallback:
        # Convert to images and use vision API
        logger.info("Using vision-based LLM extraction for %s (scanned PDF)", pdf_path)
        images = pdf_to_images(pdf_path)
        if images:
            raw_response = call_llm_vision(images, config, prompt, retry=False)
        else:
            logger.warning("No images produced for %s", pdf_path)
    elif has_text_layer and not use_ocr_fallback:
        # Text mode only
        raw_response = _call_llm_text(text, prompt, config)
    else:
        logger.error("No extraction method available for %s", pdf_path)
        return {"error": "No extraction method available", "filename": pdf_path}

    # Parse response with retries
    result = parse_llm_json(raw_response or "")
    if result is None and max_retries > 0:
        logger.info("Retrying LLM extraction for %s (attempt 2)", pdf_path)
        if not has_text_layer and use_ocr_fallback:
            images = pdf_to_images(pdf_path)
            if images:
                raw_response = call_llm_vision(images, config, prompt, retry=True)
        else:
            raw_response = _call_llm_text(text, prompt + " Return ONLY valid JSON.", config)
        result = parse_llm_json(raw_response or "")

    if result is None:
        return {
            "error": "Failed to extract data after retries",
            "filename": pdf_path,
        }

    result["filename"] = Path(pdf_path).name
    result["filepath"] = str(Path(pdf_path).resolve())
    return result


def _call_llm_text(text: str, prompt: str, config: Dict[str, Any]) -> str:
    """Send extracted text to LLM for structured extraction (non-vision)."""
    endpoint = config["llm"]["endpoint"].rstrip("/") + "/chat/completions"
    model = config["llm"]["model"]
    temperature = config["llm"].get("temperature", 0.0)
    api_key = resolve_api_key(config)

    if not api_key:
        logger.warning("No API key configured; returning mock response.")
        return _mock_vision_response()

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a precise invoice data extraction assistant."},
            {"role": "user", "content": f"{prompt}\n\nInvoice text:\n{text}"},
        ],
        "temperature": temperature,
    }

    try:
        response = requests.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=120,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.error("LLM text API call failed: %s", exc)
        return ""
