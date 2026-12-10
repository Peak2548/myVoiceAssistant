"""Speech-to-Text entry point: local faster-whisper on CPU (offline, no API).

`transcribe_audio()` keeps the historical signature and delegates to stt_local.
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


def transcribe_audio(audio_bytes: bytes, language: str = None) -> str:
    """Transcribe WAV bytes with the local faster-whisper model (CPU only)."""
    return stt_local.transcribe_audio(audio_bytes, language)


def listen_and_transcribe(max_duration: float = None, language: str = None) -> str:
    """Record audio and transcribe it in one step. Returns '' if nothing heard."""
    audio_bytes = record_audio(max_duration=max_duration)
    if audio_bytes is None:
        return ""
    return transcribe_audio(audio_bytes, language=language)