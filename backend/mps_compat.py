"""MPS (Apple Metal) compatibility patches for NeonScribe.

Applies monkey-patches to libraries that don't natively support MPS,
particularly OpenAI Whisper's DTW function which calls .double() (float64)
on MPS tensors — something the MPS backend does not support.

Also provides a tqdm wrapper for capturing Whisper's internal progress.
"""

from __future__ import annotations

import os
import time
import warnings
from typing import Any, Callable

from backend.logger import get_logger

log = get_logger(__name__)

_patched = False


def ensure_mps_compat() -> None:
    """Apply all MPS compatibility patches. Safe to call multiple times."""
    global _patched
    if _patched:
        return
    _patched = True

    # Enable MPS fallback for ops not yet implemented in Metal
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

    _patch_whisper_dtw()


def _patch_whisper_dtw() -> None:
    """Patch whisper.timing.dtw to handle MPS tensors.

    The original dtw() calls `x.double().cpu().numpy()` which fails on MPS
    because MPS doesn't support float64. We fix this by moving the tensor
    to CPU *before* calling .double().
    """
    try:
        import whisper.timing as timing
        import torch
        import numpy as np

        _original_dtw_cpu = timing.dtw_cpu  # numba-accelerated CPU version

        def _patched_dtw(x: torch.Tensor) -> np.ndarray:
            # CUDA path — unchanged
            if x.is_cuda:
                try:
                    return timing.dtw_cuda(x)
                except (RuntimeError, Exception):
                    warnings.warn(
                        "Failed to launch Triton DTW kernels; "
                        "falling back to CPU DTW..."
                    )

            # MPS or CPU: move to CPU first, then convert to float64
            return _original_dtw_cpu(x.cpu().double().numpy())

        timing.dtw = _patched_dtw
        log.info("Patched whisper.timing.dtw for MPS compatibility")

    except ImportError:
        pass  # whisper not installed
    except Exception as e:
        log.warning("Failed to patch whisper DTW: %s", e)


class WhisperProgressTqdm:
    """A tqdm-compatible wrapper that forwards Whisper's frame-level progress
    to a NeonScribe ProgressCallback.

    Usage: monkey-patch `tqdm.tqdm` in the `whisper.transcribe` module
    before calling model.transcribe(), then restore it after.

    Includes throttling to avoid flooding the UI — pushes updates at most
    once per second or when the percentage changes by ≥2%.
    """

    def __init__(
        self,
        total: int | float | None = None,
        *,
        callback: Callable[[float, str], None] | None = None,
        base_pct: float = 10.0,
        max_pct: float = 90.0,
        **kwargs: Any,
    ):
        self.total = total or 1
        self.n = 0
        self._callback = callback
        self._base_pct = base_pct
        self._max_pct = max_pct
        self._last_push_time = 0.0
        self._last_push_pct = -10.0
        self._start_time = time.monotonic()

    def update(self, n: int | float = 1) -> None:
        self.n += n
        if not self._callback or self.total <= 0:
            return

        frac = min(self.n / self.total, 1.0)
        pct = self._base_pct + frac * (self._max_pct - self._base_pct)

        # Throttle: push only every 0.8s or every 2% change
        now = time.monotonic()
        dt = now - self._last_push_time
        dpct = pct - self._last_push_pct
        if dt < 0.8 and dpct < 2.0:
            return

        self._last_push_time = now
        self._last_push_pct = pct

        # Build a descriptive stage label
        frac_int = int(frac * 100)
        elapsed = now - self._start_time
        if elapsed > 2 and frac > 0.01:
            eta_sec = elapsed / frac * (1.0 - frac)
            eta_min = int(eta_sec // 60)
            eta_s = int(eta_sec % 60)
            if eta_min > 0:
                eta_str = f"{eta_min}m {eta_s}s"
            else:
                eta_str = f"{eta_s}s"
            label = f"Transcribing audio... {frac_int}% (ETA ~{eta_str})"
        else:
            label = f"Transcribing audio... {frac_int}%"

        self._callback(pct, label)

    def __enter__(self) -> "WhisperProgressTqdm":
        return self

    def __exit__(self, *args: Any) -> None:
        pass

    def close(self) -> None:
        pass

    # tqdm compat stubs
    def set_description(self, desc: str | None = None, refresh: bool = True) -> None:
        pass

    def set_postfix(self, **kwargs: Any) -> None:
        pass
