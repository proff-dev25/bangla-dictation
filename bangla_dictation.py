#!/usr/bin/env python3
"""
Bangla + English voice dictation (offline, runs locally).
Press the hotkey, speak, press again -> text is typed into whatever app is focused
(Excel, Word, browser, CRM...).

Windows : faster-whisper (CPU or NVIDIA GPU)
Mac M1+ : mlx-whisper (Apple GPU / Metal)
"""
import json, os, platform, queue, subprocess, sys, threading, time
from datetime import datetime

import numpy as np
import pyperclip
import sounddevice as sd
from pynput import keyboard

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
IS_ARM_MAC = IS_MAC and platform.machine() == "arm64"
SR = 16000
HERE = os.path.dirname(os.path.abspath(__file__))

DEFAULTS = {
    "hotkey_record": "<ctrl>+<shift>+d",     # start / stop recording
    "hotkey_language": "<ctrl>+<shift>+l",   # cycle bn -> en -> auto
    "hotkey_quit": "<ctrl>+<shift>+q",
    "start_language": "bn",                  # bn | en | auto
    "model": "auto",                         # auto, or e.g. large-v3, medium, small
    "mlx_model": "mlx-community/whisper-large-v3-mlx",
    "beam_size": 5,
    "append_space": True,
    "log_file": "dictation_log.txt",         # "" to disable
    "prompt_bn": "এটি একটি গ্রাহক সেবা কেন্দ্রের কথোপকথন। গ্রাহকের অভিযোগ, অনুরোধ এবং সমাধান নিয়ে আলোচনা।",
    "prompt_en": "Customer support conversation about complaints, requests and resolutions.",
    "glossary": [],                          # company words, names, product names
    "replacements": {},                      # {"wrong text": "right text"}
    "voice_commands_enabled": False,
    "voice_commands": {"দাঁড়ি": "।", "কমা": ",", "প্রশ্নবোধক চিহ্ন": "?", "নতুন লাইন": "\n"},
}


def load_config():
    cfg = dict(DEFAULTS)
    path = os.path.join(HERE, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def beep(kind):
    try:
        if IS_WIN:
            import winsound
            winsound.Beep(1000 if kind == "start" else 600, 110)
        elif IS_MAC:
            name = "Pop" if kind == "start" else "Tink"
            subprocess.Popen(["afplay", f"/System/Library/Sounds/{name}.aiff"])
    except Exception:
        pass


class Transcriber:
    def __init__(self, cfg):
        self.cfg = cfg
        if IS_ARM_MAC:
            import mlx_whisper
            self.mlx = mlx_whisper
            self.backend = "mlx"
            self.model_name = cfg["mlx_model"] if cfg["model"] == "auto" else cfg["model"]
            print(f"[model] Apple Silicon (MLX): {self.model_name}")
            self.mlx.transcribe(np.zeros(SR, dtype=np.float32), path_or_hf_repo=self.model_name)  # warm-up
        else:
            from faster_whisper import WhisperModel
            try:
                import ctranslate2
                cuda = ctranslate2.get_cuda_device_count() > 0
            except Exception:
                cuda = False
            name = cfg["model"]
            if name == "auto":
                name = "large-v3" if cuda else "medium"
            device, compute = ("cuda", "float16") if cuda else ("cpu", "int8")
            print(f"[model] faster-whisper: {name} on {device} ({compute})")
            self.model = WhisperModel(name, device=device, compute_type=compute)
            self.backend = "fw"

    def _prompt(self, lang):
        base = self.cfg["prompt_en"] if lang == "en" else self.cfg["prompt_bn"]
        gl = self.cfg.get("glossary") or []
        if gl:
            base += " " + ", ".join(gl) + "।" if lang != "en" else " " + ", ".join(gl) + "."
        return base

    def transcribe(self, audio, lang):
        code = None if lang == "auto" else lang
        prompt = self._prompt(lang if lang != "auto" else "bn")
        if self.backend == "mlx":
            r = self.mlx.transcribe(
                audio, path_or_hf_repo=self.model_name, language=code,
                initial_prompt=prompt, condition_on_previous_text=False,
                temperature=0.0, no_speech_threshold=0.6,
            )
            return r["text"].strip()
        segs, _ = self.model.transcribe(
            audio, language=code, beam_size=self.cfg["beam_size"],
            vad_filter=True, vad_parameters={"min_silence_duration_ms": 500},
            initial_prompt=prompt, condition_on_previous_text=False, temperature=0.0,
        )
        return "".join(s.text for s in segs).strip()


class Recorder:
    def __init__(self):
        self.frames, self.stream = [], None

    def start(self):
        self.frames = []
        self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32",
                                     callback=lambda d, f, t, s: self.frames.append(d.copy()))
        self.stream.start()

    def stop(self):
        self.stream.stop(); self.stream.close(); self.stream = None
        return np.concatenate(self.frames).flatten() if self.frames else np.zeros(0, np.float32)


class App:
    LANGS = ["bn", "en", "auto"]

    def __init__(self):
        self.cfg = load_config()
        self.lang = self.cfg["start_language"]
        self.rec = Recorder()
        self.recording = False
        self.q = queue.Queue()
        self.kb = keyboard.Controller()
        print("Loading model (first run downloads it, needs internet once)...")
        self.tr = Transcriber(self.cfg)
        threading.Thread(target=self.worker, daemon=True).start()

    # ---- hotkeys
    def toggle(self):
        if not self.recording:
            try:
                self.rec.start()
            except Exception as e:
                print(f"[error] microphone: {e}"); return
            self.recording = True
            beep("start"); print(f"● Recording... [{self.lang}]")
        else:
            self.recording = False
            audio = self.rec.stop()
            beep("stop"); print("■ Processing...")
            self.q.put((audio, self.lang))

    def cycle_lang(self):
        self.lang = self.LANGS[(self.LANGS.index(self.lang) + 1) % len(self.LANGS)]
        names = {"bn": "বাংলা (Bangla)", "en": "English", "auto": "Auto-detect"}
        print(f"Language -> {names[self.lang]}")

    def quit(self):
        print("Bye."); os._exit(0)

    # ---- processing
    def worker(self):
        while True:
            audio, lang = self.q.get()
            try:
                if len(audio) < SR * 0.4 or float(np.sqrt(np.mean(audio ** 2))) < 0.003:
                    print("(too short / silent, ignored)"); continue
                text = self.postprocess(self.tr.transcribe(audio, lang))
                if text:
                    self.insert(text); self.log(text); print(f"✔ {text}")
            except Exception as e:
                print(f"[error] {e}")

    def postprocess(self, text):
        if self.cfg["voice_commands_enabled"]:
            for k, v in self.cfg["voice_commands"].items():
                text = text.replace(k, v)
        for k, v in self.cfg["replacements"].items():
            text = text.replace(k, v)
        text = text.strip()
        return text + " " if text and self.cfg["append_space"] else text

    def insert(self, text):
        """Clipboard paste: the only reliable way to type Bangla Unicode into any app."""
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        pyperclip.copy(text)
        time.sleep(0.05)
        mod = keyboard.Key.cmd if IS_MAC else keyboard.Key.ctrl
        with self.kb.pressed(mod):
            self.kb.press("v"); self.kb.release("v")
        time.sleep(0.3)
        if old is not None:
            pyperclip.copy(old)

    def log(self, text):
        if self.cfg["log_file"]:
            with open(os.path.join(HERE, self.cfg["log_file"]), "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\t{self.lang}\t{text}\n")

    def run(self):
        c = self.cfg
        print("\n=== Bangla/English Dictation ready ===")
        print(f"Start/Stop : {c['hotkey_record']}\nLanguage   : {c['hotkey_language']}\nQuit       : {c['hotkey_quit']}")
        print(f"Current language: {self.lang}\nClick where you want text, press Start, speak, press Stop.\n")
        with keyboard.GlobalHotKeys({c["hotkey_record"]: self.toggle,
                                     c["hotkey_language"]: self.cycle_lang,
                                     c["hotkey_quit"]: self.quit}) as h:
            h.join()


if __name__ == "__main__":
    App().run()
