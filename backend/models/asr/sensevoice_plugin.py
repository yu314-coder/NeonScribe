"""SenseVoice-Small ASR plugin (FunAudioLLM)."""

from __future__ import annotations

from pathlib import Path
from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseASRModel, ModelInfo, TranscriptionSegment, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size, download_hf_model, remove_model_files

log = get_logger(__name__)

MODEL_ID = "sensevoice-small"
HF_REPO = "FunAudioLLM/SenseVoiceSmall"

# fmt: off
SENSEVOICE_LANGUAGES = [
    "auto", "zh", "en", "ja", "ko", "yue", "fr", "de", "es", "pt", "it",
    "ru", "ar", "hi", "th", "vi", "id", "ms", "tr", "pl", "nl", "sv",
]
# fmt: on


class SenseVoicePlugin(BaseASRModel):
    def __init__(self) -> None:
        self._model = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="SenseVoice Small",
            model_type="asr",
            description=(
                "FunAudioLLM SenseVoice — ultra-fast ASR (15× faster than Whisper-Large). "
                "Supports 50+ languages with emotion and event detection. "
                "Extremely lightweight, ideal for quick transcriptions."
            ),
            vram_estimate_gb=2.5,
            disk_size_mb=900,
            recommended_8gb=False,
            license="MIT",
            languages=SENSEVOICE_LANGUAGES,
        )

    def is_installed(self) -> bool:
        model_dir = get_model_dir(MODEL_ID)
        if not model_dir.exists():
            return False
        config = model_dir / "config.yaml"
        model_bin = model_dir / "model.pt"
        return config.exists() or model_bin.exists() or any(model_dir.glob("*.pb"))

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

        from funasr import AutoModel

        model_dir = get_model_dir(MODEL_ID)

        # FunASR expects "cuda" or "cpu"; map "mps" → "cpu" (FunASR lacks MPS support)
        funasr_device = "cpu" if device == "mps" else device
        log.info("Loading SenseVoice on %s (funasr_device=%s)", device, funasr_device)

        self._model = AutoModel(
            model=str(model_dir),
            device=funasr_device,
            disable_update=True,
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
            progress_cb(10, "Transcribing with SenseVoice...")

        lang = language if language and language != "auto" else None

        try:
            kwargs: dict[str, Any] = {"input": audio_path}
            if lang:
                kwargs["language"] = lang
            result = self._model.generate(**kwargs)
        except Exception as e:
            log.error("SenseVoice transcription error: %s", e)
            raise

        if cancel_event and cancel_event.is_set():
            return []

        if progress_cb:
            progress_cb(60, "Processing results...")

        segments: list[TranscriptionSegment] = []

        # FunASR returns list of dicts with 'text' and optionally 'timestamp'
        if isinstance(result, list):
            for item in result:
                if isinstance(item, dict):
                    text = item.get("text", "")
                    timestamps = item.get("timestamp", [])
                    if timestamps and len(timestamps) >= 2:
                        # Timestamps are [[start_ms, end_ms], ...]
                        for ts_pair in timestamps:
                            if isinstance(ts_pair, (list, tuple)) and len(ts_pair) == 2:
                                segments.append(TranscriptionSegment(
                                    start=ts_pair[0] / 1000.0,
                                    end=ts_pair[1] / 1000.0,
                                    text=text,
                                ))
                                break
                        else:
                            segments.append(TranscriptionSegment(
                                start=0.0, end=0.0, text=text,
                            ))
                    else:
                        segments.append(TranscriptionSegment(
                            start=0.0, end=0.0, text=text,
                        ))
        elif isinstance(result, str):
            segments.append(TranscriptionSegment(start=0.0, end=0.0, text=result))

        # If no timestamps were produced, create a single segment
        if not segments and result:
            text = str(result)
            segments.append(TranscriptionSegment(start=0.0, end=0.0, text=text))

        if progress_cb:
            progress_cb(100, "Transcription complete")

        return segments

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "batch_size",
                "label": "Batch Size",
                "type": "number",
                "default": 1,
                "min": 1,
                "max": 32,
            },
        ]
