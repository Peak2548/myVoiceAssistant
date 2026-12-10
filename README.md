# 🎙️ AI Voice Assistant

A Windows voice assistant that lives in your system tray. **Hold a hotkey, speak,
release** — it transcribes your voice (cloud Groq or fully local engine), asks
Gemini, and answers out loud in Thai or English. Local speech recognition never
touches your GPU, so your VRAM stays free for gaming.

- 🇹🇭 Thai + 🇬🇧 English only — auto-detected while you talk
- ☁️/🔒 Speech-to-text is your choice: fast cloud (Groq) or 100% offline local CPU
- 🎮 Local mode is CPU-only, low priority — games keep full performance
- ⚡ Push-to-talk: the mic is never recorded unless you hold the hotkey

---

## Quick start (run from source)

1. Install [Python 3.10+](https://www.python.org/downloads/) (tick *"Add to PATH"*).
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Double-click **`VoiceAssistant.pyw`** (no console window) — or run `python gui_app.py`.
4. First launch opens Settings: paste your free **Gemini API key**
   ([aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)),
   pick a Whisper model, and it downloads once (~480 MB for `small`).

After that the app starts minimized to the tray. Settings live in
`%APPDATA%\VoiceAssistant\settings.json`, logs in `%APPDATA%\VoiceAssistant\app.log`.

## Build a standalone .exe (optional)

If you want an app that runs without Python or a terminal:

```bash
pip install pyinstaller
pyinstaller VoiceAssistant.spec --noconfirm
```

Result: **`dist\VoiceAssistant\`** — double-click `VoiceAssistant.exe` inside.
Keep the whole folder together (the exe needs its `_internal` folder).

---

## Using it day-to-day

| Action | How |
|---|---|
| Talk to the assistant | **Hold** `Ctrl+Alt+Space` anywhere → speak → release |
| Interrupt it mid-sentence | Press the hotkey again while it's talking |
| Change the hotkey | Settings (⚙ or tray right-click) → General |
| Quit for good | Tray icon right-click → **✕ Exit** |

Closing the window only *hides* it — the assistant keeps running from the tray.

**Tray icon colors:** 🟢 ready · 🟠 listening/thinking · 🔵 speaking · ⚪ paused · 🔴 problem.

## Settings at a glance

| Tab | What's in it |
|---|---|
| **General** | Push-to-talk hotkey, start with Windows, start minimized, notifications |
| **Microphone** | Device picker, restart mic, live level meter, **noise filter slider** |
| **Voice** | TTS engine, Thai/English voices, speed & volume, test button |
| **AI** | Gemini key, Groq key (cloud STT), speech engine (Auto/Cloud/Local), speech language, model + threads, memory length, persona |
| **Models** | Model manager: see sizes, download/delete models, choose the download folder |
| **Apps** | Your own "open …" shortcuts (apps, files, URLs) — say *"open Discord"* |

---

## Speech recognition — cloud or local

Pick an engine in **Settings → AI**:

| Engine | How it works |
|---|---|
| **Auto** *(default)* | Tries Groq cloud STT first (fast); on any error it transcribes locally instead and pauses cloud for 60 s. Without a Groq key it simply uses local. |
| **Cloud only** | Groq `whisper-large-v3-turbo` — very fast, needs internet + a free [Groq API key](https://console.groq.com). |
| **Local only** | faster-whisper on your CPU — fully offline, no account needed. |

### Local engine details

Whisper runs on your **CPU only** (int8, never the GPU), at *Below normal* process
priority so games are unaffected. The CPU is only busy during a transcription and
the model unloads itself after idle time (default 10 min) to free RAM.

| Model | Download | RAM while loaded | Speed | Accuracy |
|---|---|---|---|---|
| `base` | ~145 MB | ~0.5 GB | fastest | okay for English, weak Thai |
| `small` *(default)* | ~480 MB | ~0.7 GB | fast | good Thai & English |
| `medium` | ~1.5 GB | ~2 GB | slower | very good |
| `large-v3-turbo` | ~1.6 GB | ~2–3 GB | slowest | **best — recommended for Thai** |

Manage everything in **Settings → Models**: view sizes, delete what you don't use,
download new models in the background, or move the download folder to another drive.

> 💡 Thai matters most? Use `large-v3-turbo`. Too slow while gaming? Drop back to
> `small` — English stays good, Thai gets a bit looser.

## Text-to-speech

- **English** speaks with your installed Windows voices instantly (offline).
- **Thai** uses Microsoft's online neural voice (Premwadee/Niwat) — it needs internet
  and the service is occasionally flaky; the app retries automatically.
- ⭐ **Recommended:** install the offline Thai voice **Microsoft Thonburi**
  (Windows Settings → *Time & language* → *Speech* → *Add voices*). The app then
  falls back to it automatically whenever the online voice fails — Thai TTS works
  even offline.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Thai not recognised well | Settings → AI → set *Local model* to `large-v3-turbo`, or force *Speech language* = Thai |
| Transcription feels slow | Use a smaller model, or lower *CPU threads*; close heavy games/apps first |
| No Thai voice output | Check internet (Thai TTS is online); install Thonburi for an offline fallback; retry — the service recovers on its own |
| Mic not picked up | Settings → Microphone → *Restart microphone*; check Windows mic privacy settings |
| Background noise triggers it | Raise the *Noise filter* slider (Settings → Microphone) |
| Model download fails | Check free disk space and internet; retry from Settings → Models |
| Cloud STT slow or failing | Auto mode falls back to local automatically (cloud pauses 60 s after an error); check your Groq key/quota at console.groq.com |

## For developers

```
VoiceAssistant.pyw  gui_app.py   entry point, window, tray, settings dialog
worker.py           pipeline: hotkey → STT → Gemini → TTS
listener.py         push-to-talk mic capture + noise gate
hotkey.py           global hold-to-talk hotkey
stt.py stt_local.py llm.py tts.py tools.py config.py autostart.py
bench_stt.py        STT benchmark: python bench_stt.py [sample.wav]  (no arg = record ~5 s)
main.py             legacy terminal version (python main.py)
```

API keys are stored in plain text in your per-user AppData folder.