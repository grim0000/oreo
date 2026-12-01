# Oreo offline brain (no Gemini, no internet)

Oreo normally talks through Google's Gemini Live. If Gemini isn't available in your country, or you'd
rather keep everything at home, you can run Oreo's "brain" on your own computer instead.

* **Hearing:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) turns your speech into text.
* **Thinking:** a local language model, Qwen3 8B, runs in [Ollama](https://ollama.com).
* **Voice:** [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) speaks the reply.

The robot finds the computer on your WiFi by itself. The chat, the faces and the robot's actions (dance, look,
move, emotes) all work the same way as with Gemini. No API key is needed, nothing goes to the internet, and it
costs nothing to run.

> **The AI runs on the computer, not on the robot.** An ESP32 is far too small for a language model. The
> computer has to stay on and be connected to the **same WiFi network** as Oreo while you talk.

---

## 1. What computer you need

A language model is heavy. On a weak machine it works, but every reply is slow.

| | **Recommended** (feels like a real conversation) | **Minimum** (works, but slow replies) |
|---|---|---|
| Graphics card | **NVIDIA GPU with 8 GB+ VRAM** (RTX 3060 / 4060 or better) | none: everything runs on the CPU |
| Processor | any recent 6-core or better | recent 8-core (Ryzen 5000+ / Intel 12th gen+) |
| Memory (RAM) | 16 GB | 16 GB |
| Free disk space | 12 GB | 12 GB |
| System | Windows 10/11 or Linux | Windows, Linux or macOS |

* **Apple Silicon Mac (M1/M2/M3/M4, 16 GB+):** works well. Ollama uses the Mac's GPU, and hearing runs on the CPU.
* **AMD graphics card:** Ollama can use some AMD cards for the model. Hearing runs on the CPU.
* **Weaker computer, or less than 8 GB VRAM:** use a smaller model, `qwen3:4b` or `qwen3:1.7b` (see step 7).
  It's faster, but less clever.
* **Laptops:** plug in the charger. On battery, the GPU is often slowed down a lot.

---

## 2. Get this version of the code

The offline brain is on the **`local-ai`** branch of the repository.

**With git:**
```
git clone -b local-ai https://github.com/grim0000/oreo.git
```

**Without git:** open https://github.com/grim0000/oreo/tree/local-ai, click **Code → Download ZIP** and unzip it.

You get:
* `firmware/`: the robot firmware, which adds the "Talk engine" switch.
* `local_ai/`: this folder, the brain that runs on the computer.

---

## 3. Flash the robot with this firmware

The robot needs the firmware from **this branch**. The firmware on `main` doesn't know about the offline brain.

1. Install [VS Code](https://code.visualstudio.com/) and the **PlatformIO** extension, or the PlatformIO CLI.
2. Connect Oreo's ESP32-S3 to the computer with a USB cable.
3. Upload:
   ```
   cd firmware
   pio run -e oreo -t upload
   ```
   (In VS Code: open the `firmware` folder, then PlatformIO → **oreo** → **Upload**.)

See [HANDBOOK.md](../HANDBOOK.md) for full flashing details and fixes for common upload problems.

---

## 4. Put Oreo on your home WiFi

The robot and the computer must be on the **same network**.

1. Join Oreo's own WiFi, **Oreo**, from your phone and open http://192.168.4.1.
2. Go to **Settings → WiFi / Network**, pick your home WiFi, enter its password and save.
3. Oreo restarts and joins your WiFi. Connect your phone and your computer to that same WiFi.

---

## 5. Install the software on the computer (once)

### Windows

1. Install **Python 3.11** from https://www.python.org/downloads/. On the first installer screen, tick
   **"Add python.exe to PATH"**.
2. Install **Ollama** from https://ollama.com/download and let it start. It runs quietly in the system tray.
3. **NVIDIA GPU:** make sure your graphics driver is up to date (from nvidia.com or the GeForce app).
4. Open the `local_ai` folder and double-click **`setup_windows.bat`**. It:
   * creates a private Python environment (`venv`),
   * installs the packages, plus the GPU packages if it finds an NVIDIA card,
   * downloads the voice and speech-detector models (~360 MB) into `local_ai/models/`,
   * downloads the language model with `ollama pull qwen3:8b` (~5 GB).

   It can take 10–30 minutes, depending on your internet. When it says **Setup done**, you're ready.

### Linux / macOS

1. Install Python 3.10–3.12 (`python3`) and Ollama (https://ollama.com/download).
2. In a terminal:
   ```
   cd local_ai
   bash setup_linux_mac.sh
   ```

---

## 6. Start the brain and talk

1. **Start the brain:**
   * Windows: double-click **`start_brain_windows.bat`**.
   * Linux/macOS: `bash start_brain.sh`.

   Wait until it prints:
   ```
   Oreo's brain is listening on port 8765: 192.168.x.x
   ```
   The first start takes longer, because Whisper downloads itself (~500 MB) and the model loads.
2. **Windows Firewall:** the first time, Windows asks whether Python may use the network. Tick **Private
   networks** and click **Allow**. If you miss it, see Troubleshooting below.
3. **Open Oreo's page** on your phone (Oreo's IP address on your home WiFi). Go to the **Talk** tab and open
   **Talk with Oreo**.
4. **Pick the Talk engine:**
   * **PC brain only (offline):** always uses your computer. Pick this if Gemini doesn't work for you.
   * **Auto:** uses the computer when it's running, otherwise Gemini.
   * **Gemini only:** the original.

   Under the selector it should say **"PC brain found (192.168.x.x:8765)"**. It can take up to 5 seconds after
   the brain starts.
5. **Talk:** tap **Talk** and speak normally. Oreo answers when you stop. You can talk over it to interrupt.

To stop the brain, close its window, or press Ctrl+C on Linux/macOS.

---

## 7. Options

Add these after the start command, for example `start_brain_windows.bat --model qwen3:4b`.

| Option | What it does |
|---|---|
| `--model qwen3:4b` | A smaller, faster model for weaker computers. Run `ollama pull qwen3:4b` first. Also `qwen3:1.7b`. |
| `--voice af_bella` | Another voice: `af_heart` (default), `af_bella`, `af_nicole`, `af_sky`, `am_michael`, `am_fenrir`, `am_puck`, `bf_emma` and more |
| `--speed 1.15` | Speaks faster (1.0 is normal) |
| `--device cpu` | Forces hearing onto the CPU, e.g. if the GPU gives errors |
| `--whisper small --lang auto` | Understands other languages too. The voice still has an English accent. |
| `--port 8765` | The network port (the robot finds it automatically) |

---

## 8. What's different from Gemini

* **No internet:** no web search, news or weather from the chat.
* **No vision:** if you ask Oreo to look at something, it says it can't see in offline mode.
* **English by default:** Kokoro is an English voice. See `--lang` above.
* **The personality presets still work:** the robot sends them to the brain just as it does to Gemini.
* **Speed depends on your computer.** On a recommended PC it feels close to real time. On CPU only, expect a few
  seconds per reply.

---

## Troubleshooting

**The page says "no PC brain on this network"**
* Make sure the brain window shows "listening".
* Make sure the robot and the computer are on the **same WiFi**. Guest networks, and some routers with
  "AP/client isolation", block devices from seeing each other.
* **Windows:** your WiFi must be a **Private** network (Settings → Network & internet → WiFi → your network →
  Private). Allow Python through the firewall: Windows Security → Firewall → *Allow an app through firewall* →
  tick **Private** for `python.exe`.
* VPN software on the computer can hide it from the local network. Turn the VPN off.

**"couldn't warm the model" or "reply failed" in the brain window**
* Ollama isn't running, or the model isn't downloaded. Start Ollama, then run `ollama pull qwen3:8b`, or the
  model you chose.

**"no usable NVIDIA GPU for whisper ... using the CPU"**
* This is fine: hearing works on the CPU, it's just a little slower.
* To use the GPU, update the NVIDIA driver, then in the `local_ai` folder:
  * Windows: `venv\Scripts\pip install -r requirements-gpu.txt`
  * Linux: `venv/bin/pip install -r requirements-gpu.txt`, and add the pip cuDNN/cuBLAS `lib` folders to
    `LD_LIBRARY_PATH`.

**Oreo hears itself, or keeps interrupting itself**
* Turn the robot's volume down a little, or move it further from noise.

**Replies are very slow**
* Use a smaller model (`--model qwen3:4b`).
* Close games and other GPU-heavy programs.
* Keep laptops plugged in.

**"models/... is missing"**
* Run `python download_models.py` in the `local_ai` folder, or run the setup script again.

---

## How it works (for the curious)

* `brain.py` speaks the same WebSocket JSON as Gemini Live, so the robot uses the same code for both.
* Every 2 seconds it announces itself on the network: UDP broadcast `OREO_BRAIN 8765` to port 8766.
* The robot connects to `ws://<computer>:8765/ws` and streams the microphone as 16 kHz audio.
* The brain sends back 24 kHz speech, transcripts and tool calls.
* The robot's actions come from the model writing short tags such as `[emote:dance]`, which the brain turns
  into the same tool calls Gemini would make.

| Robot web API | |
|---|---|
| `GET /brain` | which engine is set, and whether a PC brain was found |
| `GET /brain?mode=0` | Gemini only |
| `GET /brain?mode=1` | PC brain only |
| `GET /brain?mode=2` | Auto (default) |

Licence: GPL-3.0-or-later, like the rest of the firmware. The models have their own licences: Qwen3 is Apache-2.0,
Whisper is MIT, Kokoro is Apache-2.0 and Silero VAD is MIT.
