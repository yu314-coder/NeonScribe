"""Spark-TTS 0.5B TTS plugin (SparkAudio, 2026)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseTTSModel, ModelInfo, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size, download_hf_model, remove_model_files
from backend.paths import TEMP_DIR

log = get_logger(__name__)

MODEL_ID = "spark-tts-0.5b"
HF_REPO = "SparkAudio/Spark-TTS-0.5B"

SPARK_VOICES = [
    {"id": "default", "name": "Default", "description": "Default Spark-TTS voice"},
]


class SparkTTSPlugin(BaseTTSModel):
    def __init__(self) -> None:
        self._model = None
        self._processor = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="Spark-TTS 0.5B",
            model_type="tts",
            description=(
                "SparkAudio Spark-TTS (2026) — zero-shot voice cloning, "
                "voice parameter control (gender, pitch, rate). "
                "Built on Qwen2.5, uses BiCodec for high-quality audio."
            ),
            vram_estimate_gb=3.5,
            disk_size_mb=2000,
            recommended_8gb=False,
            license="Apache 2.0",
            languages=["en", "zh"],
        )

    def is_installed(self) -> bool:
        model_dir = get_model_dir(MODEL_ID)
        if not model_dir.exists():
            return False
        config = model_dir / "config.json"
        return config.exists()

    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        download_hf_model(
            repo_id=HF_REPO,
            model_id=MODEL_ID,
            progress_cb=progress_cb,
            ignore_patterns=["*.md", ".gitattributes"],
        )

    def uninstall(self) -> None:
        self.unload()
        remove_model_files(MODEL_ID)

    def get_disk_usage(self) -> int:
        return get_dir_size(get_model_dir(MODEL_ID))

    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        if self._model is not None:
            return

        import torch
        from transformers import AutoTokenizer, AutoModel as HFAutoModel

        model_dir = get_model_dir(MODEL_ID)

        # MPS works best with float32; CUDA can use fp16/bf16
        if device == "mps":
            dtype = torch.float32
        elif precision == "fp16":
            dtype = torch.float16
        else:
            dtype = torch.bfloat16

        log.info("Loading Spark-TTS on %s (precision=%s)", device, precision)

        try:
            self._processor = AutoTokenizer.from_pretrained(str(model_dir))
            if device == "mps":
                # device_map doesn't support "mps"; load then move
                self._model = HFAutoModel.from_pretrained(
                    str(model_dir),
                    torch_dtype=dtype,
                    trust_remote_code=True,
                )
                self._model = self._model.to(device)
            else:
                self._model = HFAutoModel.from_pretrained(
                    str(model_dir),
                    torch_dtype=dtype,
                    device_map=device,
                    trust_remote_code=True,
                )
        except Exception as e:
            log.error("Failed to load Spark-TTS: %s", e)
            raise

        self._device = device

    def unload(self) -> None:
        if self._model is not None:
            del self._model
            self._model = None
        if self._processor is not None:
            del self._processor
            self._processor = None
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
            torch.mps.empty_cache()
        self._device = "cpu"

    def get_voices(self) -> list[dict[str, str]]:
        return SPARK_VOICES

    def synthesize(
        self,
        text: str,
        voice_id: str,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> str:
        if self._model is None:
            raise RuntimeError("Model not loaded. Call load() first.")

        import torch
        import soundfile as sf

        if progress_cb:
            progress_cb(10, "Synthesizing with Spark-TTS...")

        output_path = str(TEMP_DIR / f"spark_{os.getpid()}.wav")

        gender = options.get("gender", "female")
        pitch = options.get("pitch", "moderate")
        speed = options.get("speed", "moderate")

        # Build control prompt for Spark-TTS
        prompt = f"<|task_tts|><|gender_{gender}|><|pitch_{pitch}|><|speed_{speed}|>{text}"

        try:
            if self._processor:
                inputs = self._processor(prompt, return_tensors="pt")
                inputs = {k: v.to(self._device) for k, v in inputs.items()}

                if progress_cb:
                    progress_cb(40, "Generating audio...")

                with torch.no_grad():
                    outputs = self._model.generate(**inputs, max_new_tokens=4096)

                if cancel_event and cancel_event.is_set():
                    return ""

                if progress_cb:
                    progress_cb(80, "Decoding audio...")

                # Extract audio from model output
                audio = outputs.cpu().numpy().flatten()

                # Normalize audio
                if audio.max() > 1.0 or audio.min() < -1.0:
                    audio = audio / max(abs(audio.max()), abs(audio.min()))

                sf.write(output_path, audio, 16000)
            else:
                raise RuntimeError("Spark-TTS processor not loaded")

        except Exception as e:
            log.error("Spark-TTS synthesis error: %s", e)
            raise

        if progress_cb:
            progress_cb(100, "Synthesis complete")

        return output_path

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "gender",
                "label": "Gender",
                "type": "select",
                "default": "female",
                "choices": ["female", "male"],
            },
            {
                "id": "pitch",
                "label": "Pitch",
                "type": "select",
                "default": "moderate",
                "choices": ["very_low", "low", "moderate", "high", "very_high"],
            },
            {
                "id": "speed",
                "label": "Speed",
                "type": "select",
                "default": "moderate",
                "choices": ["very_slow", "slow", "moderate", "fast", "very_fast"],
            },
        ]
