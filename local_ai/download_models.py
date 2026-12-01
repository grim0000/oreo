# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sunil J and the Oreo contributors
"""Downloads the voice (Kokoro) and the speech detector (Silero VAD) into models/ (~360 MB, once).
Whisper downloads itself the first time brain.py runs. The thinking model comes from Ollama (ollama pull)."""
import os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
FILES = [
    ("kokoro-v1.0.onnx", "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx", 325532387),
    ("voices-v1.0.bin", "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin", 28214398),
    ("silero_vad.onnx", "https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad.onnx", 2327524),
]
os.makedirs(MODELS, exist_ok=True)
for name, url, size in FILES:
    path = os.path.join(MODELS, name)
    if os.path.isfile(path) and os.path.getsize(path) == size:
        print(f"{name}: already here")
        continue
    print(f"{name}: downloading {size / 1e6:.0f} MB ...")
    tmp = path + ".part"

    def hook(n, bs, total):
        done = min(n * bs, total if total > 0 else size)
        sys.stdout.write(f"\r  {done / 1e6:6.1f} / {size / 1e6:.1f} MB")
        sys.stdout.flush()

    urllib.request.urlretrieve(url, tmp, hook)
    print()
    if os.path.getsize(tmp) != size:
        os.remove(tmp)
        sys.exit(f"{name}: the download was the wrong size - try again")
    os.replace(tmp, path)
print("All models are in", MODELS)
