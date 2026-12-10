# AI Voice Assistant (GUI + System Tray)

A Windows voice assistant that lives in the system tray. Hold a hotkey, speak,
release — it transcribes with a local CPU-only speech engine (faster-whisper),
asks Gemini and answers out loud. Speech recognition never touches your GPU or
the internet, so VRAM stays free for gaming.

## Setup

```bash
pip install -r requirements.txt
```

Run it:

- Double-click **`VoiceAssistant.pyw`** (no console window), or `python gui_app.py`
- On first launch a settings window opens — paste your **Gemini** API key
  (https://aistudio.google.com/app/apikey). It is only used for the LLM replies.

Everything is configured from the UI (⚙ button or tray → Settings). Settings are saved in
`%APPDATA%\VoiceAssistant\settings.json`; logs go to `%APPDATA%\VoiceAssistant\app.log`.

## How it works

**Push-to-talk only.** Hold the hotkey (default `Ctrl+Alt+Space`) anywhere in Windows,
speak into the mic, release — the recording is transcribed and sent to Gemini. The mic
is otherwise silent: nothing is recorded or sent until you press the hotkey.
Pressing the hotkey while the assistant is talking interrupts it.

## Tray icon

Colour shows state: 🟢 listening · 🟠 hearing/thinking · 🔵 speaking · ⚪ paused · 🔴 problem.
Click to show/hide the window; right-click for Pause mic, Stop speaking, Settings
and **✕ Exit**. Closing the window only hides it — the assistant keeps running.

## Settings

- **General** – push-to-talk hotkey, start with Windows, start minimized, notifications
- **Microphone** – device picker, restart microphone, live level meter, noise filter slider
- **Voice** – engine, Thai/English voices, speed, volume, test button
- **AI** – Gemini API key, speech language, local model settings, memory length,
  editable persona/instructions
- **Models** – see/delete downloaded Whisper models with their sizes, download new
  ones in the background, and choose which folder models are stored in
- **Apps** – add your own "open <name>" shortcuts (apps, files, URLs)

## Speech recognition (local only)

Speech-to-text runs entirely on your CPU with faster-whisper — no cloud STT,
no API calls, works offline. Only Thai and English are supported; leave *Speech
language* empty to auto-detect between them, or set it to `th` if Thai keeps
getting misheard.

- **CPU only, never the GPU.** Runs int8 with 8 threads by default and drops the
  process to *Below normal* priority so games keep full performance. CPU is only
  busy during a transcription, never in the background.
- **First run downloads the model** (~480 MB for `small`, ~1.6 GB for
  `large-v3-turbo`) into `%APPDATA%\VoiceAssistant\models`. Use the *Download /
  test model* button in Settings → AI to download and smoke-test it without
  leaving the app.
- **RAM:** roughly 0.5 GB (`small`) to ~2–3 GB (`large-v3-turbo`) while loaded;
  after *Unload when idle* minutes of no use (default 10, `Never` = keep loaded)
  the model is released automatically.
- Model choice: `small` (default) loads fast and handles Thai & English well;
  `medium`/`large-v3-turbo` are more accurate but slower and heavier.
- **Model manager** (Settings → Models): lists every downloaded model with its size,
  deletes models you no longer need, downloads new ones in the background, and lets
  you pick a different download folder (e.g. another drive). Changing the folder means
  the selected model is downloaded again there — models already in the old folder stay
  put until you move or delete them.

Benchmark it yourself: `python bench_stt.py sample.wav` (or no argument = record ~5 s from
the mic). Prints model load time, transcription time and real-time factor.

## Microphone handling

If the mic is unplugged, disabled, or Windows switches the device, the app shows a
problem state and keeps retrying every 2 s, rescanning devices, until it's back.
"Restart microphone" in Settings forces a rescan. The **Noise filter** slider
(Settings → Microphone) gates out background noise while you talk — higher
filters more aggressively; `0` turns it off.

## Tips

- Thai not recognised well? Set *Speech language* (Settings → AI) to `th`, or try
  a bigger model (`medium`).
- Keyboard/fan noise getting through? Raise the *Noise filter* slider.
- Volume control: `pip install pycaw` (included in requirements) for exact levels.
- The old terminal version still works: `python main.py`.

## Files

```
VoiceAssistant.pyw  gui_app.py   # entry point, window, tray, settings
worker.py           # pipeline: hotkey → STT → Gemini → TTS
listener.py         # push-to-talk mic capture + noise gate
hotkey.py           # global hold-to-talk hotkey
stt.py stt_local.py llm.py tts.py tools.py config.py autostart.py
bench_stt.py        # local STT benchmark (load time, RTF)
main.py             # legacy terminal version
```

API keys are stored in plain text in settings.json (per-user AppData folder).