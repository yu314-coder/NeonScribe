"""All path constants for NeonScribe app data (~/.NeonScribe/*)."""

import os
from pathlib import Path

APP_DIR = Path(os.path.expanduser("~")) / ".NeonScribe"
MODELS_DIR = APP_DIR / "models"
OUTPUTS_DIR = APP_DIR / "outputs"
LOGS_DIR = APP_DIR / "logs"
TEMP_DIR = APP_DIR / "temp"
CONFIG_FILE = APP_DIR / "config.json"
HISTORY_FILE = APP_DIR / "history.json"

# Ensure all directories exist
for d in (APP_DIR, MODELS_DIR, OUTPUTS_DIR, LOGS_DIR, TEMP_DIR):
    d.mkdir(parents=True, exist_ok=True)
