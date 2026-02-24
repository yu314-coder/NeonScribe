"""NeonScribe — One-step Nuitka Build Script for Windows .exe

Usage:
    python -m venv venv
    venv\\Scripts\\activate
    python build_nuitka.py

That's it. This script handles everything:
  1. Installs all pip dependencies (PyTorch, Whisper, pywebview, Nuitka, etc.)
  2. Converts icon.png → icon.ico (if icon.png exists)
  3. Runs Nuitka to produce a standalone .exe

Options:
    python build_nuitka.py --no-onefile     # standalone folder instead of single .exe
    python build_nuitka.py --no-torch       # skip bundling PyTorch
    python build_nuitka.py --include-ffmpeg # bundle ffmpeg.exe alongside the output
    python build_nuitka.py --cuda VERSION   # CUDA version (default: cu124)
    python build_nuitka.py --cpu            # CPU-only PyTorch (no CUDA)
"""

from __future__ import annotations

import argparse
import os
import shutil
import site
import subprocess
import sys
from pathlib import Path

# ── Build Configuration ─────────────────────────────────────────

APP_NAME = "NeonScribe"
APP_VERSION = "1.0.0"
ENTRY_POINT = "main.py"
ICON_PNG = Path("icon.png")
ICON_ICO = Path("icon.ico")

# ── All pip dependencies ─────────────────────────────────────────

BUILD_DEPS: list[str] = [
    "nuitka",
    "ordered-set",
    "zstandard",
    "imageio",      # for PNG → ICO conversion
]

APP_DEPS: list[str] = [
    # Desktop shell
    "pywebview>=5.0",
    "certifi",
    # ASR: OpenAI Whisper
    "openai-whisper",
    # ASR: Qwen3-ASR
    "qwen-asr",
    # ASR: SenseVoice (via FunASR)
    "funasr",
    # TTS: Kokoro-82M
    "kokoro>=0.9.2",
    "soundfile",
    # TTS: OuteTTS
    "outetts",
    # Model downloading
    "huggingface-hub",
    # Core
    "numpy",
    "tqdm",
]

# ── Directories bundled as-is ────────────────────────────────────
DATA_DIRS: list[tuple[str, str]] = [
    ("frontend", "frontend"),
]

# ── Package data (from site-packages) ────────────────────────────
PACKAGE_DATA: list[tuple[str, str]] = [
    ("whisper/assets",          "whisper/assets"),
    ("whisper/normalizers",     "whisper/normalizers"),
    ("webview/js",              "webview/js"),
    ("webview/lib",             "webview/lib"),
]

# ── Hidden imports ───────────────────────────────────────────────
HIDDEN_IMPORTS: list[str] = [
    # backend
    "backend", "backend.app", "backend.api", "backend.config",
    "backend.ffmpeg_utils", "backend.history", "backend.job_queue",
    "backend.jobs", "backend.logger", "backend.mps_compat",
    "backend.paths", "backend.subtitle_utils", "backend.venv_bootstrap",
    "backend.models", "backend.models.base", "backend.models.registry",
    "backend.models.downloader",
    "backend.models.asr",
    "backend.models.asr.whisper_plugin",
    "backend.models.asr.whisper_v3_plugin",
    "backend.models.asr.qwen3_asr_plugin",
    "backend.models.asr.sensevoice_plugin",
    "backend.models.tts",
    "backend.models.tts.kokoro_plugin",
    "backend.models.tts.outetts_plugin",
    "backend.models.tts.spark_tts_plugin",
    # third-party
    "whisper", "whisper.audio", "whisper.decoding", "whisper.model",
    "whisper.timing", "whisper.tokenizer", "whisper.transcribe",
    "whisper.normalizers", "whisper.normalizers.basic", "whisper.normalizers.english",
    "tqdm", "tqdm.auto",
    "qwen_asr", "funasr", "kokoro", "outetts", "soundfile",
    "numpy", "huggingface_hub", "transformers", "safetensors", "tokenizers",
    "certifi",
    # pywebview + Windows backend
    "webview", "webview.platforms", "webview.platforms.edgechromium",
    "webview.platforms.winforms", "webview.platforms.mshtml",
    "webview.guilib", "webview.http", "webview.menu",
    "webview.window", "webview.event", "webview.screen", "webview.util",
    "clr", "clr_loader", "pythonnet",
]

TORCH_IMPORTS: list[str] = [
    "torch", "torch.nn", "torch.nn.functional",
    "torch.cuda", "torch.backends", "torch.backends.cuda",
    "torch.backends.cudnn", "torchaudio",
]

# ── Anti-bloat ───────────────────────────────────────────────────
NOFOLLOW_IMPORTS: list[str] = [
    "pytest", "unittest", "test", "tests",
    "IPython", "jupyter", "notebook",
    "matplotlib", "tkinter", "Tkinter", "PIL", "cv2",
]


# ── Step 1: Install Dependencies ────────────────────────────────

def install_dependencies(args: argparse.Namespace) -> None:
    """Install all pip dependencies into the active venv."""
    print("\n[1/3] Installing dependencies...\n")

    pip = [sys.executable, "-m", "pip", "install"]

    # Upgrade pip first
    subprocess.run([*pip, "--upgrade", "pip"], capture_output=True)

    # Install PyTorch
    if not args.no_torch:
        torch_pkgs = ["torch", "torchaudio"]
        if args.cpu:
            torch_cmd = [*pip, *torch_pkgs, "--index-url", "https://download.pytorch.org/whl/cpu"]
            print("  Installing PyTorch (CPU)...")
        else:
            cuda = args.cuda or "cu124"
            torch_cmd = [*pip, *torch_pkgs, "--index-url", f"https://download.pytorch.org/whl/{cuda}"]
            print(f"  Installing PyTorch (CUDA {cuda})...")

        result = subprocess.run(torch_cmd)
        if result.returncode != 0:
            print("  ERROR: PyTorch installation failed.")
            sys.exit(1)
        print("  PyTorch installed.\n")

    # Install build tools
    print("  Installing build tools...")
    result = subprocess.run([*pip, *BUILD_DEPS])
    if result.returncode != 0:
        print("  ERROR: Build tools installation failed.")
        sys.exit(1)

    # Install app dependencies
    print("  Installing app dependencies...")
    result = subprocess.run([*pip, *APP_DEPS])
    if result.returncode != 0:
        print("  ERROR: App dependency installation failed.")
        sys.exit(1)

    print("\n  All dependencies installed.\n")


# ── Step 2: Convert Icon ────────────────────────────────────────

def convert_icon() -> Path | None:
    """Convert icon.png → icon.ico using imageio. Returns .ico path or None."""
    if ICON_ICO.exists():
        print(f"  Icon: {ICON_ICO} (already exists)")
        return ICON_ICO

    if not ICON_PNG.exists():
        print("  Icon: none (place icon.png next to build_nuitka.py)")
        return None

    print(f"\n[2/3] Converting {ICON_PNG} → {ICON_ICO}...\n")

    try:
        import imageio.v3 as iio
        import numpy as np

        img = iio.imread(str(ICON_PNG))

        # Resize to 256x256 if needed (standard .ico size)
        h, w = img.shape[:2]
        if h != 256 or w != 256:
            # Simple nearest-neighbor resize using numpy
            from PIL import Image
            pil_img = Image.fromarray(img)
            pil_img = pil_img.resize((256, 256), Image.LANCZOS)
            img = np.array(pil_img)

        iio.imwrite(str(ICON_ICO), img)
        print(f"  Converted: {ICON_ICO}")
        return ICON_ICO

    except ImportError:
        # Fallback: try with just PIL/Pillow
        try:
            from PIL import Image
            im = Image.open(str(ICON_PNG))
            im.save(str(ICON_ICO), format="ICO", sizes=[(256, 256)])
            print(f"  Converted: {ICON_ICO}")
            return ICON_ICO
        except Exception as e:
            print(f"  [WARN] Icon conversion failed: {e}")
            print(f"  Trying Nuitka with .png directly...")
            return ICON_PNG

    except Exception as e:
        print(f"  [WARN] Icon conversion failed: {e}")
        return ICON_PNG


# ── Step 3: Nuitka Build ────────────────────────────────────────

def find_site_packages() -> Path:
    """Return the site-packages directory for the current environment."""
    paths = site.getsitepackages()
    for p in paths:
        if "site-packages" in p and Path(p).is_dir():
            return Path(p)
    for p in paths:
        if Path(p).is_dir():
            return Path(p)
    raise RuntimeError("Cannot locate site-packages directory")


def resolve_package_data(site_pkgs: Path) -> list[tuple[str, str]]:
    """Resolve PACKAGE_DATA entries to absolute paths."""
    resolved: list[tuple[str, str]] = []
    for src_rel, dst in PACKAGE_DATA:
        src_abs = site_pkgs / src_rel
        if src_abs.is_dir():
            resolved.append((str(src_abs), dst))
        elif src_abs.is_file():
            resolved.append((str(src_abs), dst))
        else:
            print(f"  [WARN] Package data not found, skipping: {src_rel}")
    return resolved


def find_ffmpeg() -> Path | None:
    """Locate ffmpeg.exe on the system."""
    found = shutil.which("ffmpeg")
    if found:
        return Path(found)
    for p in [
        Path(r"C:\ffmpeg\bin\ffmpeg.exe"),
        Path(r"C:\Program Files\ffmpeg\bin\ffmpeg.exe"),
        Path(r"C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe"),
    ]:
        if p.is_file():
            return p
    return None


def run_nuitka(args: argparse.Namespace, icon_path: Path | None) -> None:
    """Run Nuitka to produce the exe."""
    print(f"\n[3/3] Building with Nuitka...\n")

    site_pkgs = find_site_packages()
    print(f"  Site-packages: {site_pkgs}")

    cmd: list[str] = [
        sys.executable, "-m", "nuitka",
        "--standalone",
        f"--output-filename={APP_NAME}.exe",
        f"--product-name={APP_NAME}",
        f"--product-version={APP_VERSION}",
        f"--file-description={APP_NAME} — Offline Audio ↔ Text",
        f"--company-name={APP_NAME}",
        "--copyright=MIT License",
        "--windows-console-mode=disable",
        "--assume-yes-for-downloads",
        "--show-progress",
        "--show-memory",
        "--follow-imports",
    ]

    # Onefile
    if not args.no_onefile:
        cmd.append("--onefile")
        cmd.append(f"--onefile-tempdir-spec=%TEMP%/{APP_NAME}_runtime")

    # Torch plugin
    if not args.no_torch:
        cmd.append("--enable-plugin=torch")

    # Icon
    if icon_path and icon_path.exists():
        cmd.append(f"--windows-icon-from-ico={icon_path}")
        print(f"  Icon: {icon_path}")

    # Frontend data
    for src, dst in DATA_DIRS:
        if Path(src).is_dir():
            cmd.append(f"--include-data-dir={src}={dst}")

    # Package data
    pkg_data = resolve_package_data(site_pkgs)
    for src_abs, dst in pkg_data:
        if os.path.isdir(src_abs):
            cmd.append(f"--include-data-dir={src_abs}={dst}")
        else:
            cmd.append(f"--include-data-files={src_abs}={dst}")

    # SSL certs
    try:
        import certifi
        ca_bundle = certifi.where()
        if Path(ca_bundle).is_file():
            cmd.append(f"--include-data-files={ca_bundle}=certifi/cacert.pem")
    except ImportError:
        print("  [WARN] certifi not installed — SSL may not work")

    # Hidden imports
    all_imports = list(HIDDEN_IMPORTS)
    if not args.no_torch:
        all_imports.extend(TORCH_IMPORTS)
    for imp in all_imports:
        cmd.append(f"--include-module={imp}")
    print(f"  Hidden imports: {len(all_imports)} modules")

    # Anti-bloat
    for mod in NOFOLLOW_IMPORTS:
        cmd.append(f"--nofollow-import-to={mod}")

    # FFmpeg
    if args.include_ffmpeg:
        ffmpeg_path = find_ffmpeg()
        if ffmpeg_path:
            cmd.append(f"--include-data-files={ffmpeg_path}=ffmpeg.exe")
            ffprobe = ffmpeg_path.parent / "ffprobe.exe"
            if ffprobe.is_file():
                cmd.append(f"--include-data-files={ffprobe}=ffprobe.exe")
            print(f"  FFmpeg: {ffmpeg_path}")
        else:
            print("  [WARN] FFmpeg not found on system, skipping")

    # Output
    output_dir = Path("dist")
    cmd.append(f"--output-dir={output_dir}")
    cmd.append(ENTRY_POINT)

    # Print command
    print(f"\n{'─' * 60}")
    print("Nuitka command:")
    for i, arg in enumerate(cmd):
        if i == 0:
            print(f"  {arg} \\")
        elif i == len(cmd) - 1:
            print(f"    {arg}")
        else:
            print(f"    {arg} \\")
    print(f"{'─' * 60}\n")

    result = subprocess.run(cmd)

    if result.returncode == 0:
        print(f"\n{'=' * 60}")
        print(f"  BUILD SUCCESSFUL")
        if not args.no_onefile:
            print(f"  Output: {output_dir / f'{APP_NAME}.exe'}")
        else:
            dist_name = ENTRY_POINT.replace(".py", ".dist")
            print(f"  Output: {output_dir / dist_name}/")
        print(f"{'=' * 60}")
    else:
        print(f"\n  BUILD FAILED (exit code {result.returncode})")
        sys.exit(result.returncode)


# ── Main ─────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build NeonScribe .exe — installs deps, converts icon, runs Nuitka",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Quick start:
    python -m venv venv
    venv\\Scripts\\activate
    python build_nuitka.py

Options:
    python build_nuitka.py --cpu             # CPU-only PyTorch
    python build_nuitka.py --cuda cu121      # specific CUDA version
    python build_nuitka.py --no-onefile      # folder instead of single .exe
    python build_nuitka.py --no-torch        # skip PyTorch entirely
    python build_nuitka.py --include-ffmpeg  # bundle FFmpeg
""",
    )
    parser.add_argument("--no-onefile", action="store_true",
                        help="Standalone folder instead of single .exe")
    parser.add_argument("--no-torch", action="store_true",
                        help="Skip bundling PyTorch")
    parser.add_argument("--cpu", action="store_true",
                        help="Install CPU-only PyTorch (no CUDA)")
    parser.add_argument("--cuda", metavar="VER", default=None,
                        help="CUDA version for PyTorch (e.g., cu118, cu121, cu124). Default: cu124")
    parser.add_argument("--include-ffmpeg", action="store_true",
                        help="Bundle ffmpeg.exe alongside the output")
    parser.add_argument("--skip-install", action="store_true",
                        help="Skip pip install step (deps already installed)")
    args = parser.parse_args()

    print(f"{'=' * 60}")
    print(f"  NeonScribe — Build")
    print(f"  Mode: {'onefile' if not args.no_onefile else 'standalone'}")
    print(f"  Torch: {'CPU' if args.cpu else args.cuda or 'cu124' if not args.no_torch else 'EXCLUDED'}")
    print(f"  FFmpeg: {'bundled' if args.include_ffmpeg else 'not bundled'}")
    print(f"{'=' * 60}")

    # Step 1: Install deps
    if not args.skip_install:
        install_dependencies(args)
    else:
        print("\n[1/3] Skipping install (--skip-install)\n")

    # Step 2: Convert icon
    icon_path = convert_icon()

    # Step 3: Nuitka build
    run_nuitka(args, icon_path)


if __name__ == "__main__":
    main()
