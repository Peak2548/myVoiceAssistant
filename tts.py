"""Text-to-Speech: edge-tts (neural voices) + local Windows voices. Interruptible."""
import asyncio
import base64
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import edge_tts

import config

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Fix DNS resolution issue on networks with problematic DNS servers
try:
    import aiohttp

    _orig_init = aiohttp.TCPConnector.__init__
    if not getattr(_orig_init, "_voice_patched", False):
        def _patched_init(self, *args, **kwargs):
            kwargs.setdefault("resolver", aiohttp.ThreadedResolver())
            _orig_init(self, *args, **kwargs)
        _patched_init._voice_patched = True
        aiohttp.TCPConnector.__init__ = _patched_init
except Exception:
    pass

DEFAULT_VOICE = "th-TH-PremwadeeNeural"


# ---------------------------------------------------------------- interruption

class SpeechInterrupted(Exception):
    """Raised internally when stop_speaking() is called."""


_lock = threading.Lock()
_current = None                 # running PowerShell process
_stopped = threading.Event()


def stop_speaking() -> None:
    """Immediately stop any speech in progress."""
    _stopped.set()
    with _lock:
        proc = _current
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


def _run_ps(args, input_text: str = None, timeout: float = 180) -> int:
    """Run a PowerShell process that can be killed by stop_speaking()."""
    global _current
    if _stopped.is_set():
        raise SpeechInterrupted()
    proc = subprocess.Popen(
        args,
        stdin=subprocess.PIPE if input_text is not None else None,
        text=True, encoding="utf-8",
        creationflags=CREATE_NO_WINDOW,
    )
    with _lock:
        _current = proc
    try:
        proc.communicate(input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise
    finally:
        with _lock:
            _current = None
    if _stopped.is_set():
        raise SpeechInterrupted()
    return proc.returncode


# ---------------------------------------------------------------- text helpers

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def clean_for_speech(text: str) -> str:
    """Strip markdown, URLs, code and emojis so TTS doesn't read them out."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"https?://\S+", " ", text)
    text = _EMOJI.sub("", text)
    text = re.sub(r"^\s*[-*•]\s+", "", text, flags=re.M)
    text = re.sub(r"[*_`#>~|]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_language(text: str) -> str:
    """Return 'th' or 'en'."""
    if any("\u0e00" <= ch <= "\u0e7f" for ch in text):
        return "th"
    return "en"


# ---------------------------------------------------------------- edge-tts

async def synthesize_speech(text: str, voice: str, output_file: Path) -> None:
    rate = f"{config.TTS_RATE:+d}%"
    volume = f"{config.TTS_VOLUME - 100:+d}%"
    communicate = edge_tts.Communicate(text, voice, rate=rate, volume=volume)
    await communicate.save(str(output_file))


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def play_audio(file_path: Path) -> None:
    """Play an audio file headlessly using WPF MediaPlayer (no window)."""
    script = f"""
Add-Type -AssemblyName PresentationCore
$player = New-Object System.Windows.Media.MediaPlayer
$player.Open([uri]{_ps_quote(str(file_path))})
$deadline = (Get-Date).AddSeconds(10)
while (-not $player.NaturalDuration.HasTimeSpan) {{
    if ((Get-Date) -gt $deadline) {{ $player.Close(); exit 1 }}
    Start-Sleep -Milliseconds 50
}}
$ms = [int]($player.NaturalDuration.TimeSpan.TotalMilliseconds)
$player.Play()
Start-Sleep -Milliseconds ($ms + 300)
$player.Close()
"""
    rc = _run_ps(["powershell", "-NoProfile", "-NonInteractive", "-Command", script])
    if rc != 0:
        raise RuntimeError(f"audio player exited with code {rc}")


def _speak_edge(text: str, voice: str, retries: int = 5) -> bool:
    """Synthesize with edge-tts and play the result. Retries network/service errors
    (the service intermittently closes connections or rate-limits; Thai has no local
    fallback voice, so persistence matters). Returns False only if all attempts fail."""
    last_err = None
    for attempt in range(retries):
        if _stopped.is_set():
            raise SpeechInterrupted()
        fd, tmp = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        path = Path(tmp)
        try:
            try:
                asyncio.run(synthesize_speech(text, voice, path))
            except Exception as e:  # network / service error -> retry with backoff
                last_err = e
                if attempt < retries - 1:
                    time.sleep(min(0.5 * 2 ** attempt, 4.0))
                continue
            try:
                play_audio(path)
                return True
            except SpeechInterrupted:
                raise
            except Exception as e:
                print(f"❌ Audio playback error: {e}")
                return False
        finally:
            path.unlink(missing_ok=True)
    print(f"❌ edge-tts failed: {last_err}")
    return False


# ---------------------------------------------------------------- local voices

def speak_local(text: str, lang: str = "en") -> bool:
    """Speak with an installed Windows voice for `lang`. False if none is installed."""
    b64 = base64.b64encode(text.encode("utf-8")).decode()
    rate = max(-10, min(10, config.TTS_RATE // 10))
    script = f"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$text = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{b64}'))
$voice = $synth.GetInstalledVoices() | Where-Object {{ $_.Enabled -and $_.VoiceInfo.Culture.Name -like '{lang}-*' }} | Select-Object -First 1
if (-not $voice) {{ exit 2 }}
$synth.SelectVoice($voice.VoiceInfo.Name)
$synth.Rate = {rate}
$synth.Volume = {config.TTS_VOLUME}
$synth.Speak($text)
"""
    try:
        return _run_ps(["powershell", "-NoProfile", "-NonInteractive", "-Command", "-"],
                       input_text=script) == 0
    except SpeechInterrupted:
        raise
    except Exception as e:
        print(f"❌ Local TTS error: {e}")
        return False


# ---------------------------------------------------------------- public API

def _speak(text: str, voice: str = None) -> bool:
    """Route to TTS engines. 'local' prefers the Windows voice; 'auto'/'edge'
    prefer neural edge-tts voices and fall back to the local voice on failure."""
    lang = detect_language(text)
    engine = config.TTS_ENGINE
    if engine == "local":
        return speak_local(text, lang) or _speak_edge(
            text, voice or config.VOICES.get(lang) or DEFAULT_VOICE)
    if _speak_edge(text, voice or config.VOICES.get(lang) or DEFAULT_VOICE):
        return True
    return speak_local(text, lang)


def speak(text: str, voice: str = None) -> bool:
    """Speak text aloud (blocking). Returns False only if every engine failed."""
    text = clean_for_speech(text)
    if not text:
        return False
    _stopped.clear()
    try:
        return _speak(text, voice)
    except SpeechInterrupted:
        return True


def list_thai_voices():
    async def get_voices():
        voices = await edge_tts.list_voices()
        return [v for v in voices if v["Locale"].startswith("th-")]
    return asyncio.run(get_voices())


if __name__ == "__main__":
    speak("สวัสดีครับ ผมคือผู้ช่วยเสียงของคุณ")
