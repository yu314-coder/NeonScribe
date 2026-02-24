# NeonScribe

**Offline AI-powered Audio &#8596; Text desktop app.**

Transcribe audio/video to subtitles (SRT, VTT, TXT) or synthesize text into speech &#8212; entirely offline, no API keys, no cloud. Runs on Windows, macOS, and Linux with GPU acceleration via CUDA (NVIDIA) and Metal (Apple Silicon).

Built with [pywebview](https://pywebview.flowrl.com/) + Python &#8212; a native window with a modern dark-themed web UI.

---

## Features

- **Transcription (ASR)** &#8212; Drag-and-drop any audio/video file, pick a model, get timestamped subtitles
- **Text-to-Speech (TTS)** &#8212; Feed it text, SRT, or VTT and get natural-sounding audio output
- **100% Offline** &#8212; Models download once, then everything runs locally
- **Multi-GPU Support** &#8212; NVIDIA CUDA, Apple Metal (MPS), or CPU fallback
- **Plugin Architecture** &#8212; 4 ASR + 3 TTS models, easy to extend
- **In-App Results** &#8212; View transcriptions inline, copy to clipboard, play audio, then Save As
- **Real-time Progress** &#8212; Live progress bar with ETA during transcription and synthesis
- **Job Queue** &#8212; Queue multiple files, process sequentially with smart model caching
- **Job History** &#8212; Browse and rerun previous jobs
- **Cross-Platform** &#8212; Windows (EdgeChromium), macOS (WebKit), Linux (GTK WebKit)

---

## Models

### ASR (Speech-to-Text)

| Model | Params | Disk | VRAM | Languages | License |
|---|---|---|---|---|---|
| **Whisper large-v3-turbo** | &#8212; | ~3.1 GB | ~6 GB | 99 | MIT |
| **Whisper large-v3** | 1.55B | ~6.2 GB | ~10 GB | 99 | MIT |
| **Qwen3-ASR 1.7B** | 1.7B | ~3.5 GB | ~5 GB | 52 | Apache 2.0 |
| **SenseVoice Small** | &#8212; | ~900 MB | ~2.5 GB | 50+ | MIT |

### TTS (Text-to-Speech)

| Model | Params | Disk | VRAM | Languages | License |
|---|---|---|---|---|---|
| **Kokoro 82M** | 82M | ~350 MB | ~2.5 GB | 10 | Apache 2.0 |
| **OuteTTS 1.0** | 0.6B | ~1.5 GB | ~3.5 GB | 6 | OuteAI |
| **Spark-TTS 0.5B** | 0.5B | ~2 GB | ~3.5 GB | 2 | Apache 2.0 |

> Models are downloaded on-demand from HuggingFace to `~/.NeonScribe/models/` the first time you use them.

---

## Requirements

- **Python** 3.10+
- **FFmpeg** &#8212; for audio/video conversion ([download](https://ffmpeg.org/download.html))
- **OS** &#8212; Windows 10+, macOS 12+, or Linux with GTK 3

### Hardware

| Setup | What works |
|---|---|
| NVIDIA GPU (8 GB+ VRAM) | All models, fp16 precision, fastest inference |
| Apple Silicon (M1/M2/M3/M4) | All models, fp32 precision, uses unified memory |
| CPU only | All models, slower inference, no VRAM needed |

---

## Run from Source

```bash
git clone https://github.com/Yu314-coder/NeonScribe.git
cd NeonScribe
python -m venv venv
source venv/bin/activate        # macOS/Linux
# venv\Scripts\activate         # Windows

# Install PyTorch (pick your GPU):
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu124   # NVIDIA
# pip install torch torchaudio                                                     # macOS
# pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu   # CPU

# Install dependencies:
pip install pywebview certifi openai-whisper qwen-asr funasr kokoro soundfile outetts huggingface-hub numpy tqdm

# Run:
python main.py
# python main.py --debug        # verbose logging + devtools
```

---

## Building for Windows

The build script handles everything &#8212; installs all dependencies, converts icon.png to .ico, and runs Nuitka:

```bash
python -m venv venv
venv\Scripts\activate
python build_nuitka.py
```

That's it. Output: `dist/NeonScribe.exe`

### Build Options

```bash
python build_nuitka.py --cpu              # CPU-only PyTorch (no CUDA)
python build_nuitka.py --cuda cu121       # specific CUDA version
python build_nuitka.py --no-onefile       # folder instead of single .exe
python build_nuitka.py --no-torch         # skip PyTorch entirely
python build_nuitka.py --include-ffmpeg   # bundle FFmpeg
python build_nuitka.py --skip-install     # skip pip install (deps already installed)
```

Place an `icon.png` next to `build_nuitka.py` &#8212; it will be auto-converted to `.ico` during the build.

---

## Usage

### Transcribe

1. Open the **Transcribe** tab (`Ctrl+1`)
2. Click **Pick File** and select an audio/video file (MP3, MP4, WAV, M4A, OGG, etc.)
3. Choose an ASR model and output format (SRT, VTT, or TXT)
4. Click **Start** &#8212; progress updates in real time with ETA
5. View the result inline, copy to clipboard, or **Save As** to disk

### Speak

1. Open the **Speak** tab (`Ctrl+2`)
2. Pick a text/subtitle file (TXT, SRT, or VTT)
3. Choose a TTS model and voice
4. Click **Start** &#8212; audio is synthesized and ready for playback
5. Listen in the built-in player, then **Save As** MP3

### Models

- Open the **Models** tab (`Ctrl+3`) to install, uninstall, or check disk usage for any model
- Models are downloaded from HuggingFace on first use

### Settings

- **Device** &#8212; auto-detected (CUDA / MPS / CPU), changeable per session
- **Precision** &#8212; fp16 (CUDA), fp32 (MPS / CPU)
- **FFmpeg path** &#8212; override if not in system PATH
- **Default models** &#8212; set preferred ASR and TTS models

---

## Project Structure

```
NeonScribe/
├── main.py                  # Entry point
├── build_nuitka.py          # One-step build (installs deps + builds exe)
├── icon.png                 # App icon (auto-converted to .ico)
│
├── backend/
│   ├── app.py               # pywebview window + startup
│   ├── api.py               # JS <-> Python bridge
│   ├── config.py            # Settings (auto-detects GPU)
│   ├── venv_bootstrap.py    # External venv activation
│   ├── job_queue.py         # Threaded job processing
│   ├── jobs.py              # Job data model
│   ├── ffmpeg_utils.py      # Audio conversion via FFmpeg
│   ├── subtitle_utils.py    # SRT / VTT / TXT parsing and formatting
│   ├── mps_compat.py        # Apple Metal compatibility patches
│   ├── logger.py            # Rotating file logger
│   ├── history.py           # Job history persistence
│   ├── paths.py             # ~/.NeonScribe/* path constants
│   │
│   └── models/
│       ├── base.py          # Abstract ASR / TTS plugin interface
│       ├── registry.py      # Plugin discovery and registration
│       ├── downloader.py    # HuggingFace model downloads
│       ├── asr/
│       │   ├── whisper_plugin.py      # Whisper large-v3-turbo
│       │   ├── whisper_v3_plugin.py   # Whisper large-v3
│       │   ├── qwen3_asr_plugin.py    # Qwen3-ASR 1.7B
│       │   └── sensevoice_plugin.py   # SenseVoice Small
│       └── tts/
│           ├── kokoro_plugin.py       # Kokoro 82M
│           ├── outetts_plugin.py      # OuteTTS 1.0
│           └── spark_tts_plugin.py    # Spark-TTS 0.5B
│
└── frontend/
    ├── index.html            # Single-page app shell
    ├── css/
    │   ├── theme.css         # Dark theme and CSS variables
    │   ├── layout.css        # Grid layout
    │   ├── components.css    # UI components
    │   └── animations.css    # Transitions
    ├── js/
    │   ├── app.js            # Main controller and tab routing
    │   ├── bridge.js         # Python API wrapper
    │   ├── transcribe.js     # Transcription UI
    │   ├── speak.js          # TTS UI
    │   ├── models.js         # Model management UI
    │   ├── settings.js       # Settings UI
    │   └── history.js        # History UI
    └── assets/
        └── icons.svg         # SVG icon sprite
```

---

## App Data

All user data is stored in `~/.NeonScribe/`:

| Directory | Contents |
|---|---|
| `models/` | Downloaded model weights |
| `outputs/` | Saved transcriptions and audio |
| `logs/` | Rotating log files (5 MB max) |
| `temp/` | Temporary audio during processing |
| `config.json` | User settings |
| `history.json` | Job history |

---

## Adding a Custom Model Plugin

NeonScribe uses a plugin system. To add a new ASR or TTS model:

1. Create a new file in `backend/models/asr/` or `backend/models/tts/`
2. Inherit from `BaseASRModel` or `BaseTTSModel` (defined in `backend/models/base.py`)
3. Implement all abstract methods: `get_info`, `install`, `load`, `unload`, `transcribe`/`synthesize`, etc.
4. Register the plugin in `backend/models/registry.py`:

```python
from backend.models.asr.my_plugin import MyPlugin
registry.register_asr(MyPlugin())
```

The UI will automatically pick up the new model in the dropdown.

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+1` | Transcribe tab |
| `Ctrl+2` | Speak tab |
| `Ctrl+3` | Models tab |
| `Ctrl+4` | Settings tab |
| `Ctrl+5` | History tab |

---

## Troubleshooting

### "FFmpeg not found"

Install FFmpeg and ensure it's in your system PATH, or set the path manually in **Settings > FFmpeg Path**.

### Whisper crashes on Apple Silicon

NeonScribe patches Whisper's DTW function to avoid the MPS float64 limitation. If you still see issues, ensure you're running with `fp32` precision (set in Settings).

### Model download fails

Check your internet connection. Models are downloaded from HuggingFace Hub. If behind a proxy, set `HF_ENDPOINT` or `HTTPS_PROXY` environment variables.

### Out of memory

- Switch to a smaller model (e.g., SenseVoice Small for ASR, Kokoro 82M for TTS)
- Use `fp16` precision on NVIDIA GPUs
- Close other GPU-intensive applications

---

## License

[MIT](LICENSE) &copy; 2026 Yu314-coder
