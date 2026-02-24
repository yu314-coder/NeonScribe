"""Job history persistence for NeonScribe."""

import json
import threading
from typing import Any

from backend.paths import HISTORY_FILE
from backend.logger import get_logger

log = get_logger(__name__)
_lock = threading.Lock()


def load_history() -> list[dict[str, Any]]:
    """Load job history from disk."""
    with _lock:
        if HISTORY_FILE.exists():
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                log.warning("Failed to load history: %s", e)
        return []


def save_history(records: list[dict[str, Any]]) -> None:
    """Save full history to disk."""
    with _lock:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2, ensure_ascii=False)


def append_record(record: dict[str, Any]) -> None:
    """Append a single job record to history."""
    records = load_history()
    records.insert(0, record)  # newest first
    # Keep max 500 records
    if len(records) > 500:
        records = records[:500]
    save_history(records)


def clear_history() -> None:
    """Clear all history."""
    save_history([])
