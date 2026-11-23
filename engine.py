"""Speech engine for Bangla Voice."""
import json, os, platform, queue, subprocess, sys, threading, time
from datetime import datetime

import numpy as np
import pyperclip
import sounddevice as sd
from pynput import keyboard

APP = "BanglaVoice"
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
IS_ARM_MAC = IS_MAC and platform.machine() == "arm64"
SR = 16000

QUALITY = {
    "fast": ("small", "mlx-community/whisper-small-mlx"),
    "balanced": ("medium", "mlx-community/whisper-medium-mlx"),
    "best": ("large-v3", "mlx-community/whisper-large-v3-mlx"),
}


def app_dir():
    if IS_WIN:
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    elif IS_MAC:
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.path.expanduser("~/.config")
    p = os.path.join(base, APP)
    os.makedirs(p, exist_ok=True)
    return p


DEFAULTS = {
    "language": "bn",
    "quality": "best" if IS_ARM_MAC else "balanced",
    "hotkey_record": "<ctrl>+<shift>+d",
    "hotkey_language": "<ctrl>+<shift>+l",
    "hotkey_quit": "<ctrl>+<shift>+q",
    "glossary": [],
    "replacements": {},
    "log": True,
    "engine": "local",                 # local | cloud
    "elevenlabs_key": "",
    "elevenlabs_model": "scribe_v2",
    "prompt_bn": "এটি একটি গ্রাহক সেবা কেন্দ্রের কথোপকথন। গ্রাহকের অভিযোগ, অনুরোধ এবং সমাধান নিয়ে আলোচনা।",
    "prompt_en": "Customer support conversation about complaints, requests and resolutions.",
}
LANGS = ["bn", "en", "auto"]


def load_config():
    cfg = dict(DEFAULTS)
    p = os.path.join(app_dir(), "config.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def save_config(cfg):
    with open(os.path.join(app_dir(), "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def beep(kind):
    try:
        if IS_WIN:
            import winsound
            winsound.Beep(1000 if kind == "start" else 600, 100)
        elif IS_MAC:
            subprocess.Popen(["afplay", f"/System/Library/Sounds/{'Pop' if kind == 'start' else 'Tink'}.aiff"])
    except Exception:
        pass


def paste_keystroke(kb):
    if IS_MAC:
        import Quartz
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(src, 9, down)  # 9 = V
            Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
            time.sleep(0.02)
    else:
        with kb.pressed(keyboard.Key.ctrl):
            kb.press("v"); kb.release("v")


class Engine:
    def __init__(self, events):
        self.events = events
        self.cfg = load_config()
        self.ready = False
        self.busy = False
        self.recording = False
        self.frames, self.stream = [], None
        self.level, self.peak = 0.0, 0.0
        self.rec_t0 = 0.0
        self.jobs = queue.Queue()
        self.kb = keyboard.Controller()
        self.backend = None

    def emit(self, kind, val=None):
        self.events.put((kind, val))

    def state(self, name, msg=""):
        self.emit("state", (name, msg))

    # ---------- startup
    def start(self):
        threading.Thread(target=self._load_model, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()
        c = self.cfg
        try:
            self.hk = keyboard.GlobalHotKeys({
                c["hotkey_record"]: self.toggle,
                c["hotkey_language"]: self.cycle_language,
                c["hotkey_quit"]: lambda: self.emit("quit")})
            self.hk.start()
        except Exception as e:
            self.state("error", f"Hotkeys failed: {e}")

    def _load_model(self):
        self.ready = False
        if self.cfg.get("engine") == "cloud":
            self.ready = True
            if self.cfg.get("elevenlabs_key", "").strip():
                self.state("ready")
            else:
                self.state("error", "Cloud engine needs an API key. Click Settings and paste your ElevenLabs key.")
            return
        fw_name, mlx_repo = QUALITY[self.cfg["quality"]]
        try:
            self.state("loading", "Downloading speech model (first time only, can take 10-30 min)…")
            if IS_ARM_MAC:
                from huggingface_hub import snapshot_download
                import mlx_whisper
                snapshot_download(mlx_repo)
                self.state("loading", "Loading model…")
                self.mlx, self.model_ref, self.backend = mlx_whisper, mlx_repo, "mlx"
                mlx_whisper.transcribe(np.zeros(SR, dtype=np.float32), path_or_hf_repo=mlx_repo)
            else:
                from faster_whisper import WhisperModel
                from faster_whisper.utils import download_model
                path = download_model(fw_name)
                self.state("loading", "Loading model…")
                try:
                    import ctranslate2
                    cuda = ctranslate2.get_cuda_device_count() > 0
                except Exception:
                    cuda = False
                dev, ct = ("cuda", "float16") if cuda else ("cpu", "int8")
                try:
                    self.model = WhisperModel(path, device=dev, compute_type=ct)
                except Exception:
                    self.model = WhisperModel(path, device="cpu", compute_type="int8")
                self.backend = "fw"
            self.ready = True
            self.state("ready")
        except Exception as e:
            self.state("error", f"Model error: {e}. Check internet (needed once).")

    def reload_model(self):
        threading.Thread(target=self._load_model, daemon=True).start()

    # ---------- settings
    def set_language(self, code):
        self.cfg["language"] = code; save_config(self.cfg)

    def set_engine(self, name):
        self.cfg["engine"] = name; save_config(self.cfg); self.reload_model()

    def set_quality(self, key):
        self.cfg["quality"] = key; save_config(self.cfg); self.reload_model()

    def cycle_language(self):
        code = LANGS[(LANGS.index(self.cfg["language"]) + 1) % len(LANGS)]
        self.set_language(code); self.emit("lang", code)

    # ---------- recording
    def _cb(self, indata, frames, t, status):
        self.frames.append(indata.copy())
        lv = float(np.sqrt(np.mean(indata ** 2)))
        self.level = lv
        self.peak = max(self.peak, lv)

    def toggle(self):
        if not self.ready:
            self.state("loading", "Model is still loading, please wait…"); return
        if self.busy:
            return
        if (not self.recording and self.cfg.get("engine") == "cloud"
                and not self.cfg.get("elevenlabs_key", "").strip()):
            self.state("error", "Cloud engine needs an API key. Click Settings and paste your ElevenLabs key.")
            return
        if not self.recording:
            try:
                self.frames, self.peak, self.level = [], 0.0, 0.0
                self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=self._cb)
                self.stream.start()
            except Exception as e:
                self.state("error", f"Microphone problem: {e}"); return
            self.recording = True
            self.rec_t0 = time.time()
            beep("start"); self.state("recording")
        else:
            self.recording = False
            try:
                self.stream.stop(); self.stream.close()
            except Exception:
                pass
            self.level = 0.0
            audio = np.concatenate(self.frames).flatten() if self.frames else np.zeros(0, np.float32)
            beep("stop")
            if self.peak < 0.002:
                self.state("error", "No sound from the microphone. Allow Microphone for BanglaVoice "
                                    "(System Settings > Privacy & Security > Microphone), then restart the app.")
                return
            self.busy = True
            self.state("converting")
            self.jobs.put((audio, self.cfg["language"]))

    # ---------- transcription
    def _prompt(self, lang):
        p = self.cfg["prompt_en"] if lang == "en" else self.cfg["prompt_bn"]
        gl = [g for g in self.cfg.get("glossary", []) if g.strip()]
        return p + (" " + ", ".join(gl) if gl else "")

    def _cloud(self, audio, lang):
        import io, wave, requests
        key = self.cfg.get("elevenlabs_key", "").strip()
        pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
        wav = buf.getvalue()
        models = [self.cfg.get("elevenlabs_model", "scribe_v2")]
        if "scribe_v1" not in models:
            models.append("scribe_v1")
        last = ""
        for m in models:
            data = {"model_id": m, "tag_audio_events": "false"}
            if lang == "bn":
                data["language_code"] = "ben"
            elif lang == "en":
                data["language_code"] = "eng"
            r = requests.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": key},
                              data=data, files={"file": ("audio.wav", wav, "audio/wav")}, timeout=120)
            if r.status_code == 200:
                return r.json().get("text", "").strip()
            if r.status_code in (401, 403):
                raise RuntimeError("ElevenLabs rejected the API key (check the key and that Speech-to-Text is allowed).")
            last = f"{r.status_code}: {r.text[:200]}"
        raise RuntimeError(f"ElevenLabs error {last}")

    def _transcribe(self, audio, lang):
        if self.cfg.get("engine") == "cloud":
            return self._cloud(audio, lang)
        code = None if lang == "auto" else lang
        prompt = self._prompt("en" if lang == "en" else "bn")
        if self.backend == "mlx":
            r = self.mlx.transcribe(audio, path_or_hf_repo=self.model_ref, language=code,
                                    initial_prompt=prompt, condition_on_previous_text=False, temperature=0.0)
            return r["text"].strip()
        segs, _ = self.model.transcribe(audio, language=code, beam_size=5, vad_filter=True,
                                        initial_prompt=prompt, condition_on_previous_text=False, temperature=0.0)
        return "".join(s.text for s in segs).strip()

    def _worker(self):
        while True:
            audio, lang = self.jobs.get()
            try:
                text = self._transcribe(audio, lang) if len(audio) > SR * 0.3 else ""
                for k, v in self.cfg.get("replacements", {}).items():
                    text = text.replace(k, v)
                text = text.strip()
                if text:
                    self.emit("text", text)
                    self._insert(text + " ")
                    if self.cfg.get("log"):
                        with open(os.path.join(app_dir(), "dictation_log.txt"), "a", encoding="utf-8") as f:
                            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\t{lang}\t{text}\n")
                    self.state("ready")
                else:
                    self.state("ready", "Could not understand any speech. Speak clearly and closer to the mic.")
            except Exception as e:
                self.state("error", f"Error: {e}")
            finally:
                self.busy = False

    def _insert(self, text):
        pyperclip.copy(text)  # stays in clipboard so Cmd/Ctrl+V also works manually
        evt = threading.Event()
        self.emit("prepare_paste", evt)      # UI returns focus to the other app
        evt.wait(2.0)
        time.sleep(0.5 if IS_MAC else 0.25)
        paste_keystroke(self.kb)
        time.sleep(0.3)
        self.emit("after_paste")
