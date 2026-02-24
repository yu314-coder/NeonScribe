"""NeonScribe — Offline Audio ↔ Text Desktop App.

Entry point: python main.py [--debug] [--dev]
"""

import argparse
import os
import sys

# Fix SSL certificates for Python.org macOS builds that lack system root certs.
# This must run before any network imports.
if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        pass

# Bootstrap the external ML venv BEFORE any backend imports.
# This adds ~/.NeonScribe/venv/site-packages to sys.path so torch,
# whisper, etc. resolve from there instead of needing to be bundled.
from backend.venv_bootstrap import activate_venv
activate_venv()


def main() -> None:
    parser = argparse.ArgumentParser(description="NeonScribe — Offline Audio ↔ Text")
    parser.add_argument("--debug", action="store_true", help="Enable debug mode (verbose logs + devtools)")
    parser.add_argument("--dev", action="store_true", help="Alias for --debug")
    args = parser.parse_args()

    debug = args.debug or args.dev

    from backend.app import start
    start(debug=debug)


if __name__ == "__main__":
    main()
