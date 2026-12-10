"""Benchmark the local faster-whisper engine (CPU only).

Usage:  python bench_stt.py [sample.wav]     (no file = record ~5 s from the mic)

Prints model load time, transcription time, real-time factor (RTF), detected
language and the transcript. The first run downloads the model (~1.6 GB for
large-v3-turbo); later runs load it from %APPDATA%\\VoiceAssistant\\models.
"""
import sys
import time
from pathlib import Path

# Windows consoles often use a legacy codepage (e.g. cp874 for Thai); force UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import config
from stt_local import decode_wav, ensure_model, transcribe_with_language, unload


def main() -> None:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        wav_bytes = path.read_bytes()
        source = str(path)
    else:
        from stt import record_audio
        print("🎤 Recording ~5 s (press any key to stop early)…")
        wav_bytes = record_audio(max_duration=5.0)
        if not wav_bytes:
            sys.exit("❌ Nothing recorded")
        source = "microphone"

    duration = len(decode_wav(wav_bytes)) / config.SAMPLE_RATE
    unload()  # measure a real (cold, from-cache) load instead of an instant hit

    print(f"\n⏳ Loading model '{config.LOCAL_STT_MODEL}' "
          f"({config.LOCAL_STT_COMPUTE_TYPE}, {config.LOCAL_STT_THREADS} threads)…")
    t0 = time.monotonic()
    ensure_model(on_status=lambda msg: print(f"   {msg}"))
    load_s = time.monotonic() - t0

    t1 = time.monotonic()
    text, lang = transcribe_with_language(wav_bytes)
    took_s = time.monotonic() - t1

    print("\n================ Benchmark ================")
    print(f"Source:       {source}")
    print(f"Audio length: {duration:.2f}s")
    print(f"Model load:   {load_s:.2f}s  (first run includes the ~1.6 GB download)")
    if duration > 0:
        print(f"Transcribe:   {took_s:.2f}s  →  RTF {took_s / duration:.2f} "
              "(lower is faster; <1 means faster than real time)")
    print(f"Language:     {lang or '(none)'}")
    print(f"Text:         {text or '(empty)'}")


if __name__ == "__main__":
    main()