"""JS↔Python bridge for pywebview — all methods callable from frontend."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import webview
from webview import FileDialog

from backend import config
from backend.ffmpeg_utils import get_ffmpeg_status
from backend.history import load_history, clear_history
from backend.jobs import Job, JobType
from backend.logger import get_logger
from backend.paths import OUTPUTS_DIR, LOGS_DIR

log = get_logger(__name__)


class Api:
    """Exposed to JavaScript via pywebview js_api."""

    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._registry = None
        self._job_queue = None

    def set_window(self, window: webview.Window) -> None:
        self._window = window

    def set_registry(self, registry: Any) -> None:
        self._registry = registry

    def set_job_queue(self, job_queue: Any) -> None:
        self._job_queue = job_queue

    # ── Progress Push (Python → JS) ─────────────────────────────

    def push_progress(self, job_id: str, percent: float, stage: str) -> None:
        if self._window:
            data = json.dumps({"jobId": job_id, "percent": percent, "stage": stage})
            try:
                self._window.evaluate_js(f"window.NeonScribe && window.NeonScribe.onProgress({data})")
            except Exception:
                pass

    def push_download_progress(self, model_id: str, percent: float, stage: str) -> None:
        if self._window:
            data = json.dumps({"modelId": model_id, "percent": percent, "stage": stage})
            try:
                self._window.evaluate_js(f"window.NeonScribe && window.NeonScribe.onDownloadProgress({data})")
            except Exception:
                pass

    # ── Models API ───────────────────────────────────────────────

    def get_models(self) -> list[dict]:
        if not self._registry:
            return []
        return self._registry.get_all_models_info()

    def get_model_options(self, model_id: str) -> list[dict]:
        if not self._registry:
            return []
        model = self._registry.get_model(model_id)
        if model is None:
            return []
        return model.get_options_schema()

    def get_model_voices(self, model_id: str) -> list[dict]:
        if not self._registry:
            return []
        model = self._registry.get_model(model_id)
        if model is None or not hasattr(model, "get_voices"):
            return []
        return model.get_voices()

    def get_model_languages(self, model_id: str) -> list[str]:
        if not self._registry:
            return []
        model = self._registry.get_model(model_id)
        if model is None:
            return []
        return model.get_info().languages

    def install_model(self, model_id: str) -> dict:
        if not self._registry:
            return {"ok": False, "error": "Registry not ready"}

        model = self._registry.get_model(model_id)
        if model is None:
            return {"ok": False, "error": f"Model not found: {model_id}"}

        def _install():
            try:
                def pcb(pct, stage):
                    self.push_download_progress(model_id, pct, stage)

                model.install(progress_cb=pcb)
                self.push_download_progress(model_id, 100, "Installed")
            except Exception as e:
                log.error("Install failed for %s: %s", model_id, e)
                self.push_download_progress(model_id, -1, f"Error: {e}")

        threading.Thread(target=_install, daemon=True).start()
        return {"ok": True}

    def uninstall_model(self, model_id: str) -> dict:
        if not self._registry:
            return {"ok": False, "error": "Registry not ready"}

        model = self._registry.get_model(model_id)
        if model is None:
            return {"ok": False, "error": f"Model not found: {model_id}"}

        try:
            model.uninstall()
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ── Result API ─────────────────────────────────────────────────

    def get_job_result(self, job_id: str) -> dict:
        """Get the result of a completed job for display in the UI."""
        if not self._job_queue:
            return {"ok": False, "error": "Queue not ready"}
        job = self._job_queue.get_job(job_id)
        if not job:
            return {"ok": False, "error": "Job not found"}
        return {
            "ok": True,
            "job_type": job.job_type.value,
            "status": job.status.value,
            "result_text": job.result_text,
            "result_audio_path": job.result_audio_path,
            "output_format": job.output_format,
        }

    def get_audio_data_url(self, job_id: str) -> str:
        """Return the result audio as a base64 data URL for in-app playback."""
        import base64

        if not self._job_queue:
            return ""
        job = self._job_queue.get_job(job_id)
        if not job or not job.result_audio_path:
            return ""

        audio_path = Path(job.result_audio_path)
        if not audio_path.exists():
            return ""

        try:
            raw = audio_path.read_bytes()
            b64 = base64.b64encode(raw).decode("ascii")
            return f"data:audio/mpeg;base64,{b64}"
        except Exception as e:
            log.error("Failed to encode audio: %s", e)
            return ""

    def save_result(self, job_id: str) -> dict:
        """Let the user pick a save location and save the job result."""
        if not self._job_queue:
            return {"ok": False, "error": "Queue not ready"}
        job = self._job_queue.get_job(job_id)
        if not job:
            return {"ok": False, "error": "Job not found"}
        if not self._window:
            return {"ok": False, "error": "No window"}

        if job.job_type.value == "transcribe":
            ext = job.output_format or "srt"
            input_stem = Path(job.input_path).stem
            default_name = f"{input_stem}.{ext}"

            try:
                result = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=default_name,
                )
            except Exception as e:
                log.error("Save dialog error: %s", e)
                return {"ok": False, "error": str(e)}

            if not result:
                return {"ok": False, "error": "Cancelled"}

            save_path = str(result) if isinstance(result, str) else str(result[0]) if result else ""
            if not save_path:
                return {"ok": False, "error": "Cancelled"}

            try:
                Path(save_path).write_text(job.result_text, encoding="utf-8")
                job.output_path = save_path
                return {"ok": True, "path": save_path}
            except Exception as e:
                return {"ok": False, "error": str(e)}

        elif job.job_type.value == "synthesize":
            input_stem = Path(job.input_path).stem
            default_name = f"{input_stem}.mp3"

            try:
                result = self._window.create_file_dialog(
                    webview.SAVE_DIALOG,
                    save_filename=default_name,
                )
            except Exception as e:
                log.error("Save dialog error: %s", e)
                return {"ok": False, "error": str(e)}

            if not result:
                return {"ok": False, "error": "Cancelled"}

            save_path = str(result) if isinstance(result, str) else str(result[0]) if result else ""
            if not save_path:
                return {"ok": False, "error": "Cancelled"}

            try:
                if job.result_audio_path and Path(job.result_audio_path).exists():
                    shutil.copy2(job.result_audio_path, save_path)
                    job.output_path = save_path
                    return {"ok": True, "path": save_path}
                return {"ok": False, "error": "Audio file not found"}
            except Exception as e:
                return {"ok": False, "error": str(e)}

        return {"ok": False, "error": "Unknown job type"}

    # ── Jobs API ─────────────────────────────────────────────────

    def start_transcription(
        self,
        input_path: str,
        output_format: str,
        model_id: str,
        language: str,
        options: dict | str,
    ) -> dict:
        if not self._job_queue:
            return {"ok": False, "error": "Job queue not ready"}

        if isinstance(options, str):
            options = json.loads(options) if options else {}

        settings = dict(options)
        settings["language"] = language

        job = Job(
            job_type=JobType.TRANSCRIBE,
            input_path=input_path,
            model_id=model_id,
            output_format=output_format,
            settings=settings,
        )

        job_id = self._job_queue.add_job(job)
        return {"ok": True, "jobId": job_id}

    def start_synthesis(
        self,
        input_path: str,
        model_id: str,
        voice_id: str,
        options: dict | str,
    ) -> dict:
        if not self._job_queue:
            return {"ok": False, "error": "Job queue not ready"}

        if isinstance(options, str):
            options = json.loads(options) if options else {}

        settings = dict(options)
        settings["voice_id"] = voice_id

        job = Job(
            job_type=JobType.SYNTHESIZE,
            input_path=input_path,
            model_id=model_id,
            output_format="mp3",
            settings=settings,
        )

        job_id = self._job_queue.add_job(job)
        return {"ok": True, "jobId": job_id}

    def cancel_job(self, job_id: str) -> dict:
        if self._job_queue and self._job_queue.cancel_job(job_id):
            return {"ok": True}
        return {"ok": False, "error": "Job not found or already finished"}

    def remove_job(self, job_id: str) -> dict:
        if self._job_queue and self._job_queue.remove_job(job_id):
            return {"ok": True}
        return {"ok": False, "error": "Cannot remove running job"}

    def get_queue(self) -> list[dict]:
        if not self._job_queue:
            return []
        return self._job_queue.get_queue_state()

    # ── Config API ───────────────────────────────────────────────

    def get_config(self) -> dict:
        return config.load_config()

    def save_config(self, data: dict | str) -> dict:
        if isinstance(data, str):
            data = json.loads(data)
        config.save_config(data)
        return {"ok": True}

    def get_ffmpeg_status(self) -> dict:
        return get_ffmpeg_status()

    # ── History API ──────────────────────────────────────────────

    def get_history(self) -> list[dict]:
        return load_history()

    def clear_history(self) -> dict:
        clear_history()
        return {"ok": True}

    def rerun_job(self, record: dict | str) -> dict:
        """Re-create a job from a history record."""
        if isinstance(record, str):
            record = json.loads(record)

        job_type_str = record.get("job_type", "transcribe")
        if job_type_str == "transcribe":
            return self.start_transcription(
                input_path=record.get("input_path", ""),
                output_format=record.get("output_format", "srt"),
                model_id=record.get("model_id", ""),
                language=record.get("settings", {}).get("language", "auto"),
                options=record.get("settings", {}),
            )
        else:
            return self.start_synthesis(
                input_path=record.get("input_path", ""),
                model_id=record.get("model_id", ""),
                voice_id=record.get("settings", {}).get("voice_id", ""),
                options=record.get("settings", {}),
            )

    # ── System API ───────────────────────────────────────────────

    def get_gpu_info(self) -> dict:
        try:
            import torch
        except ImportError:
            return {
                "available": False,
                "devices": [],
                "ml_missing": True,
                "message": "ML environment not set up. Install it from Settings → ML Setup.",
            }

        try:
            devices = []

            # Check CUDA GPUs
            if torch.cuda.is_available():
                device_count = torch.cuda.device_count()
                for i in range(device_count):
                    name = torch.cuda.get_device_name(i)
                    mem = torch.cuda.get_device_properties(i).total_mem
                    devices.append({
                        "id": f"cuda:{i}",
                        "name": name,
                        "vram_gb": round(mem / (1024**3), 1),
                    })

            # Check Apple MPS (Metal Performance Shaders)
            if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                # Get Apple GPU info via platform
                mps_name = "Apple Metal GPU"
                mps_vram = 0.0
                try:
                    result = subprocess.run(
                        ["sysctl", "-n", "hw.memsize"],
                        capture_output=True, text=True, timeout=5,
                    )
                    if result.returncode == 0:
                        total_mem = int(result.stdout.strip())
                        mps_vram = round(total_mem / (1024**3), 1)
                except Exception:
                    pass
                try:
                    result = subprocess.run(
                        ["sysctl", "-n", "machdep.cpu.brand_string"],
                        capture_output=True, text=True, timeout=5,
                    )
                    if result.returncode == 0:
                        cpu_brand = result.stdout.strip()
                        if "Apple" in cpu_brand:
                            mps_name = cpu_brand + " GPU"
                        else:
                            mps_name = "Apple Silicon GPU"
                except Exception:
                    pass
                devices.append({
                    "id": "mps",
                    "name": mps_name,
                    "vram_gb": mps_vram,
                })

            if devices:
                return {"available": True, "devices": devices}

        except Exception as e:
            log.warning("GPU info error: %s", e)
        return {"available": False, "devices": []}

    def pick_file(self, filetypes: list[str] | str = "") -> str:
        """Open native file picker. Returns selected path or empty string."""
        if not self._window:
            return ""

        if isinstance(filetypes, str):
            filetypes = [filetypes] if filetypes else []

        # Build file type filter for pywebview (Windows uses ; separator)
        file_types = ()
        if filetypes:
            extensions = ";".join(f"*.{ft.strip('.')}" for ft in filetypes)
            file_types = (f"Supported Files ({extensions})",)

        try:
            result = self._window.create_file_dialog(
                FileDialog.OPEN,
                file_types=file_types,
            )
        except Exception as e:
            log.error("File dialog error: %s", e)
            return ""

        if result and len(result) > 0:
            return str(result[0])
        return ""

    def pick_folder(self) -> str:
        """Open native folder picker."""
        if not self._window:
            return ""

        try:
            result = self._window.create_file_dialog(FileDialog.FOLDER)
        except Exception as e:
            log.error("Folder dialog error: %s", e)
            return ""
        if result and len(result) > 0:
            return str(result[0])
        return ""

    def open_folder(self, path: str) -> dict:
        """Open a folder in the system file explorer."""
        try:
            folder = Path(path)
            if folder.is_file():
                folder = folder.parent
            if folder.exists():
                self._open_path(str(folder))
                return {"ok": True}
            return {"ok": False, "error": "Folder not found"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def open_file(self, path: str) -> dict:
        """Open a file with the default system application."""
        try:
            if Path(path).exists():
                self._open_path(path)
                return {"ok": True}
            return {"ok": False, "error": "File not found"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    @staticmethod
    def _open_path(path: str) -> None:
        """Open a file/folder with the OS default handler (cross-platform)."""
        import sys
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def get_log_tail(self, lines: int = 50) -> str:
        """Read the last N lines of the log file."""
        log_file = LOGS_DIR / "app.log"
        if not log_file.exists():
            return ""
        try:
            all_lines = log_file.read_text(encoding="utf-8").splitlines()
            return "\n".join(all_lines[-lines:])
        except Exception:
            return ""
