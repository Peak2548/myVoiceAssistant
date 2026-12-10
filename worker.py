"""Background pipeline: mic -> speech-to-text -> LLM -> speech.

Push-to-talk only: hold the hotkey to record, release to send. Everything here
runs off the GUI thread; the GUI listens to Qt signals.
"""
import queue
import threading
import time

from PySide6.QtCore import QObject, Signal

import config
import tts
from hotkey import HotkeyManager
from listener import MicListener
from llm import VoiceAssistantLLM
import stt
import stt_local
from stt import transcribe_audio


class AssistantWorker(QObject):
    state_changed = Signal(str, str)   # state, detail
    level = Signal(float)              # 0..1 mic level
    message = Signal(str, str)         # role (user/assistant/tool/error/system), text
    mic_info = Signal(str)             # microphone name / problem

    def __init__(self):
        super().__init__()
        self.llm = VoiceAssistantLLM()
        self.llm.on_tool = lambda n, a, r: self.message.emit("tool", f"{n}: {r}")
        stt_local.on_loading = lambda: self._set_state("thinking", "Loading local model…")
        stt.on_info = lambda msg: self.message.emit("system", msg)
        self.listener = MicListener(self._on_utterance, self.level.emit, self._on_event)
        self.hotkey = HotkeyManager(self._hotkey_down, self._hotkey_up)
        self._q: "queue.Queue" = queue.Queue()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="Pipeline")
        self._mic_error = False
        self.paused = False
        self.state = "listening"

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self.apply_settings()
        self.listener.start()
        self._thread.start()
        self._idle()   # respects a mic error that may already have been reported

    def shutdown(self) -> None:
        tts.stop_speaking()
        self.hotkey.stop()
        self.listener.stop()
        self._q.put(None)

    def apply_settings(self) -> None:
        """Call after settings changed."""
        err = self.hotkey.configure(config.settings["hotkey"])
        if err:
            self.message.emit("error", err)
        self.listener.reload()
        self._idle()

    # ------------------------------------------------------------ public controls
    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.listener.paused = paused
        if paused:
            tts.stop_speaking()
        self._idle()

    def stop_speaking(self) -> None:
        tts.stop_speaking()

    def submit_text(self, text: str) -> None:
        text = text.strip()
        if text:
            self._q.put(("text", text))

    def clear_history(self) -> None:
        self.llm.reset_conversation()

    def restart_mic(self) -> None:
        self.listener.reload()

    def hint(self) -> str:
        """Short, live hint shown under the status."""
        if self.paused:
            return "Microphone is paused"
        return f"Hold {config.settings['hotkey']} to talk"

    # ------------------------------------------------------------ state
    def _set_state(self, state: str, detail: str = "") -> None:
        self.state = state
        self.state_changed.emit(state, detail)

    def _idle(self) -> None:
        if self.paused:
            self._set_state("paused")
        elif self._mic_error:
            self._set_state("error", "Microphone problem")
        else:
            self._set_state("listening")

    # ------------------------------------------------------------ mic events
    def _on_event(self, kind: str, detail: str) -> None:
        if kind == "device":
            self._mic_error = False
            self.mic_info.emit(detail)
            if self.state == "error":
                self._idle()
        elif kind == "error":
            self._mic_error = True
            self.mic_info.emit(f"⚠ {detail}")
            self._set_state("error", detail)
        elif kind == "speech_end":
            if self.state == "hearing":
                self._idle()
        elif kind == "info":
            self.message.emit("system", detail)

    def _on_utterance(self, wav: bytes) -> None:
        self._q.put(("wav", wav))

    def _hotkey_down(self) -> None:
        if self.paused:
            return
        tts.stop_speaking()
        if self.listener.begin_manual():
            self._set_state("hearing", "Hold to talk…")

    def _hotkey_up(self) -> None:
        self.listener.end_manual()

    # ------------------------------------------------------------ pipeline
    def _loop(self) -> None:
        while True:
            item = self._q.get()
            if item is None:
                return
            try:
                self._handle(*item)
            except Exception as e:
                self.message.emit("error", str(e))
            finally:
                self._idle()

    def _handle(self, kind: str, payload) -> None:
        if kind == "wav":
            self._set_state("thinking", "Transcribing…")
            text = transcribe_audio(payload)
        else:
            text = payload
        if not text:
            return

        self.message.emit("user", text)
        self._set_state("thinking", "Thinking…")
        reply = self.llm.chat(text)
        self.message.emit("assistant", reply)
        if config.settings["speak_replies"]:
            self._say(reply)

    def _say(self, text: str) -> None:
        self._set_state("speaking")
        try:
            if not tts.speak(text):
                self.message.emit("error", "Could not play speech (check Voice settings)")
        finally:
            time.sleep(0.35)   # let the room echo die down before listening again