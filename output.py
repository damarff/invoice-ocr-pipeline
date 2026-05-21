"""Output handling module for invoice OCR pipeline.

Appends extracted invoice data to CSV files, with optional Excel output.
"""

import csv
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Canonical column order for CSV output
CSV_COLUMNS: List[str] = [
    "filename",
    "vendor_name",
    "invoice_number",
    "invoice_date",
    "due_date",
    "subtotal",
    "tax",
    "total",
    "currency",
    "line_items_summary",
    "confidence",
]


def _summarize_line_items(data: Dict[str, Any]) -> str:
    """Create a short summary of line items for CSV output.

    Args:
        data: Extracted invoice data.

    Returns:
        String summary e.g. "3 items: Web Hosting, SSL Cert, Domain Renewal"
    """
    items = data.get("line_items")
    if not items or not isinstance(items, list):
        return ""

    descriptions = []
    for item in items:
        desc = item.get("description", "")
        if desc:
            descriptions.append(desc)

    if not descriptions:
        return f"{len(items)} item(s)"

    if len(descriptions) <= 3:
        return f"{len(items)} items: {', '.join(descriptions)}"
    return f"{len(items)} items: {', '.join(descriptions[:3])}, ..."


def _row_from_data(data: Dict[str, Any]) -> Dict[str, str]:
    """Convert an extraction result dict to a CSV row dict.

    Args:
        data: Extracted invoice data dictionary.

    Returns:
        Dict with keys matching CSV_COLUMNS.
    """
    return {
        "filename": data.get("filename", Path(data.get("filepath", "")).name),
        "vendor_name": str(data.get("vendor_name", "") or ""),
        "invoice_number": str(data.get("invoice_number", "") or ""),
        "invoice_date": str(data.get("invoice_date", "") or ""),
        "due_date": str(data.get("due_date", "") or ""),
        "subtotal": str(data.get("subtotal", "") or ""),
        "tax": str(data.get("tax_amount", "") or ""),
        "total": str(data.get("total_amount", "") or ""),
        "currency": str(data.get("currency", "") or ""),
        "line_items_summary": _summarize_line_items(data),
        "confidence": "high" if "error" not in data else "low",
    }


def append_to_csv(
    csv_path: str,
    data: Dict[str, Any],
    columns: Optional[List[str]] = None,
) -> None:
    """Append extracted invoice data to a CSV file.

    Creates the file with headers if it does not exist.

    Args:
        csv_path: Path to the CSV file.
        data: Extracted invoice data dictionary.
        columns: Column order list; defaults to CSV_COLUMNS.
    """
    if columns is None:
        columns = CSV_COLUMNS

    path = Path(csv_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = path.exists()

    row = _row_from_data(data)

    try:
        with open(path, "a", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            if not file_exists:
                writer.writeheader()
                logger.info("Created CSV file: %s", csv_path)
            writer.writerow(row)
            logger.info("Appended row to CSV: %s", csv_path)
    except OSError as exc:
        logger.error("Failed to write to CSV %s: %s", csv_path, exc)


def append_to_excel(
    xlsx_path: str,
    data: Dict[str, Any],
    columns: Optional[List[str]] = None,
) -> None:
    """Append extracted invoice data to an Excel file.

    Creates the file with headers if it does not exist.

    Args:
        xlsx_path: Path to the Excel (.xlsx) file.
        data: Extracted invoice data dictionary.
        columns: Column order list; defaults to CSV_COLUMNS.
    """
    if columns is None:
        columns = CSV_COLUMNS

    try:
        import openpyxl
    except ImportError:
        logger.warning("openpyxl not installed; cannot write Excel file.")
        return

    path = Path(xlsx_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    row = _row_from_data(data)

    try:
        if path.exists():
            wb = openpyxl.load_workbook(path)
            ws = wb.active
        else:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Invoices"
            ws.append(columns)
            logger.info("Created Excel file: %s", xlsx_path)

        ws.append([row.get(col, "") for col in columns])
        wb.save(path)
        logger.info("Appended row to Excel: %s", xlsx_path)
    except Exception as exc:
        logger.error("Failed to write to Excel %s: %s", xlsx_path, exc)


def append_invoice(
    output_path: str,
    data: Dict[str, Any],
) -> None:
    """Append invoice data to the appropriate output format based on extension.

    Args:
        output_path: Path to output file (.csv or .xlsx).
        data: Extracted invoice data dictionary.
    """
    ext = Path(output_path).suffix.lower()
    if ext == ".xlsx":
        append_to_excel(output_path, data)
    else:
        append_to_csv(output_path, data)
