# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Sunil J and the Oreo contributors
"""Oreo's offline brain: runs on a PC on your network, talks to the robot like Gemini Live does.

The robot connects with a WebSocket (plain, on the local network - no internet anywhere) and speaks the
same JSON as Google's BidiGenerateContent: setup -> setupComplete, realtimeInput audio (16 kHz PCM)
in, serverContent (audio 24 kHz, transcriptions, turnComplete, interrupted) and toolCall out.

  hearing:  silero VAD (speech start / end) + faster-whisper (NVIDIA GPU, or the CPU)
  thinking: a local model through Ollama, with the robot's own tools (move, emote, look, face ...)
  voice:    Kokoro (local TTS), a sentence at a time while the model is still writing (Oreo starts talking early)

The robot finds this PC by itself: a UDP "OREO_BRAIN <port>" announcement every 2 s on every local network.

  python brain.py [--model qwen3:8b] [--whisper small.en] [--voice af_heart] [--device auto|cuda|cpu]

Setup: see README.md in this folder.
"""
import argparse, asyncio, base64, json, os, re, socket, sys, time, uuid

import numpy as np
from scipy.signal import resample_poly

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
# Windows + NVIDIA: cuDNN / cuBLAS come as pip wheels (requirements-gpu.txt); make their DLLs findable
if hasattr(os, "add_dll_directory"):
    for _d in ("cudnn", "cublas"):
        _p = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", _d, "bin")
        if os.path.isdir(_p):
            os.add_dll_directory(_p)
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
os.environ.setdefault("HF_HOME", os.path.join(MODELS, "huggingface"))

ap = argparse.ArgumentParser()
ap.add_argument("--model", default="qwen3:8b")
ap.add_argument("--whisper", default="small.en")
ap.add_argument("--voice", default="af_heart", help="a Kokoro voice, e.g. af_heart, af_bella, am_michael, bf_emma")
ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="where Whisper (hearing) runs")
ap.add_argument("--lang", default="en", help="what you speak: en, or 'auto' with a multilingual --whisper (e.g. small)")
ap.add_argument("--speed", type=float, default=1.05)
ap.add_argument("--port", type=int, default=8765)
ap.add_argument("--ollama", default="http://127.0.0.1:11434")
ARGS = ap.parse_args()

import httpx
import websockets
from faster_whisper import WhisperModel
import onnxruntime as ort


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- models (loaded once)
for _f in ("kokoro-v1.0.onnx", "voices-v1.0.bin", "silero_vad.onnx"):
    if not os.path.isfile(os.path.join(MODELS, _f)):
        sys.exit(f"models/{_f} is missing - run:  python download_models.py")
LANG = None if ARGS.lang == "auto" else ARGS.lang


def load_whisper():
    if ARGS.device in ("auto", "cuda"):
        try:
            w = WhisperModel(ARGS.whisper, device="cuda", compute_type="float16", download_root=os.path.join(MODELS, "whisper"))
            w.transcribe(np.zeros(16000, dtype=np.float32), language=LANG, beam_size=1)  # (the first GPU run is slow: now)
            log("whisper", ARGS.whisper, "on the GPU")
            return w
        except Exception as e:
            if ARGS.device == "cuda":
                raise
            log("no usable NVIDIA GPU for whisper (", str(e)[:80], ") - using the CPU (slower)")
    w = WhisperModel(ARGS.whisper, device="cpu", compute_type="int8", download_root=os.path.join(MODELS, "whisper"))
    log("whisper", ARGS.whisper, "on the CPU")
    return w


log("loading whisper", ARGS.whisper, "...")
WHISPER = load_whisper()
log("loading the voice", ARGS.voice)
from kokoro_onnx import Kokoro
KOKORO = Kokoro(os.path.join(MODELS, "kokoro-v1.0.onnx"), os.path.join(MODELS, "voices-v1.0.bin"))
KOKORO.create("Hello there.", voice=ARGS.voice, speed=ARGS.speed, lang="en-us")  # (warm)


class Vad:
    """Silero VAD v5 straight through onnxruntime (the silero_vad package pulls in a broken torchaudio)."""
    def __init__(self, path):
        self.s = ort.InferenceSession(path, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self):
        self.state = np.zeros((2, 1, 128), dtype=np.float32)
        self.ctx = np.zeros((1, 64), dtype=np.float32)

    def __call__(self, frame512: np.ndarray) -> float:
        x = np.concatenate([self.ctx, frame512.reshape(1, -1)], axis=1)
        out, self.state = self.s.run(None, {"input": x, "state": self.state, "sr": np.array(16000, dtype=np.int64)})
        self.ctx = x[:, -64:]
        return float(out[0][0])


VAD_PATH = os.path.join(MODELS, "silero_vad.onnx")


def transcribe(pcm16k: np.ndarray) -> str:
    segs, _ = WHISPER.transcribe(pcm16k.astype(np.float32) / 32768.0, language=LANG, beam_size=1,
                                 vad_filter=False, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segs).strip()


def tts_24k(text: str) -> np.ndarray:
    """The voice -> int16 at 24 kHz (what the robot plays)."""
    a, sr = KOKORO.create(text, voice=ARGS.voice, speed=ARGS.speed, lang="en-us")
    a = np.asarray(a, dtype=np.float32)
    if sr != 24000:
        from math import gcd
        g = gcd(24000, sr)
        a = resample_poly(a, 24000 // g, sr // g)
    return np.clip(a * 32767, -32768, 32767).astype(np.int16)


# ---------------------------------------------------------------- Gemini tool schema -> Ollama
def conv_schema(s):
    if not isinstance(s, dict):
        return s
    out = {}
    for k, v in s.items():
        if k == "type" and isinstance(v, str):
            out["type"] = v.lower()
        elif k == "properties":
            out["properties"] = {pk: conv_schema(pv) for pk, pv in v.items()}
        elif k == "items":
            out["items"] = conv_schema(v)
        else:
            out[k] = v
    return out


def tools_from_setup(tools):
    out = []
    for t in tools or []:
        for f in t.get("functionDeclarations", []):
            if f.get("name") in ("search_web",):  # no internet here
                continue
            fn = {"name": f["name"], "description": f.get("description", "")}
            fn["parameters"] = conv_schema(f.get("parameters", {"type": "object", "properties": {}}))
            out.append({"type": "function", "function": fn})
    return out


def tag_spec(tools):
    """The robot's tools as [name:value] tags the model writes into its reply (Ollama drops native tool calls
    when thinking is off, and thinking costs 2-3 s): {name: (string arg key, enum, number arg key)}"""
    spec = {}
    for t in tools:
        f = t["function"]
        props = f.get("parameters", {}).get("properties", {}) or {}
        skey = next((k for k, v in props.items() if v.get("type") == "string"), None)
        bkey = next((k for k, v in props.items() if v.get("type") == "boolean"), None)
        nkey = next((k for k, v in props.items() if v.get("type") in ("number", "integer")), None)
        enum = props.get(skey, {}).get("enum") if skey else None
        spec[f["name"]] = (skey, enum, nkey, bkey)
    return spec


def tag_prompt(spec):
    if not spec:
        return ""
    lines = []
    for name, (skey, enum, nkey, bkey) in spec.items():
        if name in ("remember", "get_time", "status"):
            continue
        if enum:
            lines.append(f"[{name}:X] X one of {', '.join(enum)}" + (" (optionally a number after it, e.g. [move:walk_forward 3])" if nkey and name == "move" else ""))
        elif nkey:
            lines.append(f"[{name}:N] N a number")
        elif bkey:
            lines.append(f"[{name}:true] or [{name}:false]")
        else:
            lines.append(f"[{name}]")
    return (" To make your body do something, put an action tag in your reply, e.g. 'Sure! [emote:dance]'."
            " Available tags: " + "; ".join(lines) + ". Only use these tags, exactly as written, at most two per reply."
            " Never read a tag out or explain it.")


TAG = re.compile(r"\[([a-z_]+)(?::\s*([a-z_0-9.]+))?(?:\s+([0-9.]+))?\]", re.I)


def tags_to_calls(text, spec):
    calls = []
    for m in TAG.finditer(text):
        name, val, num = m.group(1).lower(), m.group(2), m.group(3)
        if name not in spec:
            continue
        skey, enum, nkey, bkey = spec[name]
        args = {}
        if val is not None:
            if skey and (not enum or val in enum):
                args[skey] = val
            elif nkey and re.fullmatch(r"[0-9.]+", val):
                args[nkey] = float(val)
            elif bkey:
                args[bkey] = val.lower() == "true"
            else:
                continue
        if num and nkey:
            args[nkey] = float(num)
        calls.append({"id": "pc-" + uuid.uuid4().hex[:8], "name": name, "args": args})
    return calls


SENT_END = re.compile(r"([.!?]+[\"')\]]?\s+|\n+)")
OFFLINE_NOTE = (" You are running offline on a computer on the local network right now: no internet, no web search."
                " Answer in one or two short spoken sentences - no lists, no emojis, no markdown."
                " When asked to move, dance, look or show a face, call the matching tool and say a few words.")


# ---------------------------------------------------------------- one robot connection
class Session:
    def __init__(self, ws):
        self.ws = ws
        self.system = "You are Oreo, a small friendly four-legged robot."
        self.tools = []
        self.spec = {}
        self.history = []
        self.buf = np.zeros(0, dtype=np.int16)    # mic audio not yet run through the VAD
        self.speech = []                           # the current utterance
        self.pre = []                              # ~0.3 s before the speech started
        self.talking = False
        self.silent_ms = 0
        self.voiced_ms = 0
        self.reply_task = None
        self.speaking_until = 0.0                  # roughly when the robot finishes playing our audio
        self.vad = Vad(VAD_PATH)                   # (its own state: one per robot)

    async def send(self, obj):
        await self.ws.send(json.dumps(obj))

    # -------- the robot's messages
    async def handle(self, msg):
        if "setup" in msg:
            st = msg["setup"]
            try:
                self.system = st["systemInstruction"]["parts"][0]["text"]
            except Exception:
                pass
            self.tools = tools_from_setup(st.get("tools"))
            self.spec = tag_spec(self.tools)
            log(f"setup: {len(self.system)} chars of persona, {len(self.tools)} tools")
            await self.send({"setupComplete": {}})
            return
        ri = msg.get("realtimeInput")
        if ri:
            if "audio" in ri:
                pcm = np.frombuffer(base64.b64decode(ri["audio"]["data"]), dtype=np.int16)
                await self.on_audio(pcm)
            if ri.get("audioStreamEnd") and self.talking:
                await self.end_utterance()
            if ri.get("text"):
                await self.user_turn(ri["text"])
            return
        cc = msg.get("clientContent")
        if cc:
            texts = [p["text"] for t in cc.get("turns", []) for p in t.get("parts", []) if "text" in p]
            has_img = any("inlineData" in p for t in cc.get("turns", []) for p in t.get("parts", []))
            if has_img and not texts:
                texts = ["(A photo was taken but you can't see images in offline mode - say so briefly.)"]
            if texts and cc.get("turnComplete", True):
                await self.user_turn(" ".join(texts))
            return
        if "toolResponse" in msg:
            return  # (the tools were already counted as done)

    # -------- hearing
    async def on_audio(self, pcm):
        self.buf = np.concatenate([self.buf, pcm])
        while len(self.buf) >= 512:
            fr, self.buf = self.buf[:512], self.buf[512:]
            p = self.vad(fr.astype(np.float32) / 32768.0)
            # while the robot talks its own voice comes back through the mic: a stricter ear then
            busy = time.time() < self.speaking_until
            thr = 0.85 if busy else 0.5
            if not self.talking:
                self.pre.append(fr)
                self.pre = self.pre[-10:]  # ~0.32 s
                if p > thr:
                    self.voiced_ms += 32
                    if self.voiced_ms >= (256 if busy else 96):
                        await self.start_utterance()
                else:
                    self.voiced_ms = 0
            else:
                self.speech.append(fr)
                if p > 0.35:
                    self.silent_ms = 0
                else:
                    self.silent_ms += 32
                    if self.silent_ms >= 650:
                        await self.end_utterance()

    async def start_utterance(self):
        self.talking, self.silent_ms, self.voiced_ms = True, 0, 0
        self.speech = list(self.pre)
        self.pre = []
        if self.reply_task and not self.reply_task.done():  # talked over it: stop
            self.reply_task.cancel()
            self.speaking_until = 0
            await self.send({"serverContent": {"interrupted": True}})
        await self.send({"voiceActivity": {"voiceActivityType": "ACTIVITY_START"}})

    async def end_utterance(self):
        self.talking = False
        audio = np.concatenate(self.speech) if self.speech else np.zeros(0, np.int16)
        self.speech = []
        await self.send({"voiceActivity": {"voiceActivityType": "ACTIVITY_END"}})
        if len(audio) < 16000 * 0.3:
            return
        t0 = time.time()
        text = await asyncio.to_thread(transcribe, audio)
        log(f"heard ({(time.time() - t0) * 1000:.0f} ms): {text!r}")
        if not text or len(text) < 2:
            return
        await self.send({"serverContent": {"inputTranscription": {"text": text}}})
        await self.user_turn(text, t_end=t0)

    # -------- thinking + speaking
    async def user_turn(self, text, t_end=None):
        if self.reply_task and not self.reply_task.done():
            self.reply_task.cancel()
        self.history.append({"role": "user", "content": text})
        self.history = self.history[-16:]
        self.reply_task = asyncio.create_task(self.reply(t_end or time.time()))

    async def say(self, sentence, first, t_end):
        sentence = sentence.strip()
        if not re.search(r"[A-Za-z0-9]", sentence):
            return first
        audio = await asyncio.to_thread(tts_24k, sentence)
        if first:
            log(f"first audio {(time.time() - t_end) * 1000:.0f} ms after you stopped")
        await self.send({"serverContent": {"outputTranscription": {"text": sentence + " "}}})
        step = 6000  # 0.25 s a message
        for i in range(0, len(audio), step):
            data = base64.b64encode(audio[i:i + step].tobytes()).decode()
            await self.send({"serverContent": {"modelTurn": {"parts": [
                {"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": data}}]}}})
        self.speaking_until = max(self.speaking_until, time.time()) + len(audio) / 24000.0
        return False

    async def speak_part(self, part, first, t_end):
        """A sentence: its action tags go to the robot first, the rest is spoken."""
        calls = tags_to_calls(part, self.spec)
        if calls:
            log("tools:", [(c["name"], c["args"]) for c in calls])
            await self.send({"toolCall": {"functionCalls": calls}})
        clean = TAG.sub("", part)
        clean = re.sub(r"[*_#`]+", "", clean)
        return await self.say(clean, first, t_end)

    async def reply(self, t_end):
        msgs = [{"role": "system", "content": self.system + OFFLINE_NOTE + tag_prompt(self.spec)}] + self.history
        first = True
        spoken = ""
        try:
            body = {"model": ARGS.model, "messages": msgs, "stream": True, "think": False,
                    "keep_alive": "60m", "options": {"temperature": 0.7, "num_predict": 160}}
            pending = ""
            async with httpx.AsyncClient(timeout=60) as cl:
                async with cl.stream("POST", ARGS.ollama + "/api/chat", json=body) as r:
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        j = json.loads(line)
                        piece = j.get("message", {}).get("content", "")
                        if piece:
                            pending += piece
                            spoken += piece
                            if first and not SENT_END.search(pending):  # the opening: out at the first comma
                                mc = re.search(r",\s", pending)
                                if mc and mc.end() >= 12 and pending[:mc.end()].count("[") == pending[:mc.end()].count("]"):
                                    first = await self.speak_part(pending[:mc.end()], first, t_end)
                                    pending = pending[mc.end():]
                            while True:  # a whole sentence ready (not inside a tag): out now
                                mt = SENT_END.search(pending)
                                if not mt or pending[:mt.end()].count("[") > pending[:mt.end()].count("]"):
                                    break
                                first = await self.speak_part(pending[:mt.end()], first, t_end)
                                pending = pending[mt.end():]
                        if j.get("done"):
                            break
            if pending.strip():
                first = await self.speak_part(pending, first, t_end)
            if spoken.strip():
                self.history.append({"role": "assistant", "content": spoken.strip()})
            await self.send({"serverContent": {"turnComplete": True}})
            log(f"reply: {spoken.strip()!r}")
        except asyncio.CancelledError:
            if spoken.strip():
                self.history.append({"role": "assistant", "content": spoken.strip() + " ..."})
            raise
        except Exception as e:
            log("reply failed:", e)
            await self.say("Sorry, my brain hiccuped. Say that again?", True, t_end)
            await self.send({"serverContent": {"turnComplete": True}})


async def serve(ws):
    peer = ws.remote_address
    log("robot connected from", peer)
    s = Session(ws)
    try:
        async for raw in ws:
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8", "ignore")
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            await s.handle(msg)
    except websockets.ConnectionClosed:
        pass
    finally:
        if s.reply_task:
            s.reply_task.cancel()
        log("robot disconnected", peer)


# ---------------------------------------------------------------- "I'm here" for the robot
def local_ipv4s():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return [i for i in ips if not i.startswith("127.")]


async def announce():
    msg = f"OREO_BRAIN {ARGS.port}".encode()
    while True:
        for ip in local_ipv4s():
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((ip, 0))
                s.sendto(msg, (ip.rsplit(".", 1)[0] + ".255", 8766))
                s.sendto(msg, ("255.255.255.255", 8766))
                s.close()
            except Exception:
                pass
        await asyncio.sleep(2)


async def warm():
    # the model into the GPU now (the first answer would wait for it)
    try:
        async with httpx.AsyncClient(timeout=180) as cl:
            await cl.post(ARGS.ollama + "/api/chat", json={"model": ARGS.model, "messages": [{"role": "user", "content": "hi"}],
                                                          "stream": False, "think": False, "keep_alive": "60m",
                                                          "options": {"num_predict": 1}})
        log("model warm:", ARGS.model)
    except Exception as e:
        log("couldn't warm the model:", e)


async def main():
    await warm()
    asyncio.create_task(announce())
    async with websockets.serve(serve, "0.0.0.0", ARGS.port, max_size=8 * 1024 * 1024, ping_interval=20):
        log(f"Oreo's brain is listening on port {ARGS.port}: {', '.join(local_ipv4s())}")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
