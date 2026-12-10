"""Local speech-to-text with faster-whisper (CPU only, int8 — never touches the GPU).

The model is loaded lazily on first use into %APPDATA%\\VoiceAssistant\\models, kept
warm for `local_stt_unload_minutes` after the last transcription and then released to
free ~2-3 GB of RAM. The process priority drops to BELOW_NORMAL on first load so
transcription never competes with games. Only Thai and English are supported: language
detection happens inside the transcription pass and falls back to comparing just the
"th"/"en" probabilities for ambiguous audio.
"""
import io
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Callable, List, Optional, Tuple

import numpy as np

import config

# Set by the worker/GUI: called right before a (slow) model load/download starts.
on_loading: Optional[Callable[[], None]] = None

MODEL_DIR = config.APP_DIR / "models"   # default download location

_lock = threading.RLock()             # guards _model/_timer/_last_used
_transcribe_lock = threading.Lock()  # at most one local transcription at a time
_model = None                        # faster_whisper.WhisperModel
_model_key: Tuple[str, int, str, str] = ("", 0, "", "")
_last_used = 0.0
_timer: Optional[threading.Timer] = None
_priority_lowered = False


# ---------------------------------------------------------------- model lifecycle

def _lower_process_priority() -> None:
    """Drop this process to BELOW_NORMAL priority (Windows) so games keep the CPU."""
    global _priority_lowered
    if _priority_lowered or sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), 0x4000):  # BELOW_NORMAL
            raise ctypes.WinError(ctypes.get_last_error())
    except Exception as e:
        print(f"⚠️  Could not lower process priority: {e}")
    _priority_lowered = True


def models_dir() -> Path:
    """Folder that holds the downloaded model files (configurable in settings)."""
    custom = config.LOCAL_STT_MODELS_DIR.strip()
    return Path(custom) if custom else MODEL_DIR


def installed_models() -> List[Tuple[str, Path, int]]:
    """Scan the models folder; return [(model name, folder path, size in bytes)]."""
    root = models_dir()
    out: List[Tuple[str, Path, int]] = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        if not d.is_dir() or "faster-whisper-" not in d.name:
            continue
        name = d.name.split("faster-whisper-", 1)[1]
        seen, total = set(), 0
        for f in d.rglob("*"):   # dedupe hard links so cache blobs are counted once
            try:
                st = f.stat()
            except OSError:
                continue
            key = (st.st_dev, st.st_ino)
            if f.is_file() and key not in seen:
                seen.add(key)
                total += st.st_size
        out.append((name, d, total))
    return out


def _current_key() -> Tuple[str, int, str, str]:
    return (config.LOCAL_STT_MODEL, config.LOCAL_STT_THREADS,
            config.LOCAL_STT_COMPUTE_TYPE, config.LOCAL_STT_MODELS_DIR.strip())


def is_loaded() -> bool:
    """True while the model sits in memory."""
    with _lock:
        return _model is not None


def unload() -> None:
    """Release the model immediately (frees ~2-3 GB RAM)."""
    global _model, _timer
    with _lock:
        if _timer is not None:
            _timer.cancel()
            _timer = None
        _model = None


def _idle_unload() -> None:
    """Timer callback: release the model unless a transcription is still running."""
    if not _transcribe_lock.locked():
        unload()


def _touch() -> None:
    """Mark the model as used and (re)schedule the idle unload."""
    global _last_used, _timer
    minutes = config.LOCAL_STT_UNLOAD_MINUTES
    with _lock:
        _last_used = time.monotonic()
        if _timer is not None:
            _timer.cancel()
            _timer = None
        if minutes > 0 and _model is not None:
            _timer = threading.Timer(minutes * 60.0, _idle_unload)
            _timer.daemon = True
            _timer.start()


def ensure_model(on_status: Optional[Callable[[str], None]] = None):
    """Return the loaded WhisperModel, downloading/loading it if needed (thread-safe).

    Reloads automatically when the model/threads/compute-type/models-folder settings changed.
    Raises RuntimeError with a user-facing message on failure.
    """
    global _model, _model_key
    key = _current_key()
    with _lock:
        if _model is not None and _model_key == key:
            _touch()
            return _model
        _model = None  # settings changed -> drop the old model before loading the new one
        if on_loading is not None:
            try:
                on_loading()
            except Exception:
                pass
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError(
                "faster-whisper is not installed — run: pip install -r requirements.txt"
            ) from e
        _lower_process_priority()
        mdir = models_dir()
        mdir.mkdir(parents=True, exist_ok=True)
        cached = any(mdir.glob(f"*{key[0]}*"))
        if on_status is not None:
            try:
                on_status("Downloading model (first run can take a while)…" if not cached else "Loading model…")
            except Exception:
                pass
        try:
            model = WhisperModel(
                key[0], device="cpu", compute_type=key[2],
                cpu_threads=key[1], download_root=str(mdir),
            )
        except Exception as e:
            raise RuntimeError(
                f"Could not load local model '{key[0]}': {e}\n"
                "If the download failed, check your internet connection. "
                f"If the cache looks corrupted, delete the folder {mdir} and try again."
            ) from e
        _model = model
        _model_key = key
        _touch()
        return _model


# ---------------------------------------------------------------- audio decoding

def decode_wav(data: bytes) -> np.ndarray:
    """Decode WAV bytes to float32 mono 16 kHz with numpy only (no ffmpeg)."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            channels, width = w.getnchannels(), w.getsampwidth()
            rate, frames = w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except Exception as e:
        raise RuntimeError(f"Could not read WAV audio: {e}") from e
    if not raw or not frames:
        return np.zeros(0, dtype=np.float32)

    formats = {1: ("u1", 128.0), 2: ("i2", 32768.0), 4: ("i4", 2147483648.0)}
    if width not in formats:
        raise RuntimeError(f"Unsupported WAV sample width: {width * 8} bit")
    code, scale = formats[width]
    audio = np.frombuffer(raw, dtype="<" + code).astype(np.float32) / scale

    if channels > 1:  # mix down to mono
        audio = audio[: len(audio) // channels * channels].reshape(-1, channels).mean(axis=1)
    if rate != config.SAMPLE_RATE and len(audio) > 1:  # linear resample (speech only needs 16 kHz)
        t_old = np.arange(len(audio), dtype=np.float32) / rate
        t_new = np.arange(int(len(audio) * config.SAMPLE_RATE / rate), dtype=np.float32) / config.SAMPLE_RATE
        audio = np.interp(t_new, t_old, audio)
    return audio.astype(np.float32)


# ---------------------------------------------------------------- transcription

def _pick_language(model, audio: np.ndarray) -> Optional[str]:
    """Choose 'th' or 'en' by comparing only those two language probabilities."""
    try:
        _, _, all_probs = model.detect_language(audio=audio)
        probs = dict(all_probs)
    except Exception as e:
        print(f"⚠️  Language detection failed ({e}); letting Whisper decide")
        return None
    if not probs:
        return None
    return "th" if probs.get("th", 0.0) >= probs.get("en", 0.0) else "en"


def transcribe_with_language(wav_bytes: bytes, language: Optional[str] = None) -> Tuple[str, str]:
    """Transcribe WAV bytes locally; returns (text, language used). Hallucinations are filtered.

    With no configured language the model detects th/en inside the same pass (a separate
    detect_language() call would cost a full extra encoder forward — ~2x slower).
    """
    from stt import is_hallucination  # local import avoids a circular dependency

    audio = decode_wav(wav_bytes)
    params = dict(beam_size=1, temperature=0.0, condition_on_previous_text=False,
                  vad_filter=True, without_timestamps=True)
    with _transcribe_lock:  # never run two local transcriptions at once
        model = ensure_model()
        lang = (language or config.STT_LANGUAGE or "").strip() or None
        if lang:
            segments, info = model.transcribe(audio, language=lang, **params)
            used = lang
        else:
            segments, info = model.transcribe(audio, language=None, **params)
            used = (getattr(info, "language", "") or "").strip()
            if used not in ("th", "en"):  # ambiguous audio -> restrict to th/en and retry
                alt = _pick_language(model, audio) or "en"
                segments, info = model.transcribe(audio, language=alt, **params)
                used = alt
        text = " ".join(seg.text for seg in segments).strip()
        _touch()  # idle timer counts from the end of this transcription
    if is_hallucination(text):
        text = ""
    return text, used


def transcribe_audio(wav_bytes: bytes, language: Optional[str] = None) -> str:
    """Transcribe WAV bytes with the local faster-whisper model."""
    return transcribe_with_language(wav_bytes, language)[0]