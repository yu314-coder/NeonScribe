"""Threaded job queue with background processing for NeonScribe."""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend import config
from backend.jobs import Job, JobStatus, JobType
from backend.logger import get_logger
from backend.paths import OUTPUTS_DIR, TEMP_DIR

log = get_logger(__name__)

ProgressPushFn = Callable[[str, float, str], None]  # (job_id, percent, stage)


class JobQueue:
    """Thread-safe job queue with a single GPU worker."""

    def __init__(self, registry: Any, progress_push: ProgressPushFn | None = None) -> None:
        self._registry = registry
        self._progress_push = progress_push
        self._queue: OrderedDict[str, Job] = OrderedDict()
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._current_job_id: str | None = None
        self._loaded_model_id: str | None = None
        self._loaded_model: Any = None

        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_event = threading.Event()
        self._shutdown = False
        self._last_push_time = 0.0
        self._last_push_pct = -10.0
        self._worker_thread.start()

    # ── Public API ───────────────────────────────────────────────

    def add_job(self, job: Job) -> str:
        with self._lock:
            self._queue[job.id] = job
            self._cancel_events[job.id] = threading.Event()
        self._worker_event.set()
        log.info("Job queued: %s (%s)", job.id, job.job_type.value)
        return job.id

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._cancel_events:
                self._cancel_events[job_id].set()
            job = self._queue.get(job_id)
            if job and job.status == JobStatus.QUEUED:
                job.status = JobStatus.CANCELLED
                job.finished_at = datetime.now().isoformat()
                self._push_progress(job_id, 0, "Cancelled")
                return True
            elif job and job.status == JobStatus.RUNNING:
                # Cancel event will be picked up by the worker
                return True
        return False

    def remove_job(self, job_id: str) -> bool:
        with self._lock:
            job = self._queue.get(job_id)
            if job and job.status in (JobStatus.QUEUED, JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
                del self._queue[job_id]
                self._cancel_events.pop(job_id, None)
                return True
        return False

    def reorder(self, job_ids: list[str]) -> None:
        with self._lock:
            new_queue: OrderedDict[str, Job] = OrderedDict()
            for jid in job_ids:
                if jid in self._queue:
                    new_queue[jid] = self._queue[jid]
            # Add any remaining jobs not in the new order
            for jid, job in self._queue.items():
                if jid not in new_queue:
                    new_queue[jid] = job
            self._queue = new_queue

    def get_queue_state(self) -> list[dict[str, Any]]:
        with self._lock:
            return [job.to_dict() for job in self._queue.values()]

    def get_job(self, job_id: str) -> Job | None:
        with self._lock:
            return self._queue.get(job_id)

    def shutdown(self) -> None:
        self._shutdown = True
        self._worker_event.set()

    # ── Worker Loop ──────────────────────────────────────────────

    def _worker_loop(self) -> None:
        log.info("Job worker started")
        while not self._shutdown:
            self._worker_event.wait(timeout=2.0)
            self._worker_event.clear()

            job = self._next_queued_job()
            if job is None:
                continue

            self._run_job(job)

    def _next_queued_job(self) -> Job | None:
        with self._lock:
            for job in self._queue.values():
                if job.status == JobStatus.QUEUED:
                    return job
        return None

    def _run_job(self, job: Job) -> None:
        job_id = job.id
        cancel_event = self._cancel_events.get(job_id, threading.Event())

        with self._lock:
            job.status = JobStatus.RUNNING
            self._current_job_id = job_id

        # Reset throttle state for new job
        self._last_push_time = 0.0
        self._last_push_pct = -10.0

        self._push_progress(job_id, 0, "Starting...")
        log.info("Running job: %s (%s)", job_id, job.job_type.value)

        try:
            if job.job_type == JobType.TRANSCRIBE:
                self._run_transcription(job, cancel_event)
            elif job.job_type == JobType.SYNTHESIZE:
                self._run_synthesis(job, cancel_event)

            if cancel_event.is_set():
                job.status = JobStatus.CANCELLED
                job.stage = "Cancelled"
                log.info("Job cancelled: %s", job_id)
            else:
                job.status = JobStatus.COMPLETED
                job.progress = 100
                job.stage = "Complete"
                log.info("Job completed: %s → %s", job_id, job.output_path)

        except ImportError as e:
            job.status = JobStatus.FAILED
            job.error = (
                f"ML package not found: {e.name or e}. "
                "Set up the ML environment in Settings → ML Setup."
            )
            job.stage = "Failed — ML not installed"
            log.error("Job failed (missing ML package): %s — %s", job_id, e)

        except Exception as e:
            job.status = JobStatus.FAILED
            job.error = str(e)
            job.stage = "Failed"
            log.error("Job failed: %s — %s", job_id, e, exc_info=True)

        job.finished_at = datetime.now().isoformat()
        self._push_progress(job_id, job.progress, job.stage)

        # Record in history
        from backend.history import append_record
        append_record(job.to_dict())

        with self._lock:
            self._current_job_id = None

        # Signal worker to check for more jobs
        self._worker_event.set()

    # ── Transcription Pipeline ───────────────────────────────────

    def _run_transcription(self, job: Job, cancel_event: threading.Event) -> None:
        from backend.ffmpeg_utils import convert_to_wav
        from backend.subtitle_utils import (
            SubtitleCue, format_txt, format_srt, format_vtt,
        )

        input_path = job.input_path
        output_format = job.output_format or "srt"
        model_id = job.model_id
        settings = job.settings or {}
        language = settings.get("language")
        device = settings.get("device", config.get_value("default_device"))
        precision = settings.get("precision", config.get_value("default_precision"))

        # Step 1: Convert to WAV
        self._push_progress(job.id, 5, "Converting audio to WAV...")
        wav_path = str(TEMP_DIR / f"input_{job.id}.wav")
        convert_to_wav(input_path, wav_path)

        if cancel_event.is_set():
            return

        # Step 2: Load model
        self._push_progress(job.id, 10, "Loading ASR model...")
        model = self._registry.get_model(model_id)
        if model is None:
            raise RuntimeError(f"ASR model not found: {model_id}")

        if not model.is_installed():
            raise RuntimeError(f"Model not installed: {model_id}. Install it from the Models tab.")

        # Only reload if different model or device
        if self._loaded_model_id != model_id:
            if self._loaded_model is not None:
                try:
                    self._loaded_model.unload()
                except Exception:
                    pass
            model.load(device=device, precision=precision)
            self._loaded_model = model
            self._loaded_model_id = model_id

        if cancel_event.is_set():
            return

        # Step 3: Transcribe (plugin reports 0-100%, we map to 10-90%)
        def progress_cb(pct: float, stage: str) -> None:
            mapped = 10 + pct * 0.80  # 0→10%, 100→90%
            job.progress = mapped
            job.stage = stage
            self._push_progress(job.id, mapped, stage)

        segments = model.transcribe(
            audio_path=wav_path,
            language=language,
            options=settings,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )

        if cancel_event.is_set():
            return

        # Step 4: Convert segments to formatted text for UI display
        self._push_progress(job.id, 92, "Processing segments...")
        cues = [SubtitleCue(start=s.start, end=s.end, text=s.text) for s in segments]

        self._push_progress(job.id, 95, "Formatting output...")

        if output_format == "txt":
            job.result_text = format_txt(cues)
        elif output_format == "srt":
            job.result_text = format_srt(cues)
        elif output_format == "vtt":
            job.result_text = format_vtt(cues)

        # Cleanup temp
        try:
            os.remove(wav_path)
        except OSError:
            pass

    # ── Synthesis Pipeline ───────────────────────────────────────

    def _run_synthesis(self, job: Job, cancel_event: threading.Event) -> None:
        from backend.ffmpeg_utils import convert_wav_to_mp3, create_silence_wav, concat_audio_files
        from backend.subtitle_utils import (
            detect_subtitle_format, parse_srt, parse_vtt, parse_txt,
        )

        input_path = job.input_path
        model_id = job.model_id
        settings = job.settings or {}
        voice_id = settings.get("voice_id", "")
        device = settings.get("device", config.get_value("default_device"))
        precision = settings.get("precision", config.get_value("default_precision"))

        # Step 1: Parse input
        self._push_progress(job.id, 5, "Parsing input file...")
        fmt = detect_subtitle_format(input_path)

        if fmt == "srt":
            cues = parse_srt(input_path)
        elif fmt == "vtt":
            cues = parse_vtt(input_path)
        else:
            # TXT — single block of text
            full_text = parse_txt(input_path)
            cues = None

        if cancel_event.is_set():
            return

        # Step 2: Load TTS model
        self._push_progress(job.id, 10, "Loading TTS model...")
        model = self._registry.get_model(model_id)
        if model is None:
            raise RuntimeError(f"TTS model not found: {model_id}")

        if not model.is_installed():
            raise RuntimeError(f"Model not installed: {model_id}. Install it from the Models tab.")

        if self._loaded_model_id != model_id:
            if self._loaded_model is not None:
                try:
                    self._loaded_model.unload()
                except Exception:
                    pass
            model.load(device=device, precision=precision)
            self._loaded_model = model
            self._loaded_model_id = model_id

        if cancel_event.is_set():
            return

        # Step 3: Synthesize — save to temp for preview, user saves later
        output_wav = str(TEMP_DIR / f"synth_{job.id}.wav")
        output_mp3 = str(TEMP_DIR / f"synth_{job.id}.mp3")

        if cues is None:
            # TXT mode — synthesize full text
            self._push_progress(job.id, 15, "Synthesizing text...")

            def progress_cb(pct: float, stage: str) -> None:
                mapped = 15 + pct * 0.70
                job.progress = mapped
                job.stage = stage
                self._push_progress(job.id, mapped, stage)

            wav_path = model.synthesize(
                text=full_text,
                voice_id=voice_id,
                options=settings,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )

            if cancel_event.is_set() or not wav_path:
                return

            # Convert to MP3
            self._push_progress(job.id, 90, "Converting to MP3...")
            convert_wav_to_mp3(wav_path, output_mp3)

            try:
                os.remove(wav_path)
            except OSError:
                pass

        else:
            # SRT/VTT mode — synthesize cues with timing
            total_cues = len(cues)
            audio_files: list[str] = []
            current_time = 0.0  # Track current audio position

            for i, cue in enumerate(cues):
                if cancel_event.is_set():
                    break

                pct = 15 + 70 * i / max(total_cues, 1)
                self._push_progress(job.id, pct, f"Synthesizing cue {i + 1}/{total_cues}")

                # Insert silence to match cue start time
                gap = cue.start - current_time
                if gap > 0.05:  # Only insert if gap > 50ms
                    silence_path = str(TEMP_DIR / f"silence_{job.id}_{i}.wav")
                    create_silence_wav(gap, silence_path)
                    audio_files.append(silence_path)
                    current_time += gap

                # Synthesize cue text
                cue_wav = model.synthesize(
                    text=cue.text,
                    voice_id=voice_id,
                    options=settings,
                    progress_cb=None,
                    cancel_event=cancel_event,
                )

                if cue_wav and os.path.exists(cue_wav):
                    audio_files.append(cue_wav)
                    # Estimate duration from cue timing
                    cue_duration = cue.end - cue.start
                    current_time += max(cue_duration, 0.5)

            if cancel_event.is_set():
                # Cleanup
                for f in audio_files:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
                return

            # Concatenate all audio files
            self._push_progress(job.id, 88, "Merging audio segments...")
            if audio_files:
                concat_list = str(TEMP_DIR / f"concat_{job.id}.txt")
                with open(concat_list, "w", encoding="utf-8") as f:
                    for af in audio_files:
                        # FFmpeg concat format
                        safe_path = af.replace("\\", "/").replace("'", "'\\''")
                        f.write(f"file '{safe_path}'\n")

                concat_audio_files(concat_list, output_wav)

                # Convert to MP3
                self._push_progress(job.id, 93, "Converting to MP3...")
                convert_wav_to_mp3(output_wav, output_mp3)

                # Cleanup temp files
                for f in audio_files:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
                try:
                    os.remove(concat_list)
                    os.remove(output_wav)
                except OSError:
                    pass
            else:
                raise RuntimeError("No audio segments were generated.")

        job.result_audio_path = output_mp3

    # ── Helpers ──────────────────────────────────────────────────

    def _push_progress(self, job_id: str, percent: float, stage: str) -> None:
        with self._lock:
            job = self._queue.get(job_id)
            if job:
                job.progress = percent
                job.stage = stage

        if self._progress_push:
            # Throttle rapid updates to avoid overwhelming pywebview evaluate_js.
            # Always push at key moments: start (0-5%), completion (>=98%), and new stages.
            now = time.monotonic()
            dt = now - self._last_push_time
            dpct = percent - self._last_push_pct
            is_key_moment = percent <= 5 or percent >= 98 or dpct >= 5 or dpct < 0

            if dt >= 0.5 or is_key_moment:
                self._last_push_time = now
                self._last_push_pct = percent
                try:
                    self._progress_push(job_id, percent, stage)
                except Exception:
                    pass
