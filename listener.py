"""Push-to-talk microphone listener.

Runs in its own thread, survives unplugged/replugged devices, and hands finished
utterances (WAV bytes) to a callback when the recording is stopped.
"""
import io
import queue
import threading
import time
import wave
from typing import Callable, List

import numpy as np
import sounddevice as sd

import config

BLOCK_MS = 20


def list_input_devices() -> List[str]:
    names: List[str] = []
    try:
        for d in sd.query_devices():
            if d["max_input_channels"] > 0 and d["name"] not in names:
                names.append(d["name"])
    except Exception:
        pass
    return names


def _to_wav(blocks) -> bytes:
    audio = np.concatenate(blocks)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(config.SAMPLE_RATE)
        w.writeframes(audio.astype(np.int16).tobytes())
    return buf.getvalue()


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float32) ** 2)))


class MicListener(threading.Thread):
    """Callbacks (called from the listener thread):
        on_utterance(wav_bytes)
        on_level(level 0..1)
        on_event(kind, detail)  kinds: device, error, speech_end, info
    """

    def __init__(self, on_utterance: Callable, on_level: Callable, on_event: Callable):
        super().__init__(daemon=True, name="MicListener")
        self.on_utterance, self.on_level, self.on_event = on_utterance, on_level, on_event
        self.paused = False
        self._quit = threading.Event()
        self._reload = threading.Event()
        self._lock = threading.Lock()
        self._manual = False
        self._manual_blocks: list = []
        self._opened_before = False
        self._last_error = None
        self._n = 0
        self._floor = 0.0   # adaptive noise floor for the mic noise gate

    # ------------------------------------------------------------ control
    def stop(self) -> None:
        self._quit.set()

    def reload(self) -> None:
        """Re-open the microphone (new device / settings)."""
        self._reload.set()

    def begin_manual(self) -> bool:
        if self.paused:
            return False
        with self._lock:
            self._manual = True
            self._manual_blocks = []
            self._floor = 0.0   # re-learn the noise floor for each utterance
        return True

    def end_manual(self) -> None:
        with self._lock:
            if not self._manual:
                return
            self._manual = False
            blocks, self._manual_blocks = self._manual_blocks, []
        self.on_event("speech_end", "")
        if not blocks:
            return
        audio = np.concatenate(blocks)
        if len(audio) < config.MIN_RECORD_SECONDS * config.SAMPLE_RATE:
            return
        if _rms(audio) < config.SILENCE_RMS:
            self.on_event("info", "Only silence was recorded")
            return
        self.on_utterance(_to_wav(blocks))

    # ------------------------------------------------------------ internals
    @staticmethod
    def _resolve_device():
        name = config.settings.get("input_device", "")
        if not name:
            return None
        try:
            for i, d in enumerate(sd.query_devices()):
                if d["max_input_channels"] > 0 and d["name"] == name:
                    return i
        except Exception:
            pass
        return None  # saved device not present -> fall back to system default

    @staticmethod
    def _refresh_portaudio() -> None:
        """Re-scan devices so hot-plugged / changed default mics are noticed."""
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass

    def run(self) -> None:
        while not self._quit.is_set():
            self._reload.clear()
            try:
                if self._opened_before:
                    self._refresh_portaudio()
                self._listen_once()
                self._last_error = None
            except Exception as e:
                msg = str(e) or e.__class__.__name__
                if msg != self._last_error:
                    self._last_error = msg
                    self.on_event("error", msg)
                self._quit.wait(2.0)   # retry until the mic comes back
            self._opened_before = True

    def _listen_once(self) -> None:
        sr = config.SAMPLE_RATE
        q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=300)

        def callback(indata, frames, time_info, status):
            try:
                q.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass

        device = self._resolve_device()
        with sd.InputStream(samplerate=sr, channels=1, dtype="int16",
                            blocksize=int(sr * BLOCK_MS / 1000),
                            device=device, callback=callback):
            try:
                idx = device if device is not None else sd.default.device[0]
                name = sd.query_devices(idx)["name"]
            except Exception:
                name = "default microphone"
            self.on_event("device", name)

            last_data = time.monotonic()
            while not self._quit.is_set() and not self._reload.is_set():
                try:
                    block = q.get(timeout=0.5)
                except queue.Empty:
                    if time.monotonic() - last_data > 3.0:
                        raise RuntimeError("No audio from the microphone (unplugged?)")
                    continue
                last_data = time.monotonic()
                self._process(block)

    def _gate(self, x: np.ndarray, rms: float) -> np.ndarray:
        """Zero blocks below an adaptive noise threshold (mic_noise_filter 1-10)."""
        level = config.MIC_NOISE_FILTER
        if level <= 0:
            return x
        threshold = max(config.SILENCE_RMS * 2.0, self._floor * (1.0 + level))
        if rms >= threshold:
            return x
        if self._floor == 0.0 or rms < self._floor:
            self._floor = rms   # track the quietest block as the noise floor
        return np.zeros_like(x)

    def _process(self, x: np.ndarray) -> None:
        rms = _rms(x)
        self._n += 1
        if self._n % 2 == 0:
            self.on_level(min(1.0, (rms / 3000.0) ** 0.5))

        if self.paused:
            return
        with self._lock:
            if not self._manual:
                return
            x = self._gate(x, rms)
            # cap the recording length so a stuck hotkey cannot grow forever
            if len(self._manual_blocks) * BLOCK_MS / 1000.0 < config.MAX_RECORD_SECONDS:
                self._manual_blocks.append(x)