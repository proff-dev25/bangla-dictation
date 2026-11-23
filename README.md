# Bangla + English Voice Dictation (offline)

Press a hotkey, speak, press again -> text is typed into the active app (Excel, Word, browser, CRM).
Audio never leaves the computer after the model is downloaded once.

## Hotkeys
| Action | Keys |
|---|---|
| Start / Stop recording | Ctrl+Shift+D |
| Switch language (Bangla -> English -> Auto) | Ctrl+Shift+L |
| Quit | Ctrl+Shift+Q |
(Change them in bangla_dictation.py DEFAULTS or by adding keys to config.json.)

## Windows
1. Install Python 3.11 from python.org (tick "Add Python to PATH").
2. Double-click `setup_windows.bat` (needs internet, one time).
3. Double-click `run_windows.bat`. First run downloads the model (~1.5-3 GB).
4. Click in Excel/Word, press Ctrl+Shift+D, speak, press Ctrl+Shift+D again.
- Target app running "as Administrator"? Run this tool as Administrator too.
- NVIDIA GPU: `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12` for large-v3 speed. No GPU: it uses "medium" on CPU.

## Mac (Apple Silicon)
1. Install Python 3.11+ for Apple Silicon (python.org or `brew install python`).
2. Open Terminal in this folder: `bash setup_mac.sh`
3. Double-click `run_mac.command` (if blocked: right-click -> Open).
4. System Settings -> Privacy & Security: allow Terminal for **Microphone**, **Accessibility**, **Input Monitoring**. Restart the tool.
5. Hotkey uses Control+Shift+D (Control, not Command).

## Improving accuracy (100% is not achievable by any speech system)
- Use a USB/headset mic in a quiet place; speak in short sentences.
- Add company words/names to `glossary` in config.json.
- Add fixes to `replacements`, e.g. {"রিফ্যান্ড": "রিফান্ড"}.
- Use Bangla mode for Bangla and English mode for English. Mixed sentences work best in "auto", but expect some errors.
- Test 20 real call recordings; if WER is too high, switch to a Bangla fine-tuned Whisper model from Hugging Face
  (convert with `ct2-transformers-converter` for Windows, or use an MLX-converted repo for Mac) and set "model"/"mlx_model".
- Keep a quick human review step for important records.

All dictations are logged with time and language in dictation_log.txt (set "log_file": "" to disable).
