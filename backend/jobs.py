"""Job dataclass and status enums for NeonScribe."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobType(str, Enum):
    TRANSCRIBE = "transcribe"
    SYNTHESIZE = "synthesize"


@dataclass
class Job:
    job_type: JobType
    input_path: str
    model_id: str
    settings: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: JobStatus = JobStatus.QUEUED
    output_path: str = ""
    output_format: str = ""
    progress: float = 0.0
    stage: str = ""
    error: str = ""
    result_text: str = ""  # Transcription text to show in UI
    result_audio_path: str = ""  # Temp audio path for TTS playback before save
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    finished_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["job_type"] = self.job_type.value
        d["status"] = self.status.value
        return d
