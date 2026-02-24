"""Abstract base classes for ASR and TTS model plugins."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from threading import Event
from typing import Any, Callable

ProgressCallback = Callable[[float, str], None]  # (percent 0-100, stage_label)


@dataclass
class ModelInfo:
    id: str
    name: str
    model_type: str  # "asr" or "tts"
    description: str
    vram_estimate_gb: float
    disk_size_mb: int
    recommended_8gb: bool
    license: str
    languages: list[str] = field(default_factory=list)
    gpu_accelerated: bool = True
    offline: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TranscriptionSegment:
    start: float  # seconds
    end: float    # seconds
    text: str


class BaseASRModel(ABC):
    """Abstract base for all ASR (speech-to-text) model plugins."""

    @abstractmethod
    def get_info(self) -> ModelInfo:
        """Return static model metadata."""

    @abstractmethod
    def is_installed(self) -> bool:
        """Check if model files exist locally."""

    @abstractmethod
    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        """Download model files to local storage."""

    @abstractmethod
    def uninstall(self) -> None:
        """Remove model files from local storage."""

    @abstractmethod
    def get_disk_usage(self) -> int:
        """Return disk usage in bytes (0 if not installed)."""

    @abstractmethod
    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        """Load model into memory on the specified device."""

    @abstractmethod
    def unload(self) -> None:
        """Unload model from memory."""

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        language: str | None,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> list[TranscriptionSegment]:
        """Transcribe audio file, returning timestamped segments."""

    @abstractmethod
    def get_options_schema(self) -> list[dict[str, Any]]:
        """Return JSON-serializable list of option descriptors for the UI.

        Each item: {id, label, type, default, min?, max?, choices?}
        """

    def get_languages(self) -> list[str]:
        """Return supported language codes. Default from info."""
        return self.get_info().languages


class BaseTTSModel(ABC):
    """Abstract base for all TTS (text-to-speech) model plugins."""

    @abstractmethod
    def get_info(self) -> ModelInfo:
        """Return static model metadata."""

    @abstractmethod
    def is_installed(self) -> bool:
        """Check if model files exist locally."""

    @abstractmethod
    def install(self, progress_cb: ProgressCallback | None = None) -> None:
        """Download model files to local storage."""

    @abstractmethod
    def uninstall(self) -> None:
        """Remove model files from local storage."""

    @abstractmethod
    def get_disk_usage(self) -> int:
        """Return disk usage in bytes (0 if not installed)."""

    @abstractmethod
    def load(self, device: str = "cuda:0", precision: str = "fp16") -> None:
        """Load model into memory on the specified device."""

    @abstractmethod
    def unload(self) -> None:
        """Unload model from memory."""

    @abstractmethod
    def get_voices(self) -> list[dict[str, str]]:
        """Return available voices: [{id, name, description}]."""

    @abstractmethod
    def synthesize(
        self,
        text: str,
        voice_id: str,
        options: dict[str, Any],
        progress_cb: ProgressCallback | None,
        cancel_event: Event | None,
    ) -> str:
        """Synthesize text to audio. Returns path to output WAV file."""

    @abstractmethod
    def get_options_schema(self) -> list[dict[str, Any]]:
        """Return JSON-serializable list of option descriptors for the UI."""
