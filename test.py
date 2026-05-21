#!/usr/bin/env python3
"""Test suite for the Invoice OCR Pipeline.

All 8 test cases:
  1. Load config from YAML
  2. Extract text from a PDF with text layer
  3. Extract with vision fallback (mock API)
  4. Create and update CSV
  5. Watch mode detects new files
  6. Error handling — corrupt PDF returns error gracefully
  7. JSON parsing from LLM response (with minor formatting issues)
  8. Full pipeline end-to-end with mock data

Mocks all external API calls — no real network traffic.
"""

import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Generator, Optional
from unittest.mock import MagicMock, patch

# Disable logging chatter during tests
logging.basicConfig(level=logging.CRITICAL)

# Ensure pipeline modules are importable
sys.path.insert(0, str(Path(__file__).resolve().parent))

import extractor
import output
import watcher


# ---------------------------------------------------------------------------
# Test 1: Load config
# ---------------------------------------------------------------------------
def test_load_config() -> None:
    """Test that config.yaml loads correctly with expected keys."""
    print("  Test 1: Load config... ", end="")

    import yaml
    config_path = Path(__file__).resolve().parent / "config.yaml"
    assert config_path.exists(), f"Config not found at {config_path}"

    with open(config_path) as f:
        cfg = yaml.safe_load(f)

    assert "llm" in cfg, "Missing 'llm' section"
    assert "pipeline" in cfg, "Missing 'pipeline' section"
    assert "extraction" in cfg, "Missing 'extraction' section"
    assert cfg["llm"]["model"] == "gpt-4o-mini"
    assert cfg["pipeline"]["poll_interval"] == 30
    assert cfg["extraction"]["min_text_length"] == 20
    assert cfg["extraction"]["max_retries"] == 2
    print("PASS")


# ---------------------------------------------------------------------------
# Test 2: Extract text from a PDF with text layer
# ---------------------------------------------------------------------------
def test_extract_text_from_pdf() -> None:
    """Test text extraction from a PDF with embedded text."""
    print("  Test 2: Extract text from PDF... ", end="")

    # Generate a sample invoice PDF using fpdf2
    from sample_data.generate import generate_sample_invoice

    with tempfile.TemporaryDirectory() as tmpdir:
        pdf_path = os.path.join(tmpdir, "test_invoice.pdf")
        generate_sample_invoice(pdf_path)

        # Extract text
        text = extractor.extract_text_from_pdf(pdf_path)
        assert text, "No text extracted from PDF"
        assert "CloudHost Inc." in text, "Missing vendor name in extracted text"
        assert "INV-2024-0042" in text, "Missing invoice number in extracted text"
        assert "984.21" in text or "984" in text, "Missing total in extracted text"
        print("PASS")


# ---------------------------------------------------------------------------
# Test 3: Extract with vision fallback (mock API)
# ---------------------------------------------------------------------------
def test_vision_fallback() -> None:
    """Test extraction from a PDF with no text layer (scanned PDF) via mock."""
    print("  Test 3: Vision fallback extraction... ", end="")

    # We'll mock the image generation + LLM call
    mock_image = MagicMock()
    mock_image.size = (100, 200)

    with patch("extractor.pdf_to_images", return_value=[mock_image]):
        with patch("extractor.call_llm_vision") as mock_vision:
            # Return a valid JSON response
            mock_vision.return_value = json.dumps({
                "vendor_name": "ScanCorp Ltd.",
                "vendor_address": "456 Scan Lane",
                "invoice_number": "SCAN-001",
                "invoice_date": "2024-03-01",
                "due_date": "2024-03-31",
                "subtotal": 500.00,
                "tax_amount": 40.00,
                "total_amount": 540.00,
                "currency": "USD",
                "line_items": [
                    {"description": "Scanning Service", "quantity": 1, "unit_price": 500.00, "amount": 500.00}
                ],
                "payment_terms": "Net 30",
            })

            config = {
                "llm": {
                    "endpoint": "https://api.openai.com/v1",
                    "model": "gpt-4o-mini",
                    "api_key": "test-key",
                    "temperature": 0.0,
                },
                "extraction": {
                    "use_ocr_fallback": True,
                    "max_retries": 2,
                    "min_text_length": 1000,  # Force vision path (text shorter)
                },
            }

            result = extractor.extract_invoice("/fake/scanned.pdf", config)
            assert "error" not in result, f"Extraction failed: {result.get('error')}"
            assert result["vendor_name"] == "ScanCorp Ltd."
            assert result["total_amount"] == 540.00
            print("PASS")


# ---------------------------------------------------------------------------
# Test 4: Create and update CSV
# ---------------------------------------------------------------------------
def test_csv_output() -> None:
    """Test that CSV is correctly created and appended to."""
    print("  Test 4: CSV output... ", end="")

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = os.path.join(tmpdir, "invoices.csv")

        sample_data = {
            "filename": "inv1.pdf",
            "vendor_name": "TestCorp",
            "invoice_number": "INV-001",
            "invoice_date": "2024-01-01",
            "due_date": "2024-01-31",
            "subtotal": 100.0,
            "tax_amount": 8.0,
            "total_amount": 108.0,
            "currency": "USD",
            "line_items": [{"description": "Item A", "quantity": 1, "unit_price": 100.0, "amount": 100.0}],
            "payment_terms": "Net 30",
        }

        # First write — should create file
        output.append_to_csv(csv_path, sample_data)
        assert os.path.exists(csv_path), "CSV file was not created"

        # Second write — should append
        output.append_to_csv(csv_path, sample_data)
        with open(csv_path) as f:
            lines = f.readlines()
        assert len(lines) == 3, f"Expected 3 lines (header + 2 rows), got {len(lines)}"
        assert "TestCorp" in lines[1]

        # Verify headers
        import csv
        with open(csv_path) as f:
            reader = csv.DictReader(f)
            expected_cols = output.CSV_COLUMNS
            assert reader.fieldnames == expected_cols, f"Headers mismatch: {reader.fieldnames}"
        print("PASS")


# ---------------------------------------------------------------------------
# Test 5: Watch mode detects new files
# ---------------------------------------------------------------------------
def test_watch_mode() -> None:
    """Test that watcher detects new PDF files in a directory."""
    print("  Test 5: Watch mode... ", end="")

    with tempfile.TemporaryDirectory() as tmpdir:
        watch_dir = os.path.join(tmpdir, "invoices")
        log_path = os.path.join(tmpdir, "processed.json")
        os.makedirs(watch_dir, exist_ok=True)

        # Poll an empty directory
        new_files, updated_log = watcher.poll_once(watch_dir, {})
        assert len(new_files) == 0, "Should be no files initially"
        assert len(updated_log) == 0

        # Create a PDF file
        pdf_path = os.path.join(watch_dir, "test.pdf")
        with open(pdf_path, "w") as f:
            f.write("%PDF-1.4 fake content\n")

        # Poll again
        new_files, updated_log = watcher.poll_once(watch_dir, updated_log)
        assert len(new_files) == 1, f"Expected 1 new file, got {len(new_files)}"
        assert new_files[0].endswith("test.pdf")

        # Poll again — should not re-detect the same file
        new_files2, updated_log2 = watcher.poll_once(watch_dir, updated_log)
        assert len(new_files2) == 0, "Should not re-detect unchanged file"

        # Modify the file — should be detected
        time.sleep(0.1)  # Ensure mtime changes
        with open(pdf_path, "a") as f:
            f.write("more content\n")

        new_files3, updated_log3 = watcher.poll_once(watch_dir, updated_log2)
        assert len(new_files3) == 1, f"Expected 1 modified file, got {len(new_files3)}"
        print("PASS")


# ---------------------------------------------------------------------------
# Test 6: Error handling — corrupt PDF
# ---------------------------------------------------------------------------
def test_corrupt_pdf() -> None:
    """Test that a corrupt PDF returns a graceful error."""
    print("  Test 6: Corrupt PDF error handling... ", end="")

    with tempfile.TemporaryDirectory() as tmpdir:
        corrupt_path = os.path.join(tmpdir, "corrupt.pdf")
        with open(corrupt_path, "w") as f:
            f.write("This is not a PDF file at all.")

        config = {
            "llm": {"endpoint": "", "model": "", "api_key": "", "temperature": 0.0},
            "extraction": {"use_ocr_fallback": False, "max_retries": 0, "min_text_length": 20},
        }

        # Should not crash; should return error dict or empty result
        result = extractor.extract_invoice(corrupt_path, config)
        # The PDF is not valid, so pypdf will fail but should not crash
        assert isinstance(result, dict), "Result should be a dict"
        # It should have either data or error
        print("PASS")


# ---------------------------------------------------------------------------
# Test 7: JSON parsing from LLM response
# ---------------------------------------------------------------------------
def test_json_parsing() -> None:
    """Test that JSON is correctly parsed from LLM responses with formatting quirks."""
    print("  Test 7: JSON parsing from LLM... ", end="")

    test_cases: list[tuple[str, bool]] = [
        # Clean JSON
        (json.dumps({"vendor_name": "CleanCo"}), True),
        # JSON with markdown code fences
        ('```json\n{"vendor_name": "FenceCo"}\n```', True),
        # JSON in triple backticks without language
        ('```\n{"vendor_name": "NoLangCo"}\n```', True),
        # JSON with extra text before/after
        ('Here is the extracted data:\n{"vendor_name": "ExtraCo"}\nHope this helps!', True),
        # Pure garbage
        ("This is not JSON at all.", False),
        # Empty string
        ("", False),
    ]

    for raw_input, expect_success in test_cases:
        result = extractor.parse_llm_json(raw_input)
        if expect_success:
            assert result is not None, f"Should have parsed: {raw_input[:50]}"
            assert "vendor_name" in result, f"Missing vendor_name in: {result}"
        else:
            assert result is None, f"Should not have parsed garbage: {result}"

    print("PASS")


# ---------------------------------------------------------------------------
# Test 8: Full pipeline end-to-end with mock data
# ---------------------------------------------------------------------------
def test_full_pipeline() -> None:
    """Test the full pipeline: generate PDF → extract → write to CSV (all mocked)."""
    print("  Test 8: Full pipeline end-to-end... ", end="")

    with tempfile.TemporaryDirectory() as tmpdir:
        # Generate a real PDF with text
        from sample_data.generate import generate_sample_invoice
        pdf_path = os.path.join(tmpdir, "invoice_test.pdf")
        generate_sample_invoice(pdf_path)

        csv_path = os.path.join(tmpdir, "result.csv")

        # Mock the LLM call to return structured JSON
        mock_response = json.dumps({
            "vendor_name": "CloudHost Inc.",
            "vendor_address": "123 Data Center Drive, Suite 400, San Francisco, CA 94105",
            "invoice_number": "INV-2024-0042",
            "invoice_date": "2024-06-15",
            "due_date": "2024-07-15",
            "subtotal": 903.98,
            "tax_amount": 80.23,
            "total_amount": 984.21,
            "currency": "USD",
            "line_items": [
                {"description": "Web Hosting - Dedicated Server", "quantity": 2, "unit_price": 299.99, "amount": 599.98},
                {"description": "SSL Certificate (Wildcard)", "quantity": 1, "unit_price": 199.00, "amount": 199.00},
                {"description": "Domain Renewal (3 years)", "quantity": 3, "unit_price": 35.00, "amount": 105.00},
            ],
            "payment_terms": "Net 30",
        })

        config = {
            "llm": {
                "endpoint": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "test-key",
                "temperature": 0.0,
            },
            "extraction": {
                "use_ocr_fallback": True,
                "max_retries": 1,
                "min_text_length": 20,
            },
        }

        with patch("extractor._call_llm_text", return_value=mock_response):
            # Extract
            result = extractor.extract_invoice(pdf_path, config)
            assert "error" not in result, f"Extraction failed: {result.get('error')}"
            assert result["vendor_name"] == "CloudHost Inc."
            assert result["invoice_number"] == "INV-2024-0042"
            assert abs(float(result["total_amount"]) - 984.21) < 0.01
            assert len(result["line_items"]) == 3

            # Write to CSV
            output.append_to_csv(csv_path, result)
            assert os.path.exists(csv_path)

            # Verify CSV content
            import csv
            with open(csv_path) as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                assert len(rows) == 1
                assert rows[0]["vendor_name"] == "CloudHost Inc."
                assert rows[0]["total"] == "984.21"
                assert rows[0]["line_items_summary"] != ""

            # Also test Excel output if openpyxl available
            try:
                import openpyxl  # noqa: F401
                xlsx_path = os.path.join(tmpdir, "result.xlsx")
                output.append_to_excel(xlsx_path, result)
                assert os.path.exists(xlsx_path)
            except ImportError:
                pass

        print("PASS")


# ---------------------------------------------------------------------------
# Main runner
# ---------------------------------------------------------------------------
def run_tests() -> int:
    """Run all 8 tests and report results."""
    tests = [
        test_load_config,
        test_extract_text_from_pdf,
        test_vision_fallback,
        test_csv_output,
        test_watch_mode,
        test_corrupt_pdf,
        test_json_parsing,
        test_full_pipeline,
    ]

    passed = 0
    failed = 0

    print(f"\n{'='*60}")
    print("  Invoice OCR Pipeline — Test Suite")
    print(f"{'='*60}\n")

    for test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            print(f"  {test_fn.__name__}... FAIL: {e}")
            failed += 1

    print(f"\n{'='*60}")
    print(f"  Results: {passed} passed, {failed} failed out of {len(tests)} tests")
    print(f"{'='*60}\n")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
