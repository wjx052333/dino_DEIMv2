#!/usr/bin/env python3
"""
Flask Web Application for DEIMv2 Detection Results Viewer

Provides a user-friendly web interface to explore detection results,
browse tracks, filter by class and confidence, and export data.

Usage:
    uv run python web_app.py

Access:
    http://localhost:5000
"""

import os
import sys
from web.app import create_app

if __name__ == "__main__":
    app = create_app()

    # Get configuration from environment or use defaults
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))
    debug = os.getenv("FLASK_ENV", "development") == "development"

    print(f"\n[DEIMv2 Web] Starting server on {host}:{port}")
    print(f"[DEIMv2 Web] Access at http://{host}:{port}")
    print(f"[DEIMv2 Web] Debug mode: {debug}\n")

    app.run(host=host, port=port, debug=debug)
