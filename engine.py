"""Speech engine for Bangla Voice: model loading, recording, transcription, pasting."""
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

QUALITY = {  # key: (faster-whisper name, mlx repo)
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
        import Quartz  # installed with pynput on macOS
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(src, 9, down)  # keycode 9 = V
            Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
    else:
        with kb.pressed(keyboard.Key.ctrl):
            kb.press("v"); kb.release("v")


class Engine:
    def __init__(self, events):
        self.events = events
        self.cfg = load_config()
        self.ready = False
        self.recording = False
        self.frames, self.stream = [], None
        self.jobs = queue.Queue()
        self.kb = keyboard.Controller()
        self.backend = None
        self.lock = threading.Lock()

    def emit(self, kind, val):
        self.events.put((kind, val))

    # ---------- startup
    def start(self):
        threading.Thread(target=self._load_model, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()
        c = self.cfg
        try:
            self.hk = keyboard.GlobalHotKeys({
                c["hotkey_record"]: self.toggle,
                c["hotkey_language"]: self.cycle_language,
                c["hotkey_quit"]: lambda: self.emit("quit", None)})
            self.hk.start()
        except Exception as e:
            self.emit("error", f"Hotkeys failed: {e}")

    def _load_model(self):
        self.ready = False
        fw_name, mlx_repo = QUALITY[self.cfg["quality"]]
        try:
            self.emit("status", "Downloading speech model (one time only, may take several minutes)…")
            if IS_ARM_MAC:
                from huggingface_hub import snapshot_download
                import mlx_whisper
                snapshot_download(mlx_repo)
                self.emit("status", "Loading model…")
                self.mlx, self.model_ref, self.backend = mlx_whisper, mlx_repo, "mlx"
                mlx_whisper.transcribe(np.zeros(SR, dtype=np.float32), path_or_hf_repo=mlx_repo)
            else:
                from faster_whisper import WhisperModel
                from faster_whisper.utils import download_model
                path = download_model(fw_name)
                self.emit("status", "Loading model…")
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
            self.emit("status", "Ready — press the hotkey and speak")
        except Exception as e:
            self.emit("error", f"Model error: {e}. Check internet connection (needed once).")

    def reload_model(self):
        threading.Thread(target=self._load_model, daemon=True).start()

    # ---------- settings
    def set_language(self, code):
        self.cfg["language"] = code; save_config(self.cfg)

    def set_quality(self, key):
        self.cfg["quality"] = key; save_config(self.cfg); self.reload_model()

    def cycle_language(self):
        code = LANGS[(LANGS.index(self.cfg["language"]) + 1) % len(LANGS)]
        self.set_language(code); self.emit("lang", code)

    # ---------- recording
    def toggle(self):
        if not self.ready:
            self.emit("status", "Model is still loading, please wait…"); return
        if not self.recording:
            try:
                self.frames = []
                self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32",
                                             callback=lambda d, f, t, s: self.frames.append(d.copy()))
                self.stream.start()
            except Exception as e:
                self.emit("error", f"Microphone problem: {e}"); return
            self.recording = True; beep("start"); self.emit("status", "● Recording… press hotkey again to stop")
        else:
            self.recording = False
            self.stream.stop(); self.stream.close()
            audio = np.concatenate(self.frames).flatten() if self.frames else np.zeros(0, np.float32)
            beep("stop"); self.emit("status", "Converting to text…")
            self.jobs.put((audio, self.cfg["language"]))

    # ---------- transcription
    def _prompt(self, lang):
        p = self.cfg["prompt_en"] if lang == "en" else self.cfg["prompt_bn"]
        gl = [g for g in self.cfg.get("glossary", []) if g.strip()]
        return p + (" " + ", ".join(gl) if gl else "")

    def _transcribe(self, audio, lang):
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
                if len(audio) < SR * 0.4 or float(np.sqrt(np.mean(audio ** 2))) < 0.003:
                    self.emit("status", "Ready (nothing heard)"); continue
                text = self._transcribe(audio, lang)
                for k, v in self.cfg.get("replacements", {}).items():
                    text = text.replace(k, v)
                text = text.strip()
                if text:
                    self._insert(text + " ")
                    self.emit("text", text)
                    if self.cfg.get("log"):
                        with open(os.path.join(app_dir(), "dictation_log.txt"), "a", encoding="utf-8") as f:
                            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\t{lang}\t{text}\n")
                self.emit("status", "Ready — press the hotkey and speak")
            except Exception as e:
                self.emit("error", f"Error: {e}")

    def _insert(self, text):
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        pyperclip.copy(text); time.sleep(0.05)
        paste_keystroke(self.kb); time.sleep(0.3)
        if old is not None:
            pyperclip.copy(old)
