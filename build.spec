# PyInstaller spec - builds BanglaVoice for Windows and macOS
import sys
from PyInstaller.utils.hooks import collect_all

mac = sys.platform == "darwin"
mods = (["mlx", "mlx_whisper", "tiktoken", "scipy", "numba", "llvmlite", "more_itertools"] if mac
        else ["faster_whisper", "ctranslate2", "onnxruntime", "av", "tokenizers"])
if mac:
    mods += ["objc", "AppKit", "Foundation", "Quartz", "ApplicationServices"]
mods += ["requests", "certifi", "urllib3", "idna", "charset_normalizer"]
mods += ["huggingface_hub", "sounddevice", "_sounddevice_data", "pyperclip"]
datas, binaries, hidden = [], [], ["pynput.keyboard._darwin" if mac else "pynput.keyboard._win32",
                                   "pynput.mouse._darwin" if mac else "pynput.mouse._win32"]
if mac:
    hidden += ["tiktoken_ext", "tiktoken_ext.openai_public"]
for m in mods:
    try:
        d, b, h = collect_all(m)
        datas += d; binaries += b; hidden += h
    except Exception as e:
        print("skip", m, e)

a = Analysis(["main.py"], datas=datas, binaries=binaries, hiddenimports=hidden)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BanglaVoice", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="BanglaVoice")
if mac:
    app = BUNDLE(coll, name="BanglaVoice.app", bundle_identifier="com.company.banglavoice",
                 info_plist={"NSMicrophoneUsageDescription": "Bangla Voice needs the microphone to convert speech to text.",
                             "NSHighResolutionCapable": True, "CFBundleDisplayName": "Bangla Voice"})
