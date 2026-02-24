"""OuteTTS 1.0-0.6B TTS plugin."""

from __future__ import annotations

import os
from pathlib import Path
from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseTTSModel, ModelInfo, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size
from backend.paths import TEMP_DIR

log = get_logger(__name__)

MODEL_ID = "outetts-1.0-0.6b"
HF_MODEL_PATH = "OuteAI/OuteTTS-1.0-0.6B"

OUTETTS_VOICES = [
    {"id": "en_male_1", "name": "Male 1 (English)", "description": "Default English male voice"},
    {"id": "en_male_2", "name": "Male 2 (English)", "description": "English male voice variant"},
    {"id": "en_female_1", "name": "Female 1 (English)", "description": "Default English female voice"},
    {"id": "en_female_2", "name": "Female 2 (English)", "description": "English female voice variant"},
    {"id": "ja_female_1", "name": "Female 1 (Japanese)", "description": "Japanese female voice"},
    {"id": "ko_male_1", "name": "Male 1 (Korean)", "description": "Korean male voice"},
]


class OuteTTSPlugin(BaseTTSModel):
    def __init__(self) -> None:
        self._interface = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="OuteTTS 1.0 (0.6B)",
            model_type="tts",
            description=(
                "OuteAI OuteTTS 1.0 — latest 2026 release built on Qwen3 0.6B. "
                "6 languages (EN, JA, KO, ZH, FR, DE). "
                "pip installable, well-documented API."
            ),
            vram_estimate_gb=3.5,
            disk_size_mb=1500,
            recommended_8gb=False,
            license="OuteAI License",
            languages=["en", "ja", "ko", "zh", "fr", "de"],
        )

    def is_installed(self) -> bool:
        try:
            import outetts  # noqa: F401
            return True
        except ImportError:
            return False

    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        if progress_cb:
            progress_cb(0, "OuteTTS installs via pip (outetts). Checking...")
        try:
            import outetts  # noqa: F401
            if progress_cb:
                progress_cb(100, "OuteTTS package found")
        except ImportError:
            raise RuntimeError(
                "OuteTTS package not installed. Run: pip install outetts --upgrade"
            )

    def uninstall(self) -> None:
        self.unload()
        model_dir = get_model_dir(MODEL_ID)
        if model_dir.exists():
            from backend.models.downloader import remove_model_files
            remove_model_files(MODEL_ID)

    def get_disk_usage(self) -> int:
        total = get_dir_size(get_model_dir(MODEL_ID))
        # Also check HF cache
        hf_cache = Path(os.path.expanduser("~")) / ".cache" / "huggingface"
        outetts_cache = hf_cache / "hub" / "models--OuteAI--OuteTTS-1.0-0.6B"
        if outetts_cache.exists():
            total += get_dir_size(outetts_cache)
        return total

    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        if self._interface is not None:
            return

        import outetts

        log.info("Loading OuteTTS on %s", device)

        model_config = outetts.HFModelConfig_v2(
            model_path=HF_MODEL_PATH,
            tokenizer_path=HF_MODEL_PATH,
        )
        self._interface = outetts.InterfaceHF(model_version="1.0", cfg=model_config)
        self._device = device

    def unload(self) -> None:
        if self._interface is not None:
            del self._interface
            self._interface = None
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
                torch.mps.empty_cache()
            self._device = "cpu"

    def get_voices(self) -> list[dict[str, str]]:
        return OUTETTS_VOICES

    def synthesize(
        self,
        text: str,
        voice_id: str,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> str:
        if self._interface is None:
            raise RuntimeError("Model not loaded. Call load() first.")

        import outetts

        if progress_cb:
            progress_cb(10, "Synthesizing with OuteTTS...")

        output_path = str(TEMP_DIR / f"outetts_{os.getpid()}.wav")
        voice = voice_id or "en_female_1"
        temperature = options.get("temperature", 0.3)
        repetition_penalty = options.get("repetition_penalty", 1.1)

        try:
            speaker = self._interface.load_default_speaker(name=voice)

            if progress_cb:
                progress_cb(30, "Generating audio...")

            gen_cfg = outetts.GenerationConfig(
                text=text,
                speaker=speaker,
                temperature=temperature,
                repetition_penalty=repetition_penalty,
                max_length=4096,
            )

            output = self._interface.generate(config=gen_cfg)

            if cancel_event and cancel_event.is_set():
                return ""

            if progress_cb:
                progress_cb(80, "Saving audio...")

            output.save(output_path)

        except Exception as e:
            log.error("OuteTTS synthesis error: %s", e)
            raise

        if progress_cb:
            progress_cb(100, "Synthesis complete")

        return output_path

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "temperature",
                "label": "Temperature",
                "type": "number",
                "default": 0.3,
                "min": 0.1,
                "max": 1.0,
            },
            {
                "id": "repetition_penalty",
                "label": "Repetition Penalty",
                "type": "number",
                "default": 1.1,
                "min": 1.0,
                "max": 2.0,
            },
        ]
