"""Persistent, runtime-editable configuration.

Settings live in %APPDATA%\\VoiceAssistant\\settings.json and are edited from the GUI.
Upper-case module attributes (GEMINI_API_KEY, TTS_ENGINE, ...) are kept in sync for
the other modules. Keys in a .env file are still used as a fallback.
"""
import json
import os
import sys
from pathlib import Path

# Keep console output crash-free: Windows cp1252 consoles raise UnicodeEncodeError
# on emoji/Thai prints, which would kill worker threads mid-speech.
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent
APP_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "VoiceAssistant"
SETTINGS_FILE = APP_DIR / "settings.json"

DEFAULT_SYSTEM_PROMPT = """You are a helpful voice assistant for a Computer Science student in Thailand who loves Japanese culture, anime, video games (Elden Ring, Dark Souls, Resident Evil), and piano.

Key behaviors:
1. Answer concisely in natural Thai when the user speaks Thai.
2. Answer in English when the user speaks English.
3. For gaming questions, be brief and practical.
4. Use tools only when the user clearly asks for an action (open an app, search, change volume). Otherwise just answer.
5. Your replies are read aloud: use short, conversational plain text. No markdown, no bullet lists, no emojis, no URLs.
6. After using a tool, confirm briefly what you did.
"""

DEFAULTS = {
    # AI
    "gemini_api_key": "",
    "groq_api_key": "",             # cloud STT (Groq); empty = stay local
    "stt_engine": "auto",           # auto | cloud | local — auto: Groq first, local fallback
    "local_stt_model": "small",        # small | medium | large-v3-turbo | base
    "local_stt_threads": 8,            # CPU threads for faster-whisper (1-16)
    "local_stt_unload_minutes": 10,    # free ~2-3 GB RAM after idle; 0 = never unload
    "local_stt_compute_type": "int8",
    "local_stt_models_dir": "",       # empty = %APPDATA%\VoiceAssistant\models
    "stt_language": "",
    "llm_model": "gemini-3.5-flash-lite",
    "system_prompt": "",          # empty = DEFAULT_SYSTEM_PROMPT
    "history_turns": 10,
    # Activation: push-to-talk only — hold the hotkey, speak, release
    "hotkey": "Ctrl+Alt+Space",
    # Microphone
    "input_device": "",           # empty = system default
    "mic_noise_filter": 5,        # 0-10 noise gate strength while recording (0 = off)
    # Voice
    "speak_replies": True,
    "tts_engine": "auto",         # auto | local | edge
    "voice_th": "th-TH-PremwadeeNeural",
    "voice_en": "en-US-AvaMultilingualNeural",
    "tts_rate": 0,                # percent, -50..100
    "tts_volume": 100,            # percent, 0..100
    # System
    "start_minimized": False,
    "autostart": False,
    "notifications": True,
    # Custom apps: [{"name": "obs", "target": "C:\\...\\obs64.exe"}]
    "custom_apps": [],
}

settings = dict(DEFAULTS)

# Fixed constants
SAMPLE_RATE = 16000
CHANNELS = 1
MAX_RECORD_SECONDS = 30.0
MIN_RECORD_SECONDS = 0.4
MIN_SPEECH_MS = 250
SILENCE_RMS = 120
MAX_TOOL_ROUNDS = 3

# Synced from `settings` by _sync()
GEMINI_API_KEY = ""
GROQ_API_KEY = ""
MIC_NOISE_FILTER = DEFAULTS["mic_noise_filter"]
LOCAL_STT_MODEL = DEFAULTS["local_stt_model"]
LOCAL_STT_THREADS = DEFAULTS["local_stt_threads"]
LOCAL_STT_UNLOAD_MINUTES = DEFAULTS["local_stt_unload_minutes"]
LOCAL_STT_COMPUTE_TYPE = DEFAULTS["local_stt_compute_type"]
LOCAL_STT_MODELS_DIR = ""
LLM_MODEL = DEFAULTS["llm_model"]
STT_LANGUAGE = None
STT_ENGINE = "auto"
TTS_ENGINE = "auto"
TTS_RATE = 0
TTS_VOLUME = 100
VOICES = {"th": DEFAULTS["voice_th"], "en": DEFAULTS["voice_en"]}
SYSTEM_PROMPT = DEFAULT_SYSTEM_PROMPT
HISTORY_TURNS = 10


def _load_dotenv() -> None:
    path = BASE_DIR / ".env"
    if not path.exists():
        return
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except OSError:
        pass


def _sync() -> None:
    g, s = globals(), settings
    g["GEMINI_API_KEY"] = s["gemini_api_key"].strip()
    g["GROQ_API_KEY"] = s["groq_api_key"].strip()
    g["STT_ENGINE"] = s["stt_engine"] if s["stt_engine"] in ("cloud", "local") else "auto"
    g["MIC_NOISE_FILTER"] = max(0, min(10, int(s["mic_noise_filter"])))
    g["LOCAL_STT_MODEL"] = s["local_stt_model"].strip() or DEFAULTS["local_stt_model"]
    g["LOCAL_STT_THREADS"] = max(1, min(16, int(s["local_stt_threads"])))
    g["LOCAL_STT_UNLOAD_MINUTES"] = max(0, int(s["local_stt_unload_minutes"]))
    g["LOCAL_STT_COMPUTE_TYPE"] = s["local_stt_compute_type"].strip() or "int8"
    g["LOCAL_STT_MODELS_DIR"] = s["local_stt_models_dir"].strip()
    g["LLM_MODEL"] = s["llm_model"].strip() or DEFAULTS["llm_model"]
    g["STT_LANGUAGE"] = s["stt_language"].strip() or None
    g["TTS_ENGINE"] = s["tts_engine"]
    g["TTS_RATE"] = max(-50, min(100, int(s["tts_rate"])))
    g["TTS_VOLUME"] = max(0, min(100, int(s["tts_volume"])))
    g["VOICES"] = {"th": s["voice_th"], "en": s["voice_en"]}
    g["SYSTEM_PROMPT"] = s["system_prompt"].strip() or DEFAULT_SYSTEM_PROMPT
    g["HISTORY_TURNS"] = max(1, int(s["history_turns"]))


def load() -> None:
    """Load settings from disk (and API keys from .env as a fallback)."""
    _load_dotenv()
    data = {}
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    settings.clear()
    settings.update(DEFAULTS)
    update({k: v for k, v in data.items() if k in DEFAULTS}, save=False)
    for key, env in (("gemini_api_key", "GEMINI_API_KEY"), ("groq_api_key", "GROQ_API_KEY")):
        if not settings[key] and os.getenv(env):
            settings[key] = os.environ[env].strip()
    _sync()


def save_settings() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)


def update(new: dict, save: bool = True) -> None:
    """Apply (and by default persist) new settings, coercing to the default's type."""
    for key, value in new.items():
        if key not in DEFAULTS:
            continue
        default = DEFAULTS[key]
        try:
            if isinstance(default, bool):
                value = bool(value)
            elif isinstance(default, int):
                value = int(value)
            elif isinstance(default, str):
                value = str(value)
            elif isinstance(default, list):
                value = list(value)
        except (TypeError, ValueError):
            continue
        settings[key] = value
    _sync()
    if save:
        try:
            save_settings()
        except OSError as e:
            print(f"⚠️  Could not save settings: {e}")


def validate_config() -> None:
    """Raise if the Gemini API key is missing."""
    if not GEMINI_API_KEY:
        raise ValueError("Missing: Gemini API key. Open Settings → AI to add it.")


load()
