"""Qwen3-ASR-1.7B ASR plugin."""

from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseASRModel, ModelInfo, TranscriptionSegment, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size, download_hf_model, remove_model_files

log = get_logger(__name__)

MODEL_ID = "qwen3-asr-1.7b"
HF_REPO = "Qwen/Qwen3-ASR-1.7B"

# fmt: off
QWEN_LANGUAGES = [
    "auto", "en", "zh", "ja", "ko", "fr", "de", "es", "pt", "it", "ru",
    "ar", "hi", "th", "vi", "id", "ms", "tr", "pl", "nl", "sv", "da",
    "no", "fi", "cs", "ro", "hu", "el", "he", "uk", "bg", "hr", "sr",
    "sk", "sl", "lt", "lv", "et", "ca", "gl", "eu", "mn", "bo", "ug",
    "kk", "uz", "tg", "ky", "tt", "ba",
]
# fmt: on


class Qwen3ASRPlugin(BaseASRModel):
    def __init__(self) -> None:
        self._model = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="Qwen3-ASR 1.7B",
            model_type="asr",
            description=(
                "Alibaba Qwen3-ASR — state-of-the-art open-source ASR (Jan 2026). "
                "Outperforms Whisper large-v3 on most benchmarks. "
                "52 languages/dialects. Supports timestamp prediction."
            ),
            vram_estimate_gb=5.0,
            disk_size_mb=3500,
            recommended_8gb=False,
            license="Apache 2.0",
            languages=QWEN_LANGUAGES,
        )

    def is_installed(self) -> bool:
        model_dir = get_model_dir(MODEL_ID)
        if not model_dir.exists():
            return False
        # Check for key model files
        config = model_dir / "config.json"
        return config.exists()

    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        download_hf_model(
            repo_id=HF_REPO,
            model_id=MODEL_ID,
            progress_cb=progress_cb,
            ignore_patterns=["*.md", ".gitattributes", "LICENSE*"],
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
        from qwen_asr import Qwen3ASRModel

        model_dir = get_model_dir(MODEL_ID)

        # MPS works best with float32; CUDA can use fp16/bf16
        if device == "mps":
            dtype = torch.float32
        elif precision == "bf16":
            dtype = torch.bfloat16
        else:
            dtype = torch.float16

        log.info("Loading Qwen3-ASR on %s (precision=%s)", device, precision)

        if device == "mps":
            # device_map doesn't support "mps"; load on CPU then move
            self._model = Qwen3ASRModel.from_pretrained(
                str(model_dir),
                dtype=dtype,
            )
            self._model = self._model.to(device)
        else:
            self._model = Qwen3ASRModel.from_pretrained(
                str(model_dir),
                dtype=dtype,
                device_map=device,
            )
        self._device = device

    def unload(self) -> None:
        if self._model is not None:
            del self._model
            self._model = None
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            if hasattr(torch, "mps") and hasattr(torch.mps, "empty_cache"):
                torch.mps.empty_cache()
            self._device = "cpu"

    def transcribe(
        self,
        audio_path: str,
        language: str | None,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> list[TranscriptionSegment]:
        if self._model is None:
            raise RuntimeError("Model not loaded. Call load() first.")

        if progress_cb:
            progress_cb(10, "Transcribing with Qwen3-ASR...")

        lang = language if language and language != "auto" else None

        try:
            results = self._model.transcribe(
                audio=audio_path,
                language=lang,
            )
        except Exception as e:
            log.error("Qwen3-ASR transcription error: %s", e)
            raise

        if cancel_event and cancel_event.is_set():
            return []

        if progress_cb:
            progress_cb(60, "Processing results...")

        segments: list[TranscriptionSegment] = []

        # Qwen3-ASR returns results with timestamps
        if isinstance(results, list):
            for item in results:
                if isinstance(item, dict):
                    segments.append(TranscriptionSegment(
                        start=item.get("start", 0.0),
                        end=item.get("end", 0.0),
                        text=item.get("text", ""),
                    ))
                elif hasattr(item, "start"):
                    segments.append(TranscriptionSegment(
                        start=item.start,
                        end=item.end,
                        text=item.text,
                    ))
        elif isinstance(results, dict):
            # Single result — treat as one segment
            text = results.get("text", str(results))
            segments.append(TranscriptionSegment(start=0.0, end=0.0, text=text))
        elif isinstance(results, str):
            segments.append(TranscriptionSegment(start=0.0, end=0.0, text=results))
        else:
            # Try to extract text attribute
            text = getattr(results, "text", str(results))
            segments.append(TranscriptionSegment(start=0.0, end=0.0, text=text))

        if progress_cb:
            progress_cb(100, "Transcription complete")

        return segments

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "timestamps",
                "label": "Enable Timestamps",
                "type": "boolean",
                "default": True,
            },
        ]
