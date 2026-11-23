# Bangla Voice

## A. For staff (after IT gives you the installer)
**Windows:** double-click `BanglaVoice-Setup.exe` -> Next -> Install -> Finish.
  (If Windows says "protected your PC": click "More info" -> "Run anyway". One time only.)
**Mac:** open `BanglaVoice-Mac.dmg`, drag Bangla Voice into Applications. First time: right-click the app -> Open -> Open.
  Then click the three buttons in the app (Microphone, Accessibility, Input Monitoring) and allow Bangla Voice in each. Restart the app once.

First launch downloads the speech model once (internet needed, a few minutes). After that it works offline.

**Use:** click where you want text (Excel, Word, browser, CRM). Press Ctrl+Shift+D, speak, press Ctrl+Shift+D again.
Ctrl+Shift+L switches Bangla / English / Auto. Closing the window minimizes it; use Quit to exit.

## B. For whoever builds the installers (one time, ~30 minutes, no coding)
1. Make a free account at github.com and create a new repository (private is fine).
2. Upload everything in this folder (including the hidden `.github` folder) to the repository.
3. Open the repository's **Actions** tab -> "Build installers" -> **Run workflow**.
4. Wait about 15-30 minutes. Open the finished run and download:
   - BanglaVoice-Windows-Installer (contains BanglaVoice-Setup.exe)
   - BanglaVoice-Mac-Installer (contains BanglaVoice-Mac.dmg)
5. Share those two files with the team (shared drive / email).

## Notes
- Installers are not code-signed, hence the one-time security warnings. Removing them needs a paid Windows certificate and an Apple Developer account ($99/year).
- Windows build runs on CPU (no NVIDIA GPU needed). "Balanced" is a good default; "Best" is slow on CPU.
- Mac build is for Apple Silicon (M1/M2/M3/M4) only.
- Settings, glossary and the dictation log are stored per user (Windows: %APPDATA%\BanglaVoice, Mac: ~/Library/Application Support/BanglaVoice).
- Accuracy cannot be 100%. Use a headset mic, add company words in the app, and review important text.
