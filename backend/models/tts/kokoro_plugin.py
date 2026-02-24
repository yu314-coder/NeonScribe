"""Kokoro-82M TTS plugin."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseTTSModel, ModelInfo, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size
from backend.paths import TEMP_DIR

log = get_logger(__name__)

MODEL_ID = "kokoro-82m"

# Built-in voices grouped by language
KOKORO_VOICES = [
    {"id": "af_heart", "name": "Heart (Female, American)", "description": "Default female voice, American English"},
    {"id": "af_bella", "name": "Bella (Female, American)", "description": "Female voice, American English"},
    {"id": "af_nicole", "name": "Nicole (Female, American)", "description": "Female voice, American English"},
    {"id": "af_sarah", "name": "Sarah (Female, American)", "description": "Female voice, American English"},
    {"id": "af_sky", "name": "Sky (Female, American)", "description": "Female voice, American English"},
    {"id": "am_adam", "name": "Adam (Male, American)", "description": "Male voice, American English"},
    {"id": "am_michael", "name": "Michael (Male, American)", "description": "Male voice, American English"},
    {"id": "bf_emma", "name": "Emma (Female, British)", "description": "Female voice, British English"},
    {"id": "bf_isabella", "name": "Isabella (Female, British)", "description": "Female voice, British English"},
    {"id": "bm_george", "name": "George (Male, British)", "description": "Male voice, British English"},
    {"id": "bm_lewis", "name": "Lewis (Male, British)", "description": "Male voice, British English"},
]


class KokoroPlugin(BaseTTSModel):
    def __init__(self) -> None:
        self._pipeline = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="Kokoro 82M",
            model_type="tts",
            description=(
                "Ultra-lightweight TTS (82M params, 350MB). "
                "High quality, fast inference, multiple built-in voices. "
                "Excellent for 8GB VRAM — uses only 2-3GB."
            ),
            vram_estimate_gb=2.5,
            disk_size_mb=350,
            recommended_8gb=True,
            license="Apache 2.0",
            languages=["en", "ja", "zh", "ko", "fr", "de", "es", "it", "pt", "hi"],
        )

    def is_installed(self) -> bool:
        # Kokoro auto-downloads via pip package; consider it installed if the package exists
        try:
            import kokoro  # noqa: F401
            return True
        except ImportError:
            return False

    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        if progress_cb:
            progress_cb(0, "Kokoro installs via pip (kokoro>=0.9.2). Checking...")
        # The model auto-downloads on first use via the kokoro package
        try:
            import kokoro  # noqa: F401
            if progress_cb:
                progress_cb(100, "Kokoro package found")
        except ImportError:
            raise RuntimeError(
                "Kokoro package not installed. Run: pip install kokoro>=0.9.2 soundfile\n"
                "Also install espeak-ng for phonemization."
            )

    def uninstall(self) -> None:
        self.unload()
        # Kokoro is pip-managed; removing cached models
        model_dir = get_model_dir(MODEL_ID)
        if model_dir.exists():
            from backend.models.downloader import remove_model_files
            remove_model_files(MODEL_ID)

    def get_disk_usage(self) -> int:
        # Check kokoro's cache location + our model dir
        total = get_dir_size(get_model_dir(MODEL_ID))
        # Also check HF cache for kokoro model
        hf_cache = Path(os.path.expanduser("~")) / ".cache" / "huggingface"
        kokoro_cache = hf_cache / "hub" / "models--hexgrad--Kokoro-82M"
        if kokoro_cache.exists():
            total += get_dir_size(kokoro_cache)
        return total

    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        if self._pipeline is not None:
            return

        from kokoro import KPipeline

        log.info("Loading Kokoro pipeline (device=%s)", device)
        # Kokoro uses lang_code for pipeline: 'a' = American English
        self._pipeline = KPipeline(lang_code="a")
        self._device = device

    def unload(self) -> None:
        if self._pipeline is not None:
            del self._pipeline
            self._pipeline = None
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
                torch.mps.empty_cache()
            self._device = "cpu"

    def get_voices(self) -> list[dict[str, str]]:
        return KOKORO_VOICES

    def synthesize(
        self,
        text: str,
        voice_id: str,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> str:
        if self._pipeline is None:
            raise RuntimeError("Model not loaded. Call load() first.")

        import soundfile as sf

        if progress_cb:
            progress_cb(10, "Synthesizing with Kokoro...")

        speed = options.get("speed", 1.0)
        voice = voice_id or "af_heart"

        # Kokoro generates audio in chunks via a generator
        output_path = str(TEMP_DIR / f"kokoro_{os.getpid()}.wav")
        all_audio = []
        sample_rate = 24000

        try:
            generator = self._pipeline(text, voice=voice, speed=speed)
            chunks = list(generator)
            total = len(chunks)

            for i, (gs, ps, audio) in enumerate(chunks):
                if cancel_event and cancel_event.is_set():
                    return ""
                all_audio.append(audio)
                if progress_cb and total > 0:
                    pct = 10 + 80 * (i + 1) / total
                    progress_cb(pct, f"Generating chunk {i + 1}/{total}")
        except Exception as e:
            log.error("Kokoro synthesis error: %s", e)
            raise

        if not all_audio:
            raise RuntimeError("Kokoro produced no audio output.")

        # Concatenate all audio chunks
        import numpy as np
        combined = np.concatenate(all_audio)
        sf.write(output_path, combined, sample_rate)

        if progress_cb:
            progress_cb(100, "Synthesis complete")

        return output_path

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "speed",
                "label": "Speed",
                "type": "number",
                "default": 1.0,
                "min": 0.5,
                "max": 2.0,
            },
        ]
