"""pywebview window setup and application entry point."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import webview

from backend.api import Api
from backend.logger import setup_logging, get_logger

log = get_logger(__name__)


def get_frontend_path() -> str:
    """Resolve the frontend directory path.

    Works when running from source, or when packaged with Nuitka
    (--standalone or --onefile).
    """
    # 1. Running from source: backend/app.py → parent.parent/frontend
    base = Path(__file__).resolve().parent.parent / "frontend"
    if base.exists():
        return str(base)

    # 2. Nuitka standalone: __nuitka_binary_dir is set by the Nuitka runtime
    nuitka_dir = globals().get("__nuitka_binary_dir")
    if nuitka_dir:
        base = Path(nuitka_dir) / "frontend"
        if base.exists():
            return str(base)

    # 3. Nuitka onefile: files are extracted to a temp directory; the exe
    #    directory itself holds the dist folder (or the temp extraction root)
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        base = Path(sys.executable).parent / "frontend"
        if base.exists():
            return str(base)

    # 4. Last resort: current working directory
    base = Path.cwd() / "frontend"
    if base.exists():
        return str(base)

    raise FileNotFoundError(
        "Cannot find frontend directory. "
        "Looked in: source tree, Nuitka dist, executable dir, and cwd."
    )


def start(debug: bool = False) -> None:
    """Launch the NeonScribe desktop application."""
    setup_logging(debug=debug)
    log.info("Starting NeonScribe...")

    # Initialize API
    api = Api()

    # Create the window
    frontend_dir = get_frontend_path()
    index_path = os.path.join(frontend_dir, "index.html")

    window = webview.create_window(
        title="NeonScribe",
        url=index_path,
        js_api=api,
        width=1280,
        height=820,
        min_size=(960, 640),
        background_color="#0a0a0f",
        text_select=True,
    )

    api.set_window(window)

    def on_loaded():
        """Called when the webview window is ready."""
        log.info("Window loaded, initializing backend...")

        try:
            # Initialize model registry
            from backend.models.registry import init_registry
            registry = init_registry()
            api.set_registry(registry)
            log.info("Registry ready: %d models", len(registry.get_all_models_info()))

            # Initialize job queue with progress push
            from backend.job_queue import JobQueue
            job_queue = JobQueue(registry=registry, progress_push=api.push_progress)
            api.set_job_queue(job_queue)

            log.info("Backend initialization complete")
        except Exception as e:
            log.error("Backend initialization FAILED: %s", e, exc_info=True)

        # Signal frontend that backend is ready
        if window:
            try:
                window.evaluate_js("window.NeonScribe && window.NeonScribe.onBackendReady()")
            except Exception as e:
                log.error("Failed to signal frontend: %s", e)

    window.events.loaded += on_loaded

    # Start the webview event loop
    # edgechromium is Windows-only; let pywebview choose the native backend on other platforms
    gui = "edgechromium" if sys.platform == "win32" else None
    webview.start(debug=debug, gui=gui)
