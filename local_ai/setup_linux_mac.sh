#!/usr/bin/env bash
# Oreo offline brain - one-time setup on Linux or macOS:  bash setup_linux_mac.sh
set -e
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Install Python 3.10-3.12 first."; exit 1; }
command -v ollama >/dev/null || { echo "Install Ollama first (ollama.com), then run this again."; exit 1; }
[ -d venv ] || python3 -m venv venv
. venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
if command -v nvidia-smi >/dev/null; then pip install -r requirements-gpu.txt; fi
python download_models.py
ollama pull qwen3:8b
echo; echo "Setup done. Start the brain with:  bash start_brain.sh"
