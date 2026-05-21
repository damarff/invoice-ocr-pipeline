"""Generate a sample invoice PDF for testing purposes.

Uses fpdf2 to create a realistic-looking invoice PDF with embedded text.
"""

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def generate_sample_invoice(output_path: str) -> str:
    """Generate a sample invoice PDF with realistic data.

    Args:
        output_path: Path where the PDF will be written.

    Returns:
        The absolute path to the generated PDF.
    """
    try:
        from fpdf import FPDF
    except ImportError:
        logger.error("fpdf2 is required. Install with: pip install fpdf2")
        raise

    pdf = FPDF()
    pdf.add_page()

    # Header
    pdf.set_font("Helvetica", "B", 24)
    pdf.set_text_color(41, 128, 185)
    pdf.cell(0, 15, "CloudHost Inc.", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 6, "123 Data Center Drive, Suite 400", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "San Francisco, CA 94105, United States", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Phone: (415) 555-0199 | Email: billing@cloudhost.example.com", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    # Divider
    pdf.set_draw_color(41, 128, 185)
    pdf.set_line_width(0.5)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(6)

    # Invoice details
    pdf.set_font("Courier", "", 10)
    pdf.set_text_color(0, 0, 0)

    details = [
        ("Invoice Number:", "INV-2024-0042"),
        ("Invoice Date:", "2024-06-15"),
        ("Due Date:", "2024-07-15"),
        ("Payment Terms:", "Net 30"),
        ("Currency:", "USD"),
    ]
    for label, value in details:
        pdf.set_font("Courier", "B", 10)
        pdf.cell(50, 7, label, align="R")
        pdf.set_font("Courier", "", 10)
        pdf.cell(0, 7, f"  {value}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Bill To
    pdf.set_font("Courier", "B", 10)
    pdf.cell(0, 7, "Bill To:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Courier", "", 10)
    pdf.cell(0, 6, "  Acme Corp.", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "  456 Market Street", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "  New York, NY 10001", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    # Line items table header
    pdf.set_font("Courier", "B", 9)
    pdf.set_fill_color(230, 240, 250)
    pdf.cell(80, 8, "  Description", border=1, fill=True)
    pdf.cell(20, 8, "Qty", border=1, align="C", fill=True)
    pdf.cell(30, 8, "Unit Price", border=1, align="C", fill=True)
    pdf.cell(30, 8, "Amount", border=1, align="R", fill=True)
    pdf.ln()

    # Line items
    pdf.set_font("Courier", "", 9)
    items = [
        ("Web Hosting - Dedicated Server", "2", "299.99", "599.98"),
        ("SSL Certificate (Wildcard)", "1", "199.00", "199.00"),
        ("Domain Renewal (3 years)", "3", "35.00", "105.00"),
    ]

    for desc, qty, uprice, amt in items:
        pdf.cell(80, 7, f"  {desc}", border=1)
        pdf.cell(20, 7, qty, border=1, align="C")
        pdf.cell(30, 7, f"${uprice}", border=1, align="C")
        pdf.cell(30, 7, f"${amt}", border=1, align="R")
        pdf.ln()

    # Totals
    pdf.ln(4)
    pdf.set_font("Courier", "", 10)
    totals = [
        ("Subtotal:", "$903.98"),
        ("Tax (8.875%):", "$80.23"),
    ]
    for label, value in totals:
        pdf.cell(130, 7, "")
        pdf.set_font("Courier", "B", 10)
        pdf.cell(30, 7, label, align="R")
        pdf.set_font("Courier", "", 10)
        pdf.cell(30, 7, value, align="R", new_x="LMARGIN", new_y="NEXT")

    # Total (bold)
    pdf.ln(2)
    pdf.set_draw_color(41, 128, 185)
    pdf.line(140, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(2)
    pdf.cell(130, 8, "")
    pdf.set_font("Courier", "B", 12)
    pdf.set_text_color(41, 128, 185)
    pdf.cell(30, 8, "Total Due:", align="R")
    pdf.cell(30, 8, "$984.21", align="R", new_x="LMARGIN", new_y="NEXT")

    # Footer
    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(150, 150, 150)
    pdf.cell(0, 5, "Thank you for your business!", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 5, "Payment due within 30 days. Late payments subject to 1.5% monthly interest.", align="C")

    pdf.output(output_path)
    abs_path = str(Path(output_path).resolve())
    logger.info("Generated sample invoice PDF: %s", abs_path)
    return abs_path
