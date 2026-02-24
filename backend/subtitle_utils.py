"""Subtitle (SRT/VTT/TXT) parsing and generation utilities."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SubtitleCue:
    start: float  # seconds
    end: float    # seconds
    text: str


def _format_srt_time(seconds: float) -> str:
    """Format seconds as HH:MM:SS,mmm for SRT."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _format_vtt_time(seconds: float) -> str:
    """Format seconds as HH:MM:SS.mmm for VTT."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _parse_srt_time(time_str: str) -> float:
    """Parse SRT time (HH:MM:SS,mmm) to seconds."""
    time_str = time_str.strip()
    match = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", time_str)
    if not match:
        return 0.0
    h, m, s, ms = match.groups()
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")[:3]) / 1000


# ── Writers ──────────────────────────────────────────────────────

def write_txt(segments: list[SubtitleCue], path: str) -> None:
    """Write merged plain text."""
    text = " ".join(seg.text.strip() for seg in segments if seg.text.strip())
    Path(path).write_text(text, encoding="utf-8")


def write_srt(segments: list[SubtitleCue], path: str) -> None:
    """Write SRT subtitle file."""
    lines: list[str] = []
    for i, seg in enumerate(segments, 1):
        lines.append(str(i))
        lines.append(f"{_format_srt_time(seg.start)} --> {_format_srt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def write_vtt(segments: list[SubtitleCue], path: str) -> None:
    """Write WebVTT subtitle file."""
    lines: list[str] = ["WEBVTT", ""]
    for seg in segments:
        lines.append(f"{_format_vtt_time(seg.start)} --> {_format_vtt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


# ── Formatters (to string, no file I/O) ──────────────────────────

def format_txt(segments: list[SubtitleCue]) -> str:
    """Return merged plain text."""
    return " ".join(seg.text.strip() for seg in segments if seg.text.strip())


def format_srt(segments: list[SubtitleCue]) -> str:
    """Return SRT subtitle string."""
    lines: list[str] = []
    for i, seg in enumerate(segments, 1):
        lines.append(str(i))
        lines.append(f"{_format_srt_time(seg.start)} --> {_format_srt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    return "\n".join(lines)


def format_vtt(segments: list[SubtitleCue]) -> str:
    """Return WebVTT subtitle string."""
    lines: list[str] = ["WEBVTT", ""]
    for seg in segments:
        lines.append(f"{_format_vtt_time(seg.start)} --> {_format_vtt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    return "\n".join(lines)


# ── Parsers ──────────────────────────────────────────────────────

def parse_srt(path: str) -> list[SubtitleCue]:
    """Parse SRT file into cues."""
    content = Path(path).read_text(encoding="utf-8")
    cues: list[SubtitleCue] = []
    blocks = re.split(r"\n\s*\n", content.strip())

    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 2:
            continue
        # Find the timestamp line
        ts_line = None
        text_start = 0
        for idx, line in enumerate(lines):
            if "-->" in line:
                ts_line = line
                text_start = idx + 1
                break
        if not ts_line:
            continue

        parts = ts_line.split("-->")
        if len(parts) != 2:
            continue

        start = _parse_srt_time(parts[0])
        end = _parse_srt_time(parts[1])
        text = " ".join(lines[text_start:]).strip()
        if text:
            cues.append(SubtitleCue(start=start, end=end, text=text))

    return cues


def parse_vtt(path: str) -> list[SubtitleCue]:
    """Parse WebVTT file into cues."""
    content = Path(path).read_text(encoding="utf-8")
    # Remove WEBVTT header and any metadata
    content = re.sub(r"^WEBVTT[^\n]*\n", "", content, count=1)
    content = re.sub(r"^NOTE[^\n]*\n(?:[^\n]+\n)*\n", "", content)

    cues: list[SubtitleCue] = []
    blocks = re.split(r"\n\s*\n", content.strip())

    for block in blocks:
        lines = block.strip().split("\n")
        ts_line = None
        text_start = 0
        for idx, line in enumerate(lines):
            if "-->" in line:
                ts_line = line
                text_start = idx + 1
                break
        if not ts_line:
            continue

        parts = ts_line.split("-->")
        if len(parts) != 2:
            continue

        start = _parse_srt_time(parts[0])
        end = _parse_srt_time(parts[1])
        text = " ".join(lines[text_start:]).strip()
        if text:
            cues.append(SubtitleCue(start=start, end=end, text=text))

    return cues


def parse_txt(path: str) -> str:
    """Parse TXT file, return full text."""
    return Path(path).read_text(encoding="utf-8").strip()


def detect_subtitle_format(path: str) -> str:
    """Detect file format from extension. Returns 'srt', 'vtt', or 'txt'."""
    ext = Path(path).suffix.lower()
    if ext == ".srt":
        return "srt"
    elif ext == ".vtt":
        return "vtt"
    else:
        return "txt"
