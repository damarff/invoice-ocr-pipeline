"""Folder watching module for invoice PDF processing.

Poll-based directory watcher that detects new and modified PDF files
and maintains a processed-files log to avoid re-processing.
"""

import json
import logging
import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)


def load_processed_log(log_path: str) -> Dict[str, float]:
    """Load the processed files log from disk.

    Args:
        log_path: Path to the JSON log file.

    Returns:
        Dictionary mapping filename -> last modification time (epoch).
    """
    path = Path(log_path)
    if not path.exists():
        logger.info("Processed log not found at %s; starting fresh.", log_path)
        return {}
    try:
        with open(path, "r") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            logger.warning("Invalid processed log format; resetting.")
            return {}
        return {k: float(v) for k, v in data.items()}
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        logger.warning("Failed to load processed log: %s; resetting.", exc)
        return {}


def save_processed_log(log_path: str, log_data: Dict[str, float]) -> None:
    """Save the processed files log to disk.

    Args:
        log_path: Path to the JSON log file.
        log_data: Dictionary mapping filename -> last modification time.
    """
    path = Path(log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "w") as f:
            json.dump(log_data, f, indent=2)
        logger.debug("Saved processed log (%d entries).", len(log_data))
    except OSError as exc:
        logger.error("Failed to save processed log: %s", exc)


def scan_pdf_files(directory: str) -> List[Tuple[str, float]]:
    """Scan a directory for PDF files and return their modification times.

    Args:
        directory: Path to the directory to scan.

    Returns:
        List of (filepath, mtime) tuples for each PDF found.
    """
    dir_path = Path(directory)
    if not dir_path.is_dir():
        logger.warning("Directory does not exist: %s", directory)
        return []

    results: List[Tuple[str, float]] = []
    try:
        for entry in dir_path.iterdir():
            if entry.is_file() and entry.suffix.lower() == ".pdf":
                mtime = entry.stat().st_mtime
                results.append((str(entry.resolve()), mtime))
    except PermissionError as exc:
        logger.error("Permission denied scanning directory: %s", exc)
    except OSError as exc:
        logger.error("Error scanning directory: %s", exc)

    return sorted(results, key=lambda x: x[0])


def find_new_and_modified(
    current_files: List[Tuple[str, float]],
    processed_log: Dict[str, float],
) -> List[str]:
    """Compare current file list with processed log to find new/modified files.

    Args:
        current_files: List of (filepath, mtime) from directory scan.
        processed_log: Dict of filename -> mtime from previous runs.

    Returns:
        List of file paths that are new or have been modified.
    """
    to_process: List[str] = []
    for filepath, mtime in current_files:
        filename = Path(filepath).name
        prev_mtime = processed_log.get(filename)
        if prev_mtime is None or mtime > prev_mtime:
            to_process.append(filepath)
    return to_process


def poll_once(
    watch_dir: str,
    processed_log: Dict[str, float],
) -> Tuple[List[str], Dict[str, float]]:
    """Perform one poll of the watched directory.

    Args:
        watch_dir: Directory to watch for PDFs.
        processed_log: Current processed files log.

    Returns:
        Tuple of (list of new/modified file paths, updated processed log).
    """
    current_files = scan_pdf_files(watch_dir)
    new_files = find_new_and_modified(current_files, processed_log)
    # Update log with current state
    updated_log: Dict[str, float] = {}
    for filepath, mtime in current_files:
        updated_log[Path(filepath).name] = mtime
    return new_files, updated_log


def watch_folder(
    watch_dir: str,
    processed_log_path: str,
    callback: Callable[[List[str]], None],
    poll_interval: int = 30,
    stop_flag: Optional[Callable[[], bool]] = None,
) -> None:
    """Poll a folder for new/modified PDFs and invoke a callback.

    Loops indefinitely until stop_flag returns True (if provided).

    Args:
        watch_dir: Directory path to watch.
        processed_log_path: Path for the processed files JSON log.
        callback: Function called with a list of new file paths to process.
        poll_interval: Seconds between polls.
        stop_flag: Optional callable that returns True when watching should stop.
    """
    watch_path = Path(watch_dir)
    watch_path.mkdir(parents=True, exist_ok=True)

    log_path = Path(processed_log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    processed_log = load_processed_log(processed_log_path)

    logger.info(
        "Watching %s for PDF files (polling every %ds)...",
        watch_dir,
        poll_interval,
    )

    while True:
        if stop_flag is not None and stop_flag():
            logger.info("Stop flag set; exiting watch loop.")
            break

        try:
            new_files, updated_log = poll_once(watch_dir, processed_log)
            if new_files:
                logger.info("Found %d new/modified file(s).", len(new_files))
                callback(new_files)
            # Merge processed log
            processed_log.update(updated_log)
            save_processed_log(processed_log_path, processed_log)
        except Exception as exc:
            logger.error("Error during poll cycle: %s", exc)

        if stop_flag is not None and stop_flag():
            logger.info("Stop flag set; exiting watch loop.")
            break

        time.sleep(poll_interval)
