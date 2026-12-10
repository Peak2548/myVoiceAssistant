"""Speech-to-Text entry point with engine dispatch (cloud Groq / local faster-whisper).

`transcribe_audio()` keeps its signature and routes by config.STT_ENGINE:
  cloud = Groq API only · local = faster-whisper on CPU only ·
  auto  = Groq first, falling back to local on any failure with a 60 s circuit
          breaker (and straight to local when no Groq key is configured).
The hallucination filter lives here because both engines share it.
"""
import io
import re
import time
import wave
from typing import Optional

import numpy as np
import sounddevice as sd

import config
import stt_local

try:
    import msvcrt  # Windows only: lets us detect a key press without blocking
except ImportError:
    msvcrt = None

# Whisper tends to invent these phrases on near-silent audio
_HALLUCINATIONS = {
    "thank you for watching",
    "thanks for watching",
    "subtitles by the amaraorg community",
    "ขอบคุณที่รับชม",
    "ขอบคุณที่ติดตามรับชม",
    "ขอบคุณที่ติดตามชม",
}


def _drain_keys() -> None:
    if msvcrt:
        while msvcrt.kbhit():
            msvcrt.getwch()


def record_audio(max_duration: float = None, sample_rate: int = None) -> Optional[bytes]:
    """Record from the microphone until a key is pressed (or max_duration).

    Returns WAV bytes, or None if nothing audible was recorded.
    """
    max_duration = max_duration or config.MAX_RECORD_SECONDS
    sample_rate = sample_rate or config.SAMPLE_RATE

    if msvcrt:
        print(f"🎤 Recording... press any key to stop (max {max_duration:.0f}s)")
    else:
        max_duration = min(max_duration, 5.0)
        print(f"🎤 Recording for {max_duration:.0f} seconds...")

    chunks = []

    def callback(indata, frames, time_info, status):
        chunks.append(indata.copy())

    _drain_keys()
    try:
        with sd.InputStream(
            samplerate=sample_rate,
            channels=config.CHANNELS,
            dtype="int16",
            callback=callback,
        ):
            start = time.monotonic()
            while time.monotonic() - start < max_duration:
                if msvcrt and msvcrt.kbhit():
                    break
                time.sleep(0.05)
    except Exception as e:
        raise RuntimeError(f"Microphone error: {e}") from e
    finally:
        _drain_keys()

    print("✅ Recording complete")

    if not chunks:
        return None
    audio = np.concatenate(chunks, axis=0)

    if len(audio) < config.MIN_RECORD_SECONDS * sample_rate:
        print("⚠️  Recording too short")
        return None

    rms = float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)))
    if rms < config.SILENCE_RMS:
        print("⚠️  Only silence detected (check your microphone)")
        return None

    wav_buffer = io.BytesIO()
    with wave.open(wav_buffer, "wb") as wav_file:
        wav_file.setnchannels(config.CHANNELS)
        wav_file.setsampwidth(2)  # int16
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio.tobytes())
    return wav_buffer.getvalue()


def is_hallucination(text: str) -> bool:
    """True for phrases Whisper invents on near-silent audio."""
    normalized = re.sub(r"[^\w\s]", "", text.lower()).strip()
    return normalized in _HALLUCINATIONS


# ---------------------------------------------------------------- cloud engine

_CLOUD_MODEL = "whisper-large-v3-turbo"
_cloud_client = None
_cloud_client_key = ""
_cloud_blocked_until = 0.0        # circuit breaker: skip Groq until this time
_breaker_announced = False

on_info = None                   # optional callable(str) for UI info messages (set by worker)


def _info(msg: str) -> None:
    """Forward an info message to the UI, if a hook is installed."""
    if on_info:
        try:
            on_info(msg)
        except Exception:
            pass


def _get_cloud_client():
    """Lazily create (and cache per key) the Groq client; fail fast if SDK missing."""
    global _cloud_client, _cloud_client_key
    try:
        from groq import Groq
    except ImportError as e:
        raise RuntimeError("Cloud STT needs the 'groq' package: pip install groq") from e
    if _cloud_client is None or _cloud_client_key != config.GROQ_API_KEY:
        _cloud_client = Groq(api_key=config.GROQ_API_KEY, timeout=20.0, max_retries=1)
        _cloud_client_key = config.GROQ_API_KEY
    return _cloud_client


def _transcribe_cloud(audio_bytes: bytes, language: str = None) -> str:
    """Transcribe via the Groq cloud API. Raises on any failure."""
    if not config.GROQ_API_KEY:
        raise RuntimeError("No Groq API key set (Settings → AI)")
    kwargs = {"temperature": 0.0, "response_format": "json"}
    if language:
        kwargs["language"] = language
    result = _get_cloud_client().audio.transcriptions.create(
        file=("audio.wav", audio_bytes, "audio/wav"), model=_CLOUD_MODEL, **kwargs)
    return (result.text or "").strip()


def _cloud_allowed() -> bool:
    """True if the circuit breaker currently permits a Groq attempt."""
    global _breaker_announced
    if time.monotonic() < _cloud_blocked_until:
        if not _breaker_announced:
            _info("Cloud speech recognition paused after an error — using local")
            _breaker_announced = True
        return False
    _breaker_announced = False
    return True


def _trip_breaker(err: Exception) -> None:
    """Pause cloud STT for 60 s and tell the UI why."""
    global _cloud_blocked_until
    _cloud_blocked_until = time.monotonic() + 60.0
    _info(f"Cloud speech recognition failed ({err}) — using local for 60 s")


def transcribe_audio(audio_bytes: bytes, language: str = None) -> str:
    """Transcribe WAV bytes with the configured engine (auto/cloud/local)."""
    engine = config.STT_ENGINE
    if engine == "cloud":
        text = _transcribe_cloud(audio_bytes, language)
    elif engine == "local" or not config.GROQ_API_KEY or not _cloud_allowed():
        # local mode, no key configured, or breaker open -> faster-whisper on CPU
        text = stt_local.transcribe_audio(audio_bytes, language)
    else:
        try:
            text = _transcribe_cloud(audio_bytes, language)
        except Exception as e:
            _trip_breaker(e)
            text = stt_local.transcribe_audio(audio_bytes, language)
    return "" if is_hallucination(text) else text


def listen_and_transcribe(max_duration: float = None, language: str = None) -> str:
    """Record audio and transcribe it in one step. Returns '' if nothing heard."""
    audio_bytes = record_audio(max_duration=max_duration)
    if audio_bytes is None:
        return ""
    return transcribe_audio(audio_bytes, language=language)