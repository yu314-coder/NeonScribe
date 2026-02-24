"""Config management for NeonScribe (config.json).

Device and precision detection is LAZY — torch is only imported
when `get_value("default_device")` (or `load_config()`) is first
called, not when this module is imported. This allows the Nuitka
exe to start and show the UI without bundling torch.
"""

import json
import threading
from typing import Any

from backend.paths import CONFIG_FILE, OUTPUTS_DIR

_lock = threading.Lock()

# ── Lazy detection (deferred until first access) ─────────────

_detected_device: str | None = None
_detected_precision: str | None = None


def _detect_default_device() -> str:
    """Auto-detect the best available device: CUDA > MPS > CPU."""
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda:0"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
    except ImportError:
        pass
    return "cpu"


def _detect_default_precision() -> str:
    """Pick sensible default precision based on device."""
    try:
        import torch
        if torch.cuda.is_available():
            return "fp16"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "fp32"  # MPS fp16 support is limited; fp32 is safest default
    except ImportError:
        pass
    return "fp32"


def _get_detected_device() -> str:
    global _detected_device
    if _detected_device is None:
        _detected_device = _detect_default_device()
    return _detected_device


def _get_detected_precision() -> str:
    global _detected_precision
    if _detected_precision is None:
        _detected_precision = _detect_default_precision()
    return _detected_precision


# ── Defaults with lazy sentinel ──────────────────────────────

_DETECT = object()  # sentinel: "resolve at first access"

DEFAULTS: dict[str, Any] = {
    "output_dir": str(OUTPUTS_DIR),
    "ffmpeg_path": "",
    "default_device": _DETECT,
    "default_precision": _DETECT,
    "default_asr_model": "whisper-large-v3-turbo",
    "default_tts_model": "kokoro-82m",
    "default_beam_size": 5,
    "default_batch_size": 16,
}

_LAZY_RESOLVERS: dict[str, Any] = {
    "default_device": _get_detected_device,
    "default_precision": _get_detected_precision,
}


def _resolve_defaults() -> dict[str, Any]:
    """Return DEFAULTS with all _DETECT sentinels resolved."""
    resolved = {}
    for key, val in DEFAULTS.items():
        if val is _DETECT:
            resolved[key] = _LAZY_RESOLVERS[key]()
        else:
            resolved[key] = val
    return resolved


# ── Public API ───────────────────────────────────────────────

def load_config() -> dict[str, Any]:
    with _lock:
        defaults = _resolve_defaults()
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return {**defaults, **data}
            except (json.JSONDecodeError, OSError):
                pass
        return dict(defaults)


def save_config(data: dict[str, Any]) -> None:
    with _lock:
        defaults = _resolve_defaults()
        merged = {**defaults, **data}
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=2, ensure_ascii=False)


def get_value(key: str) -> Any:
    return load_config().get(key, _resolve_defaults().get(key))


def set_value(key: str, value: Any) -> None:
    cfg = load_config()
    cfg[key] = value
    save_config(cfg)
