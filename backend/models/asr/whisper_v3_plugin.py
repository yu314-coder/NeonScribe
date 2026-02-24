"""OpenAI Whisper large-v3 ASR plugin (full-size, highest accuracy)."""

from __future__ import annotations

from threading import Event
from typing import Any

from backend.logger import get_logger
from backend.models.base import BaseASRModel, ModelInfo, TranscriptionSegment, ProgressCallback
from backend.models.downloader import get_model_dir, get_dir_size

log = get_logger(__name__)

MODEL_ID = "whisper-large-v3"
WHISPER_MODEL_NAME = "large-v3"

# fmt: off
WHISPER_LANGUAGES = [
    "auto", "en", "zh", "de", "es", "ru", "ko", "fr", "ja", "pt", "tr", "pl",
    "ca", "nl", "ar", "sv", "it", "id", "hi", "fi", "vi", "he", "uk", "el",
    "ms", "cs", "ro", "da", "hu", "ta", "no", "th", "ur", "hr", "bg", "lt",
    "la", "mi", "ml", "cy", "sk", "te", "fa", "lv", "bn", "sr", "az", "sl",
    "kn", "et", "mk", "br", "eu", "is", "hy", "ne", "mn", "bs", "kk", "sq",
    "sw", "gl", "mr", "pa", "si", "km", "sn", "yo", "so", "af", "oc", "ka",
    "be", "tg", "sd", "gu", "am", "yi", "lo", "uz", "fo", "ht", "ps", "tk",
    "nn", "mt", "sa", "lb", "my", "bo", "tl", "mg", "as", "tt", "haw", "ln",
    "ha", "ba", "jw", "su",
]
# fmt: on


class WhisperV3Plugin(BaseASRModel):
    def __init__(self) -> None:
        self._model = None
        self._device = "cpu"

    def get_info(self) -> ModelInfo:
        return ModelInfo(
            id=MODEL_ID,
            name="Whisper large-v3",
            model_type="asr",
            description=(
                "OpenAI Whisper large-v3 — highest accuracy Whisper model. "
                "1.55B parameters, 99 languages. Needs ~10 GB VRAM (tight on 8 GB, "
                "may need fp16 or smaller batch). Best for maximum transcription quality."
            ),
            vram_estimate_gb=10.0,
            disk_size_mb=6200,
            recommended_8gb=False,
            license="MIT",
            languages=WHISPER_LANGUAGES,
        )

    def is_installed(self) -> bool:
        model_dir = get_model_dir(MODEL_ID)
        if model_dir.exists():
            pts = list(model_dir.glob("*.pt"))
            if pts:
                return True
        return False

    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        import whisper

        if progress_cb:
            progress_cb(0, "Downloading Whisper large-v3 (~6 GB)...")

        download_dir = get_model_dir(MODEL_ID)
        download_dir.mkdir(parents=True, exist_ok=True)

        log.info("Installing Whisper large-v3 to %s", download_dir)
        whisper.load_model(WHISPER_MODEL_NAME, device="cpu", download_root=str(download_dir))

        if progress_cb:
            progress_cb(100, "Whisper large-v3 installed")

    def uninstall(self) -> None:
        self.unload()
        from backend.models.downloader import remove_model_files
        remove_model_files(MODEL_ID)

    def get_disk_usage(self) -> int:
        return get_dir_size(get_model_dir(MODEL_ID))

    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        if self._model is not None:
            return

        # Apply MPS compatibility patches before loading whisper
        if device == "mps":
            from backend.mps_compat import ensure_mps_compat
            ensure_mps_compat()

        import whisper

        download_dir = get_model_dir(MODEL_ID)
        log.info("Loading Whisper large-v3 on %s (precision=%s)", device, precision)
        self._model = whisper.load_model(
            WHISPER_MODEL_NAME, device=device, download_root=str(download_dir)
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
            progress_cb(0, "Starting Whisper large-v3...")

        lang = language if language and language != "auto" else None
        # fp16 works on CUDA; MPS doesn't fully support fp16 in Whisper
        use_fp16 = "cuda" in self._device

        # Inject progress-reporting tqdm to capture frame-level progress
        # Whisper uses tqdm.tqdm(...) with verbose=False to show progress
        import tqdm as _tqdm_mod
        _orig_tqdm = _tqdm_mod.tqdm

        from backend.mps_compat import WhisperProgressTqdm

        def _make_tqdm(*a: Any, **kw: Any) -> Any:
            # Filter out tqdm kwargs that our wrapper doesn't need
            kw.pop("unit", None)
            kw.pop("disable", None)
            return WhisperProgressTqdm(
                *a, callback=progress_cb, base_pct=0, max_pct=85, **kw,
            )

        if progress_cb:
            _tqdm_mod.tqdm = _make_tqdm

        try:
            result = self._model.transcribe(
                audio_path,
                language=lang,
                word_timestamps=options.get("word_timestamps", True),
                beam_size=options.get("beam_size", 5),
                temperature=options.get("temperature", 0.0),
                initial_prompt=options.get("initial_prompt", None),
                fp16=use_fp16,
                verbose=False,  # enable tqdm progress bar mode
            )
        finally:
            _tqdm_mod.tqdm = _orig_tqdm

        if cancel_event and cancel_event.is_set():
            return []

        # Post-process segments (85% → 100%)
        segments: list[TranscriptionSegment] = []
        raw_segments = result.get("segments", [])
        total = len(raw_segments)

        if progress_cb:
            progress_cb(86, f"Processing {total} segments...")

        for i, seg in enumerate(raw_segments):
            segments.append(TranscriptionSegment(
                start=seg["start"],
                end=seg["end"],
                text=seg["text"],
            ))
            if progress_cb and total > 0:
                pct = 86 + 14 * (i + 1) / total  # 86% → 100%
                progress_cb(pct, f"Processing segment {i + 1}/{total}")

        if progress_cb:
            progress_cb(100, "Transcription complete")

        return segments

    def get_options_schema(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "beam_size",
                "label": "Beam Size",
                "type": "number",
                "default": 5,
                "min": 1,
                "max": 10,
            },
            {
                "id": "temperature",
                "label": "Temperature",
                "type": "number",
                "default": 0.0,
                "min": 0.0,
                "max": 1.0,
            },
            {
                "id": "word_timestamps",
                "label": "Word Timestamps",
                "type": "boolean",
                "default": True,
            },
            {
                "id": "initial_prompt",
                "label": "Initial Prompt",
                "type": "text",
                "default": "",
            },
        ]
