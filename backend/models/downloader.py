"""Download manager for HuggingFace model files with progress tracking."""

from __future__ import annotations

import shutil
from pathlib import Path
from threading import Event
from typing import Callable

from backend.logger import get_logger
from backend.paths import MODELS_DIR

log = get_logger(__name__)

DownloadProgressCB = Callable[[float, str], None]  # (percent, stage)


def get_model_dir(model_id: str) -> Path:
    """Return the local storage directory for a model."""
    safe_name = model_id.replace("/", "--")
    return MODELS_DIR / safe_name


def download_hf_model(
    repo_id: str,
    model_id: str,
    progress_cb: DownloadProgressCB | None = None,
    cancel_event: Event | None = None,
    allow_patterns: list[str] | None = None,
    ignore_patterns: list[str] | None = None,
) -> Path:
    """Download a HuggingFace model to local storage.

    Returns the local directory path.
    """
    from huggingface_hub import snapshot_download

    local_dir = get_model_dir(model_id)
    local_dir.mkdir(parents=True, exist_ok=True)

    if progress_cb:
        progress_cb(0, "Starting download...")

    log.info("Downloading model %s from %s → %s", model_id, repo_id, local_dir)

    try:
        snapshot_download(
            repo_id=repo_id,
            local_dir=str(local_dir),
            allow_patterns=allow_patterns,
            ignore_patterns=ignore_patterns or ["*.md", ".gitattributes"],
        )
    except Exception as e:
        log.error("Download failed for %s: %s", repo_id, e)
        raise

    if progress_cb:
        progress_cb(100, "Download complete")

    log.info("Download complete: %s", model_id)
    return local_dir


def remove_model_files(model_id: str) -> None:
    """Remove all local files for a model."""
    local_dir = get_model_dir(model_id)
    if local_dir.exists():
        shutil.rmtree(local_dir)
        log.info("Removed model files: %s", local_dir)


def get_dir_size(path: Path) -> int:
    """Get total size of a directory in bytes."""
    if not path.exists():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
    return total
