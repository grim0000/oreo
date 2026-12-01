#!/usr/bin/env bash
# Oreo offline brain (Linux / macOS). Ctrl+C stops it.
cd "$(dirname "$0")"
[ -d venv ] || { echo "Run setup_linux_mac.sh first."; exit 1; }
. venv/bin/activate
exec python brain.py "$@"
