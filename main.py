#!/usr/bin/env python3
"""Invoice OCR Pipeline — CLI entry point.

Extracts structured data from PDF invoices using LLM vision/text extraction
and appends results to a CSV or Excel spreadsheet.

Usage:
    python main.py --file invoice.pdf
    python main.py --watch invoices/
    python main.py --file *.pdf --output data/invoices.csv
"""

import argparse
import glob
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

import extractor
import output
import watcher

logger = logging.getLogger(__name__)


def setup_logging(verbose: bool = False) -> None:
    """Configure logging for the pipeline.

    Args:
        verbose: If True, set log level to DEBUG; otherwise INFO.
    """
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    """Load the YAML configuration file.

    Args:
        config_path: Path to the config YAML file.

    Returns:
        Parsed configuration dictionary.
    """
    path = Path(config_path)
    if not path.exists():
        logger.warning("Config file not found: %s; using defaults.", config_path)
        return {
            "llm": {
                "endpoint": "https://api.openai.com/v1",
                "model": "gpt-4o-mini",
                "api_key": "${LLM_API_KEY}",
                "temperature": 0.0,
            },
            "pipeline": {
                "input_dir": "invoices/",
                "output_file": "data/invoices.csv",
                "poll_interval": 30,
                "processed_log": "data/processed_files.json",
                "backup_extracted_images": False,
            },
            "extraction": {
                "use_ocr_fallback": True,
                "max_retries": 2,
                "min_text_length": 20,
            },
        }

    with open(path, "r") as f:
        cfg = yaml.safe_load(f)
    logger.info("Loaded config from %s", config_path)
    return cfg


def process_single_file(
    file_path: str,
    cfg: Dict[str, Any],
) -> Dict[str, Any]:
    """Extract data from a single invoice PDF.

    Args:
        file_path: Path to the PDF file.
        cfg: Pipeline configuration.

    Returns:
        Extracted invoice data dictionary.
    """
    pdf_path = Path(file_path)
    if not pdf_path.exists():
        logger.error("File not found: %s", file_path)
        return {"error": f"File not found: {file_path}", "filename": pdf_path.name}

    if pdf_path.suffix.lower() != ".pdf":
        logger.warning("File is not a PDF: %s", file_path)

    logger.info("Processing: %s", file_path)
    data = extractor.extract_invoice(str(pdf_path.resolve()), cfg)

    if "error" in data:
        logger.error("Extraction failed for %s: %s", file_path, data["error"])
    else:
        logger.info(
            "Extracted: %s | Vendor: %s | Total: %s %s",
            data.get("invoice_number", "N/A"),
            data.get("vendor_name", "N/A"),
            data.get("currency", ""),
            data.get("total_amount", "N/A"),
        )

    return data


def process_file_list(
    file_paths: List[str],
    cfg: Dict[str, Any],
    output_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Process multiple PDF files and optionally append results to output.

    Args:
        file_paths: List of PDF file paths.
        cfg: Pipeline configuration.
        output_path: Optional output file path (CSV/Excel).

    Returns:
        List of extraction result dictionaries.
    """
    results: List[Dict[str, Any]] = []
    for file_path in file_paths:
        data = process_single_file(file_path, cfg)
        results.append(data)

        # Write to output if specified
        if output_path and "error" not in data:
            output.append_invoice(output_path, data)
        elif output_path and "error" in data:
            logger.warning("Skipping output write for failed extraction: %s", file_path)

    return results


def watch_and_process(
    watch_dir: str,
    cfg: Dict[str, Any],
    output_path: Optional[str] = None,
    poll_interval: Optional[int] = None,
    processed_log_path: Optional[str] = None,
) -> None:
    """Watch a directory and process new/modified PDFs as they appear.

    Args:
        watch_dir: Directory to watch.
        cfg: Pipeline configuration.
        output_path: Optional output file path.
        poll_interval: Polling interval in seconds (overrides config).
        processed_log_path: Path for processed files log (overrides config).
    """
    pipeline_cfg = cfg.get("pipeline", {})

    if poll_interval is None:
        poll_interval = pipeline_cfg.get("poll_interval", 30)
    if processed_log_path is None:
        processed_log_path = pipeline_cfg.get("processed_log", "data/processed_files.json")
    if output_path is None:
        output_path = pipeline_cfg.get("output_file", "data/invoices.csv")

    def callback(file_paths: List[str]) -> None:
        """Callback invoked by watcher when new files are found."""
        logger.info("Processing %d new/modified file(s)...", len(file_paths))
        for fp in file_paths:
            data = process_single_file(fp, cfg)
            if "error" not in data and output_path:
                output.append_invoice(output_path, data)

    watcher.watch_folder(
        watch_dir=watch_dir,
        processed_log_path=processed_log_path,
        callback=callback,
        poll_interval=poll_interval,
    )


def main() -> None:
    """CLI entry point. Parses arguments and dispatches to the correct mode."""
    parser = argparse.ArgumentParser(
        description="Invoice OCR Pipeline — Extract structured data from PDF invoices.",
    )
    parser.add_argument(
        "--file",
        "-f",
        type=str,
        help="Path to a PDF file or glob pattern (e.g., '*.pdf').",
    )
    parser.add_argument(
        "--watch",
        "-w",
        type=str,
        help="Watch a directory for new PDF files.",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default=None,
        help="Output CSV or Excel file path (default from config).",
    )
    parser.add_argument(
        "--config",
        "-c",
        type=str,
        default="config.yaml",
        help="Path to config YAML file (default: config.yaml).",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose (DEBUG) logging.",
    )

    args = parser.parse_args()
    setup_logging(args.verbose)

    cfg = load_config(args.config)
    output_path = args.output or cfg.get("pipeline", {}).get("output_file")

    if args.watch:
        # Watch mode
        watch_and_process(
            watch_dir=args.watch,
            cfg=cfg,
            output_path=output_path,
        )
    elif args.file:
        # Single file or glob mode
        files = sorted(glob.glob(args.file))
        if not files:
            logger.error("No files matched pattern: %s", args.file)
            sys.exit(1)

        results = process_file_list(files, cfg, output_path)

        # Summary
        successes = sum(1 for r in results if "error" not in r)
        failures = sum(1 for r in results if "error" in r)
        logger.info(
            "Done. Processed %d file(s): %d succeeded, %d failed.",
            len(results),
            successes,
            failures,
        )

        if output_path:
            logger.info("Results appended to: %s", output_path)
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
