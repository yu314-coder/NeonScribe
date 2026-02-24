"""Bootstrap the external ML venv at ~/.NeonScribe/venv/.

Call activate_venv() once at startup, before any ML-related imports.
This adds the venv's site-packages to sys.path so that `import torch`,
`import whisper`, etc. resolve from the external venv rather than
needing to be bundled inside the Nuitka .exe.

The import chain for this module is intentionally lightweight:
  main.py -> backend.venv_bootstrap -> backend.paths (stdlib only)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from backend.paths import APP_DIR

VENV_DIR = APP_DIR / "venv"


def get_venv_site_packages() -> Path | None:
    """Locate the site-packages directory inside the external venv.

    Handles both Windows and Unix layouts:
      Windows: venv/Lib/site-packages
      Unix:    venv/lib/pythonX.Y/site-packages
    """
    # Windows layout
    win_sp = VENV_DIR / "Lib" / "site-packages"
    if win_sp.is_dir():
        return win_sp

    # Unix layout: venv/lib/python3.X/site-packages
    lib_dir = VENV_DIR / "lib"
    if lib_dir.is_dir():
        matches = sorted(lib_dir.glob("python*/site-packages"))
        if matches:
            return matches[-1]  # highest python version

    return None


def is_venv_ready() -> bool:
    """Check if the external venv exists and has torch installed."""
    sp = get_venv_site_packages()
    if sp is None:
        return False
    return any(sp.glob("torch")) or any(sp.glob("torch-*.dist-info"))


def activate_venv() -> bool:
    """Add external venv site-packages to sys.path.

    Returns True if successfully activated, False if venv not found.
    Idempotent — safe to call multiple times.
    """
    sp = get_venv_site_packages()
    if sp is None:
        return False

    sp_str = str(sp)
    if sp_str not in sys.path:
        # Insert early so venv packages take precedence over system-wide
        # installs, but after the app's own directory.
        sys.path.insert(1, sp_str)

    # Process .pth files in site-packages.
    # PyTorch on Windows ships torch.pth / nvidia .pth files that add
    # CUDA DLL directories — without these, import torch succeeds but
    # CUDA ops fail at runtime.
    _process_pth_files(sp)

    return True


def _process_pth_files(site_packages: Path) -> None:
    """Read .pth files and add their paths to sys.path."""
    for pth_file in site_packages.glob("*.pth"):
        try:
            for line in pth_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or line.startswith("import "):
                    continue
                if os.path.isabs(line):
                    full_path = line
                else:
                    full_path = str(site_packages / line)
                if os.path.isdir(full_path) and full_path not in sys.path:
                    sys.path.insert(2, full_path)
        except Exception:
            pass


def get_venv_python() -> str | None:
    """Return path to the Python executable inside the venv."""
    if sys.platform == "win32":
        python = VENV_DIR / "Scripts" / "python.exe"
    else:
        python = VENV_DIR / "bin" / "python"
    return str(python) if python.is_file() else None


def get_venv_pip() -> str | None:
    """Return path to pip inside the venv."""
    if sys.platform == "win32":
        pip = VENV_DIR / "Scripts" / "pip.exe"
    else:
        pip = VENV_DIR / "bin" / "pip"
    return str(pip) if pip.is_file() else None
