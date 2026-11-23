"""Bangla Voice - desktop window."""
import queue, subprocess, sys, tkinter as tk
from tkinter import ttk, messagebox

from engine import Engine, IS_MAC, app_dir, save_config

QUALITY_LABELS = {"Fast (small PC)": "fast", "Balanced": "balanced", "Best accuracy (slower)": "best"}


class UI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Bangla Voice")
        self.root.geometry("440x600")
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self.root.iconify)  # keep running in background
        self.events = queue.Queue()
        self.engine = Engine(self.events)
        c = self.engine.cfg

        pad = {"padx": 12, "pady": 4}
        self.status = tk.StringVar(value="Starting…")
        tk.Label(self.root, textvariable=self.status, font=("Segoe UI", 12, "bold"),
                 wraplength=410, justify="left", fg="#0a5").pack(fill="x", **pad)
        tk.Label(self.root, text=f"Start / Stop:  {self._hk(c['hotkey_record'])}\n"
                                 f"Switch language:  {self._hk(c['hotkey_language'])}",
                 justify="left").pack(anchor="w", **pad)
        tk.Label(self.root, text="Click where you want the text (Excel, Word, browser…), "
                                 "press Start, speak, press again to stop.",
                 wraplength=410, justify="left", fg="#555").pack(anchor="w", **pad)

        f = ttk.LabelFrame(self.root, text="Language"); f.pack(fill="x", **pad)
        self.lang = tk.StringVar(value=c["language"])
        for text, val in (("বাংলা (Bangla)", "bn"), ("English", "en"), ("Auto (mixed)", "auto")):
            ttk.Radiobutton(f, text=text, value=val, variable=self.lang,
                            command=lambda: self.engine.set_language(self.lang.get())).pack(side="left", padx=8, pady=4)

        f = ttk.LabelFrame(self.root, text="Accuracy / speed"); f.pack(fill="x", **pad)
        inv = {v: k for k, v in QUALITY_LABELS.items()}
        self.q = tk.StringVar(value=inv[c["quality"]])
        cb = ttk.Combobox(f, textvariable=self.q, values=list(QUALITY_LABELS), state="readonly")
        cb.pack(fill="x", padx=8, pady=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.engine.set_quality(QUALITY_LABELS[self.q.get()]))

        f = ttk.LabelFrame(self.root, text="Company words (one per line)"); f.pack(fill="x", **pad)
        self.gl = tk.Text(f, height=4, width=48); self.gl.pack(padx=8, pady=4)
        self.gl.insert("1.0", "\n".join(c["glossary"]))

        f = ttk.LabelFrame(self.root, text="Auto-corrections (wrong=right, one per line)"); f.pack(fill="x", **pad)
        self.rp = tk.Text(f, height=4, width=48); self.rp.pack(padx=8, pady=4)
        self.rp.insert("1.0", "\n".join(f"{k}={v}" for k, v in c["replacements"].items()))
        ttk.Button(self.root, text="Save words & corrections", command=self.save_words).pack(**pad)

        self.last = tk.StringVar(value="")
        tk.Label(self.root, textvariable=self.last, wraplength=410, justify="left", fg="#333").pack(fill="x", **pad)

        if IS_MAC:
            f = ttk.LabelFrame(self.root, text="Mac permissions (allow Bangla Voice in each)"); f.pack(fill="x", **pad)
            for name, pane in (("Microphone", "Microphone"), ("Accessibility", "Accessibility"),
                               ("Input Monitoring", "ListenEvent")):
                ttk.Button(f, text=name, command=lambda p=pane: subprocess.Popen(
                    ["open", f"x-apple.systempreferences:com.apple.preference.security?Privacy_{p}"])
                           ).pack(side="left", padx=6, pady=6)

        ttk.Button(self.root, text="Quit", command=self.quit).pack(pady=6)
        self.engine.start()
        self.root.after(100, self.poll)

    @staticmethod
    def _hk(s):
        return s.replace("<", "").replace(">", "").replace("+", " + ").title()

    def save_words(self):
        cfg = self.engine.cfg
        cfg["glossary"] = [l.strip() for l in self.gl.get("1.0", "end").splitlines() if l.strip()]
        rep = {}
        for l in self.rp.get("1.0", "end").splitlines():
            if "=" in l:
                k, v = l.split("=", 1)
                if k.strip():
                    rep[k.strip()] = v.strip()
        cfg["replacements"] = rep
        save_config(cfg)
        messagebox.showinfo("Bangla Voice", "Saved.")

    def poll(self):
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "status": self.status.set(val)
                elif kind == "error": self.status.set("⚠ " + str(val))
                elif kind == "lang": self.lang.set(val)
                elif kind == "text": self.last.set("Last: " + val)
                elif kind == "quit": self.quit()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def quit(self):
        self.root.destroy(); sys.exit(0)


if __name__ == "__main__":
    UI().root.mainloop()
