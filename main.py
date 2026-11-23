"""Bangla Voice - desktop window."""
import multiprocessing
multiprocessing.freeze_support()  # stops frozen app from re-launching itself
import os, queue, subprocess, sys, time, tkinter as tk
from tkinter import ttk, messagebox

from engine import Engine, IS_MAC, IS_WIN, save_config

COL = {"loading": "#c77d00", "ready": "#1a8f3c", "recording": "#d62828",
       "converting": "#1d6fd6", "error": "#8b0000"}
QUALITY_LABELS = {"Fast (small PC)": "fast", "Balanced": "balanced", "Best accuracy (slower)": "best"}

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    _u = ctypes.windll.user32

    def fg_info():
        h = _u.GetForegroundWindow(); pid = wintypes.DWORD()
        _u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        return h, pid.value


def mac_perms():
    ax = inp = None
    try:
        from ApplicationServices import AXIsProcessTrusted
        ax = bool(AXIsProcessTrusted())
    except Exception:
        pass
    try:
        import Quartz
        inp = bool(Quartz.CGPreflightListenEventAccess())
    except Exception:
        pass
    return ax, inp


def mac_front_is_us():
    from AppKit import NSWorkspace
    return NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier() == os.getpid()


class UI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Bangla Voice")
        self.root.geometry("470x700")
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.events = queue.Queue()
        self.engine = Engine(self.events)
        c = self.engine.cfg
        self.state, self.note, self.hidden, self.target = "loading", None, False, None
        self.ax = None
        P = {"padx": 14, "pady": 5}

        # bottom row first so it is never cut off
        bottom = tk.Frame(self.root); bottom.pack(side="bottom", fill="x", **P)
        ttk.Button(bottom, text="Settings (words / corrections)", command=self.open_settings).pack(side="left")
        ttk.Button(bottom, text="QUIT", command=self.quit).pack(side="right")

        self.banner = tk.Label(self.root, text="Starting…", font=("Helvetica", 15, "bold"),
                               fg="white", bg=COL["loading"], wraplength=430, pady=14)
        self.banner.pack(fill="x", padx=14, pady=(14, 6))

        self.big = tk.Label(self.root, text="Please wait…", font=("Helvetica", 18, "bold"),
                            fg="white", bg="#777", pady=18, cursor="hand2")
        self.big.pack(fill="x", **P)
        self.big.bind("<Button-1>", lambda e: self.on_big())

        tk.Label(self.root, text=f"or press  {self._hk(c['hotkey_record'])}  in any app",
                 fg="#888").pack()
        tk.Label(self.root, text="Microphone level (moves when it hears you):", anchor="w").pack(fill="x", **P)
        self.meter = ttk.Progressbar(self.root, maximum=100); self.meter.pack(fill="x", **P)

        tk.Label(self.root, text="Last text:", anchor="w").pack(fill="x", padx=14)
        self.result = tk.Text(self.root, height=4, wrap="word"); self.result.pack(fill="x", **P)
        ttk.Button(self.root, text="Copy last text", command=self.copy_last).pack(anchor="e", padx=14)

        f = ttk.LabelFrame(self.root, text="Language  (switch: " + self._hk(c["hotkey_language"]) + ")")
        f.pack(fill="x", **P)
        self.lang = tk.StringVar(value=c["language"])
        for text, val in (("বাংলা (Bangla)", "bn"), ("English", "en"), ("Auto (mixed)", "auto")):
            ttk.Radiobutton(f, text=text, value=val, variable=self.lang,
                            command=lambda: self.engine.set_language(self.lang.get())).pack(side="left", padx=8, pady=4)

        f = ttk.LabelFrame(self.root, text="Speech engine"); f.pack(fill="x", **P)
        self.eng_var = tk.StringVar(value=c.get("engine", "local"))
        ttk.Radiobutton(f, text="Cloud - ElevenLabs (much better Bangla; needs internet + API key)",
                        value="cloud", variable=self.eng_var,
                        command=lambda: self.engine.set_engine("cloud")).pack(anchor="w", padx=8, pady=(4, 0))
        ttk.Radiobutton(f, text="Offline - free, private (Bangla accuracy is poor)",
                        value="local", variable=self.eng_var,
                        command=lambda: self.engine.set_engine("local")).pack(anchor="w", padx=8, pady=(0, 4))

        f = ttk.LabelFrame(self.root, text="Offline model size"); f.pack(fill="x", **P)
        inv = {v: k for k, v in QUALITY_LABELS.items()}
        self.q = tk.StringVar(value=inv[c["quality"]])
        cb = ttk.Combobox(f, textvariable=self.q, values=list(QUALITY_LABELS), state="readonly")
        cb.pack(fill="x", padx=8, pady=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.engine.set_quality(QUALITY_LABELS[self.q.get()]))

        if IS_MAC:
            f = ttk.LabelFrame(self.root, text="Mac permissions"); f.pack(fill="x", **P)
            self.perm = tk.Label(f, text="checking…", justify="left"); self.perm.pack(anchor="w", padx=8)
            row = tk.Frame(f); row.pack(pady=4)
            for name, pane in (("Microphone", "Microphone"), ("Accessibility", "Accessibility"),
                               ("Input Monitoring", "ListenEvent")):
                ttk.Button(row, text=name, command=lambda p=pane: subprocess.Popen(
                    ["open", f"x-apple.systempreferences:com.apple.preference.security?Privacy_{p}"])
                           ).pack(side="left", padx=4)
            try:
                from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
                AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
            except Exception:
                pass
            self.check_perms()

        self.set_state("loading", "Starting…")
        self.engine.start()
        self.root.after(100, self.poll)

    @staticmethod
    def _hk(s):
        return s.replace("<", "").replace(">", "").replace("+", " + ").title()

    # ---------- state display
    def set_state(self, name, msg=""):
        self.state = name
        t = {"loading": msg or "Loading…",
             "ready": msg or "READY — click START or press the hotkey",
             "converting": "Converting your voice to text…",
             "error": msg}.get(name, "")
        if name == "recording":
            t = "● RECORDING — speak now"
        self.banner.config(text=t, bg=COL[name])
        if name == "recording":
            self.big.config(text="■  STOP  &  TYPE TEXT", bg="#d62828")
        elif name in ("ready", "error") and self.engine.ready:
            self.big.config(text="●  START RECORDING", bg="#1a8f3c")
        else:
            self.big.config(text="Please wait…", bg="#777")

    def on_big(self):
        if self.state in ("ready", "recording", "error") and self.engine.ready:
            self.engine.toggle()

    def copy_last(self):
        t = self.result.get("1.0", "end").strip()
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)

    def check_perms(self):
        ax, inp = mac_perms()
        self.ax = ax
        s = lambda v: "✔ ON" if v else ("✘ OFF" if v is False else "?")
        self.perm.config(text=f"Accessibility (typing): {s(ax)}\nInput Monitoring (hotkey): {s(inp)}\n"
                              f"Microphone: if the level bar does not move, turn it ON.",
                         fg="#1a8f3c" if (ax and inp) else "#d62828")
        self.root.after(2000, self.check_perms)

    # ---------- focus handling so text goes into the OTHER app
    def prepare_paste(self, evt):
        try:
            if IS_MAC and mac_front_is_us():
                from AppKit import NSApplication
                NSApplication.sharedApplication().hide_(None); self.hidden = True
            elif IS_WIN:
                h, pid = fg_info()
                if pid == os.getpid() and self.target:
                    _u.SetForegroundWindow(self.target)
        except Exception:
            pass
        evt.set()

    def after_paste(self):
        if self.hidden:
            try:
                from AppKit import NSApplication
                NSApplication.sharedApplication().unhideWithoutActivation_(None)
            except Exception:
                pass
            self.hidden = False

    # ---------- main loop
    def poll(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "state":
                    name, msg = val
                    if name == "ready" and not msg and self.note:
                        msg, self.note = self.note, None
                    self.set_state(name, msg)
                elif kind == "lang": self.lang.set(val)
                elif kind == "text":
                    self.result.delete("1.0", "end"); self.result.insert("1.0", val)
                    if IS_MAC and self.ax is False:
                        self.note = "Text copied. Press Cmd+V to paste. (Turn ON Accessibility to auto-type.)"
                elif kind == "prepare_paste": self.prepare_paste(val)
                elif kind == "after_paste": self.after_paste()
                elif kind == "quit": self.quit()
        except queue.Empty:
            pass
        if IS_WIN:
            try:
                h, pid = fg_info()
                if pid != os.getpid():
                    self.target = h
            except Exception:
                pass
        if self.engine.recording:
            secs = int(time.time() - self.engine.rec_t0)
            self.banner.config(text=f"● RECORDING  {secs}s — speak now, then press STOP", bg=COL["recording"])
            self.meter["value"] = min(100, self.engine.level * 1500)
        else:
            self.meter["value"] = 0
        self.root.after(100, self.poll)

    # ---------- settings window
    def open_settings(self):
        w = tk.Toplevel(self.root); w.title("Settings"); w.geometry("440x560")
        c = self.engine.cfg
        tk.Label(w, text="Company words (one per line):").pack(anchor="w", padx=12, pady=(10, 0))
        gl = tk.Text(w, height=6); gl.pack(fill="x", padx=12)
        gl.insert("1.0", "\n".join(c["glossary"]))
        tk.Label(w, text="Auto-corrections (wrong=right, one per line):").pack(anchor="w", padx=12, pady=(10, 0))
        rp = tk.Text(w, height=6); rp.pack(fill="x", padx=12)
        rp.insert("1.0", "\n".join(f"{k}={v}" for k, v in c["replacements"].items()))

        tk.Label(w, text="ElevenLabs API key (for Cloud engine):").pack(anchor="w", padx=12, pady=(10, 0))
        key = tk.Entry(w, show="•"); key.pack(fill="x", padx=12)
        key.insert(0, c.get("elevenlabs_key", ""))
        tk.Label(w, text="Cloud sends your voice recordings to ElevenLabs servers.", fg="#c77d00").pack(anchor="w", padx=12)

        def save():
            nk = key.get().strip()
            c["elevenlabs_key"] = nk
            c["glossary"] = [l.strip() for l in gl.get("1.0", "end").splitlines() if l.strip()]
            rep = {}
            for l in rp.get("1.0", "end").splitlines():
                if "=" in l:
                    k, v = l.split("=", 1)
                    if k.strip():
                        rep[k.strip()] = v.strip()
            c["replacements"] = rep
            save_config(c)
            if nk and c.get("engine") != "cloud":
                self.eng_var.set("cloud"); self.engine.set_engine("cloud")
            elif nk:
                self.engine.reload_model()
            w.destroy()
        ttk.Button(w, text="Save", command=save).pack(pady=12)

    def quit(self):
        try:
            self.engine.hk.stop()
        except Exception:
            pass
        os._exit(0)


if __name__ == "__main__":
    import socket
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 47653))   # only one copy of the app may run
    except OSError:
        sys.exit(0)
    UI().root.mainloop()
