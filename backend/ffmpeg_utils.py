"""FFmpeg detection and audio conversion utilities."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from backend.config import get_value
from backend.logger import get_logger

log = get_logger(__name__)

_COMMON_PATHS = [
    r"C:\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe",
]


def find_ffmpeg() -> str | None:
    """Find ffmpeg executable. Returns path or None."""
    # 1. Config override
    override = get_value("ffmpeg_path")
    if override and Path(override).is_file():
        return override

    # 2. Bundled alongside the executable (Nuitka --include-ffmpeg build)
    exe_dir = Path(sys.executable).parent
    bundled = exe_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if bundled.is_file():
        return str(bundled)

    # 3. PATH
    found = shutil.which("ffmpeg")
    if found:
        return found

    # 4. Common install locations (Windows)
    for p in _COMMON_PATHS:
        if Path(p).is_file():
            return p

    return None


def get_ffmpeg_status() -> dict:
    """Return ffmpeg availability info."""
    path = find_ffmpeg()
    if not path:
        return {"available": False, "path": "", "version": ""}

    try:
        result = subprocess.run(
            [path, "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        version_line = result.stdout.split("\n")[0] if result.stdout else ""
        return {"available": True, "path": path, "version": version_line}
    except Exception:
        return {"available": True, "path": path, "version": "unknown"}


def convert_to_wav(input_path: str, output_path: str) -> None:
    """Convert audio file to 16kHz mono WAV using FFmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError(
            "FFmpeg not found. Install FFmpeg and add it to PATH, "
            "or set the path in Settings."
        )

    cmd = [
        ffmpeg, "-y", "-i", input_path,
        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
        output_path,
    ]
    log.info("Converting audio: %s → %s", input_path, output_path)

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=300,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg error: {result.stderr[:500]}")
    except subprocess.TimeoutExpired:
        raise RuntimeError("FFmpeg conversion timed out (5 min limit).")


def convert_wav_to_mp3(input_path: str, output_path: str, bitrate: str = "192k") -> None:
    """Convert WAV to MP3 using FFmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found.")

    cmd = [
        ffmpeg, "-y", "-i", input_path,
        "-codec:a", "libmp3lame", "-b:a", bitrate,
        output_path,
    ]
    log.info("Converting WAV → MP3: %s", output_path)

    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=600,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg MP3 encoding error: {result.stderr[:500]}")


def create_silence_wav(duration_sec: float, output_path: str, sample_rate: int = 24000) -> None:
    """Create a silent WAV file of given duration using FFmpeg."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found.")

    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", f"anullsrc=r={sample_rate}:cl=mono",
        "-t", str(duration_sec),
        "-c:a", "pcm_s16le",
        output_path,
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg silence gen error: {result.stderr[:300]}")


def concat_audio_files(file_list_path: str, output_path: str) -> None:
    """Concatenate audio files listed in a text file using FFmpeg concat demuxer."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("FFmpeg not found.")

    cmd = [
        ffmpeg, "-y",
        "-f", "concat", "-safe", "0", "-i", file_list_path,
        "-c:a", "pcm_s16le",
        output_path,
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=600,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concat error: {result.stderr[:500]}")
