"""Voice Assistant GUI: main window, system tray and settings dialog."""
import html
import shutil
import sys
import threading
import time

from PySide6.QtCore import QDir, QLockFile, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QIcon, QKeySequence, QLinearGradient,
                           QPainter, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel,
                               QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton,
                               QSlider, QSpinBox, QSystemTrayIcon, QTableWidget,
                               QTableWidgetItem, QTabWidget, QTextBrowser,
                               QVBoxLayout, QWidget)

import autostart
import config
import stt_local
import tts
from listener import list_input_devices

APP_NAME = "Voice Assistant"

STATE_COLORS = {
    "listening": "#22c55e", "hearing": "#f59e0b", "thinking": "#f59e0b",
    "speaking": "#3b82f6", "paused": "#6b7280", "error": "#ef4444",
}
STATE_TITLES = {
    "listening": "Listening", "hearing": "Hearing you…", "thinking": "Thinking…",
    "speaking": "Speaking", "paused": "Mic paused", "error": "Problem",
}
STYLE = """
* { font-family: 'Segoe UI', 'Leelawadee UI', sans-serif; font-size: 10pt; }
QWidget { background: #12141a; color: #e5e7eb; }
QLabel { background: transparent; }
QTextBrowser { background: #0d0f14; border: 1px solid #262b38; border-radius: 12px; padding: 8px; }

/* inputs */
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QKeySequenceEdit, QTableWidget {
    background: #1a1e29; border: 1px solid #2d3444; border-radius: 8px; padding: 6px;
    selection-background-color: #4f46e5; selection-color: white; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid #6366f1; }
QComboBox QAbstractItemView { background: #1a1e29; border: 1px solid #2d3444;
    selection-background-color: #4f46e5; selection-color: white; outline: none; }

/* buttons */
QPushButton { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #272d3b, stop:1 #202634);
    border: 1px solid #333a4c; border-radius: 8px; padding: 7px 14px; color: #e5e7eb; }
QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #303748, stop:1 #262d3e);
    border-color: #4b5570; }
QPushButton:pressed { background: #1a1f2c; }
QPushButton:disabled { color: #5b6270; border-color: #2a2f3c; }
QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4f46e5, stop:1 #9333ea);
    border: none; color: white; font-weight: 600; }
QPushButton#primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366f1, stop:1 #a855f7); }
QPushButton#primary:pressed { background: #4338ca; }

/* tabs */
QTabWidget::pane { border: 1px solid #262b38; border-radius: 10px; top: -1px; background: #151823; }
QTabBar::tab { background: transparent; padding: 9px 16px; color: #8b93a7; border: none; font-weight: 600; }
QTabBar::tab:hover { color: #c7cddc; }
QTabBar::tab:selected { color: white; border-bottom: 3px solid #6366f1; }

/* progress + slider */
QProgressBar { background: #1a1e29; border: none; border-radius: 4px; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #22c55e, stop:1 #06b6d4);
    border-radius: 4px; }
QSlider::groove:horizontal { background: #1a1e29; height: 5px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #4f46e5, stop:1 #a855f7); border-radius: 2px; }
QSlider::handle:horizontal { background: white; border: 3px solid #6366f1; width: 12px;
    margin: -6px 0; border-radius: 9px; }

/* table */
QTableWidget { gridline-color: #232838; alternate-background-color: #171b26; }
QTableWidget::item:selected { background: #4f46e5; color: white; border-radius: 4px; }
QHeaderView::section { background: #171b26; border: none; padding: 6px; color: #8b93a7; font-weight: 600; }

/* menus + tooltips */
QMenu { background: #1a1e29; border: 1px solid #2d3444; padding: 5px; border-radius: 8px; }
QMenu::item { padding: 7px 22px; border-radius: 6px; }
QMenu::item:selected { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 #4f46e5, stop:1 #7c3aed); color: white; }
QMenu::item:disabled { color: #5b6270; }
QToolTip { background: #1a1e29; color: #e5e7eb; border: 1px solid #4f46e5;
    padding: 4px; border-radius: 6px; }

/* scrollbars */
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: #333a4c; border-radius: 4px; min-height: 24px; }
QScrollBar::handle:vertical:hover { background: #6366f1; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px; }
QScrollBar::handle:horizontal { background: #333a4c; border-radius: 4px; min-width: 24px; }
QScrollBar::handle:horizontal:hover { background: #6366f1; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
"""

_icon_cache = {}


def make_icon(color: str) -> QIcon:
    """App icon: rounded-square badge in the given state color with a mic glyph."""
    if color in _icon_cache:
        return _icon_cache[color]
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    base = QColor(color)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, base.lighter(125))
    grad.setColorAt(1.0, base.darker(170))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(3, 3, 58, 58, 14, 14)
    sheen = QLinearGradient(0, 3, 0, 32)
    sheen.setColorAt(0.0, QColor(255, 255, 255, 60))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.setBrush(sheen)
    p.drawRoundedRect(3, 3, 58, 29, 14, 14)
    # mic glyph
    p.setBrush(QColor("white"))
    p.drawRoundedRect(26, 14, 12, 24, 6, 6)
    pen = QPen(QColor("white"), 3.5)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawArc(19, 21, 26, 24, 180 * 16, 180 * 16)
    p.drawLine(32, 45, 32, 51)
    p.drawLine(26, 51, 38, 51)
    p.end()
    icon = QIcon(pm)
    _icon_cache[color] = icon
    return icon


def exit_icon() -> QIcon:
    """Small red ✕ glyph used by the tray Exit action."""
    pm = QPixmap(16, 16); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor("#f87171")); pen.setWidth(2.5); pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(4, 4, 12, 12); p.drawLine(12, 4, 4, 12)
    p.end()
    return QIcon(pm)


# ====================================================================== chat

def bubble(role: str, text: str) -> str:
    t = html.escape(text).replace("\n", "<br>")
    if role == "user":
        return ('<table width="100%" cellspacing="0" cellpadding="3"><tr><td width="18%"></td>'
                '<td align="right"><table cellpadding="9" cellspacing="0"><tr>'
                f'<td bgcolor="#4f46e5"><font color="#ffffff">{t}</font></td></tr></table></td></tr></table>')
    if role == "assistant":
        return ('<table width="100%" cellspacing="0" cellpadding="3"><tr>'
                '<td align="left"><table cellpadding="9" cellspacing="0"><tr>'
                f'<td bgcolor="#212739">{t}</td></tr></table></td><td width="18%"></td></tr></table>')
    if role == "tool":
        return f'<p align="center"><font color="#38bdf8" size="2">{t}</font></p>'
    if role == "error":
        return f'<p align="center"><font color="#f87171" size="2">Error: {t}</font></p>'
    return f'<p align="center"><font color="#9ca3af" size="2"><i>{t}</i></font></p>'


# ====================================================================== main window

class MainWindow(QMainWindow):
    def __init__(self, worker, open_settings):
        super().__init__()
        self.worker = worker
        self.open_settings = open_settings
        self.really_quit = False
        self.state = "listening"
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon(STATE_COLORS["listening"]))
        self.resize(460, 660)
        self.setMinimumSize(380, 480)

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(8)

        # header
        head = QHBoxLayout()
        self.dot = QLabel("●")
        self.title = QLabel("Starting…")
        self.title.setStyleSheet("font-size: 15pt; font-weight: 600;")
        head.addWidget(self.dot)
        head.addWidget(self.title)
        head.addStretch(1)
        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setToolTip("Turn the microphone off/on")
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setToolTip("Stop speaking")
        self.stop_btn.clicked.connect(worker.stop_speaking)
        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setToolTip("Settings")
        self.settings_btn.clicked.connect(lambda: open_settings())
        for b in (self.pause_btn, self.stop_btn, self.settings_btn):
            head.addWidget(b)
        root.addLayout(head)

        hint_row = QHBoxLayout()
        self.hint = QLabel("")
        self.hint.setStyleSheet("color: #9ca3af;")
        hint_row.addWidget(self.hint, 1)
        self.engine_swap = NoWheelComboBox()
        self.engine_swap.addItem("STT: Auto", "auto")
        self.engine_swap.addItem("STT: Cloud", "cloud")
        self.engine_swap.addItem("STT: Local", "local")
        self.engine_swap.setCurrentIndex(max(0, self.engine_swap.findData(config.settings.get("stt_engine", "auto"))))
        self.engine_swap.setToolTip("Quick speech-recognition switch.\n"
                                    "Auto: cloud first, local fallback.\nCloud needs a Groq key (Settings → AI).")
        self.engine_swap.currentIndexChanged.connect(self._swap_stt_engine)
        hint_row.addWidget(self.engine_swap)
        root.addLayout(hint_row)

        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(6)
        root.addWidget(self.meter)

        self.chat = QTextBrowser()
        self.chat.setOpenExternalLinks(False)
        root.addWidget(self.chat, 1)

        # input row
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Type a message…  (or just speak)")
        self.input.returnPressed.connect(self.send_text)
        send = QPushButton("Send")
        send.setObjectName("primary")
        send.clicked.connect(self.send_text)
        row.addWidget(self.input, 1)
        row.addWidget(send)
        root.addLayout(row)

        # footer
        foot2 = QHBoxLayout()
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear_chat)
        self.mic_label = QLabel("")
        self.mic_label.setStyleSheet("color: #6b7280; font-size: 9pt;")
        foot2.addWidget(clear)
        foot2.addStretch(1)
        foot2.addWidget(self.mic_label)
        root.addLayout(foot2)

        worker.state_changed.connect(self.on_state)
        worker.level.connect(lambda v: self.meter.setValue(int(v * 100)))
        worker.message.connect(self.add_message)
        worker.mic_info.connect(self.mic_label.setText)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_hint)
        self.timer.start(500)
        self.on_state("listening", "")

    # ------------------------------------------------------------ slots
    def on_state(self, state: str, detail: str) -> None:
        self.state = state
        color = STATE_COLORS.get(state, "#6b7280")
        self.dot.setStyleSheet(f"color: {color}; font-size: 16pt;")
        self.title.setText(detail if state == "thinking" and detail else STATE_TITLES.get(state, state))
        self.title.setStyleSheet(f"font-size: 15pt; font-weight: 600; color: {color};")
        self.meter.setStyleSheet(f"QProgressBar::chunk {{ background: {color}; border-radius: 3px; }}")
        self.pause_btn.setText("Resume" if state == "paused" else "Pause")
        self.setWindowIcon(make_icon(color))
        self.refresh_hint()

    def refresh_hint(self) -> None:
        self.hint.setText(self.worker.hint())
        # keep the quick-swap combo in sync if settings changed elsewhere
        idx = self.engine_swap.findData(config.settings.get("stt_engine", "auto"))
        if idx >= 0 and idx != self.engine_swap.currentIndex():
            self.engine_swap.blockSignals(True)
            self.engine_swap.setCurrentIndex(idx)
            self.engine_swap.blockSignals(False)

    def _swap_stt_engine(self, index: int) -> None:
        """Quick-switch the speech-recognition engine from the main window."""
        engine = self.engine_swap.itemData(index) or "auto"
        if config.settings.get("stt_engine") == engine:
            return
        config.update({"stt_engine": engine})
        self.add_message("system", f"Speech recognition: {self.engine_swap.itemText(index)}")

    def add_message(self, role: str, text: str) -> None:
        self.chat.append(bubble(role, text))
        bar = self.chat.verticalScrollBar()
        bar.setValue(bar.maximum())

    def send_text(self) -> None:
        text = self.input.text().strip()
        if text:
            self.input.clear()
            self.worker.submit_text(text)

    def toggle_pause(self) -> None:
        self.worker.set_paused(not self.worker.paused)

    def clear_chat(self) -> None:
        self.chat.clear()
        self.worker.clear_history()

    def closeEvent(self, event):
        if self.really_quit:
            event.accept()
            return
        event.ignore()
        self.hide()
        if getattr(self, "_tray_hint_shown", False) is False and config.settings["notifications"]:
            self._tray_hint_shown = True
            tray = getattr(self, "tray", None)
            if tray:
                tray.showMessage(APP_NAME, "Still listening in the system tray. Right-click the icon for options.",
                                 QSystemTrayIcon.Information, 4000)


# ====================================================================== settings

class NoWheelSpinBox(QSpinBox):
    """Spin box that ignores mouse-wheel scrolling so values never change by accident."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class NoWheelComboBox(QComboBox):
    """Combo box that ignores mouse-wheel scrolling so the selection never changes by accident."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class NoWheelSlider(QSlider):
    """Slider that ignores mouse-wheel scrolling (same reason as NoWheelSpinBox)."""

    def wheelEvent(self, event) -> None:
        event.ignore()


class SettingsDialog(QDialog):
    model_status = Signal(str)   # status text from the background model-test thread

    def __init__(self, worker, parent=None, start_tab: int = 0):
        super().__init__(parent)
        self.worker = worker
        self.setWindowTitle("Settings")
        self.resize(560, 560)
        self._original = dict(config.settings)
        s = config.settings

        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # ---- General
        g = QWidget(); f = QFormLayout(g)
        f.addRow("", QLabel("Push-to-talk: hold the hotkey anywhere in Windows, speak, then release."))
        self.hotkey = QKeySequenceEdit(QKeySequence(s["hotkey"]))
        self.hotkey.setMaximumSequenceLength(1)
        self.autostart = QCheckBox("Start with Windows")
        self.autostart.setChecked(autostart.is_enabled())
        self.start_min = QCheckBox("Start minimized to the system tray")
        self.start_min.setChecked(s["start_minimized"])
        self.notify = QCheckBox("Show tray notifications")
        self.notify.setChecked(s["notifications"])
        f.addRow("Push-to-talk hotkey", self.hotkey)
        f.addRow("", self.autostart)
        f.addRow("", self.start_min)
        f.addRow("", self.notify)
        self.tabs.addTab(g, "General")

        # ---- Microphone
        m = QWidget(); f = QFormLayout(m)
        self.device = NoWheelComboBox()
        self._fill_devices(s["input_device"])
        refresh = QPushButton("Restart microphone")
        refresh.setToolTip("Re-scan devices and reopen the mic")
        refresh.clicked.connect(self._restart_mic)
        dev_row = QHBoxLayout(); dev_row.addWidget(self.device, 1); dev_row.addWidget(refresh)
        self.live = QProgressBar(); self.live.setRange(0, 100); self.live.setTextVisible(False)
        self.live.setFixedHeight(10)
        worker.level.connect(self._on_level)
        f.addRow("Input device", dev_row)
        f.addRow("Live level", self.live)
        self.noise = NoWheelSlider(Qt.Horizontal); self.noise.setRange(0, 10)
        self.noise.setValue(s["mic_noise_filter"])
        self.noise.setToolTip("Suppresses background noise while you talk.\nHigher filters more; 0 = off.")
        self.noise_val = QLabel("Off" if s["mic_noise_filter"] == 0 else str(s["mic_noise_filter"]))
        self.noise.valueChanged.connect(lambda v: self.noise_val.setText("Off" if v == 0 else str(v)))
        noise_row = QHBoxLayout(); noise_row.addWidget(self.noise, 1); noise_row.addWidget(self.noise_val)
        f.addRow("Noise filter", noise_row)
        f.addRow("", QLabel("The mic stays off until you press the hotkey; recording ends when you release it."))
        self.tabs.addTab(m, "Microphone")

        # ---- Voice
        v = QWidget(); f = QFormLayout(v)
        self.speak_replies = QCheckBox("Speak replies aloud"); self.speak_replies.setChecked(s["speak_replies"])
        self.engine = NoWheelComboBox()
        for key, label in (("auto", "Auto (Windows voice for English, edge-tts for Thai)"),
                           ("edge", "edge-tts (online neural voices)"),
                           ("local", "Windows local voices (offline)")):
            self.engine.addItem(label, key)
        self.engine.setCurrentIndex(max(0, self.engine.findData(s["tts_engine"])))
        self.voice_th = self._voice_combo(s["voice_th"], ["th-TH-PremwadeeNeural", "th-TH-NiwatNeural"])
        self.voice_en = self._voice_combo(s["voice_en"], ["en-US-MichelleNeural",
                                                          "en-US-EmmaMultilingualNeural",
                                                          "en-US-JennyNeural", "en-US-AriaNeural",
                                                          "en-US-AndrewMultilingualNeural",
                                                          "en-GB-SoniaNeural", "en-US-GuyNeural"])
        self.voice_en.setToolTip("Free Microsoft neural voices (edge-tts).\n"
                                 "Michelle: natural & conversational · Emma: warm · Jenny/Aria: clear\n"
                                 "Andrew: male · Sonia: British accent.\n"
                                 "Audition one: pick it, click the box, then Test voice.")
        self.rate = NoWheelSpinBox(); self.rate.setRange(-50, 100); self.rate.setSuffix(" %"); self.rate.setValue(s["tts_rate"])
        self.volume = NoWheelSpinBox(); self.volume.setRange(0, 100); self.volume.setSuffix(" %"); self.volume.setValue(s["tts_volume"])
        test = QPushButton("Test voice"); test.clicked.connect(self._test_voice)
        f.addRow("", self.speak_replies)
        f.addRow("Engine", self.engine)
        f.addRow("Thai voice", self.voice_th)
        f.addRow("English voice", self.voice_en)
        f.addRow("Speed", self.rate)
        f.addRow("Volume", self.volume)
        f.addRow("", test)
        self.tabs.addTab(v, "Voice")

        # ---- AI
        a = QWidget(); f = QFormLayout(a)
        self.gem_key = QLineEdit(s["gemini_api_key"]); self.gem_key.setEchoMode(QLineEdit.Password)
        self.groq_key = QLineEdit(s["groq_api_key"]); self.groq_key.setEchoMode(QLineEdit.Password)
        self.groq_key.setToolTip("Free key at console.groq.com — used only for cloud speech-to-text.\n"
                                 "Leave empty to stay fully local/offline.")
        self.stt_engine = NoWheelComboBox()
        self.stt_engine.addItem("Auto (cloud first, local fallback)", "auto")
        self.stt_engine.addItem("Cloud only (Groq)", "cloud")
        self.stt_engine.addItem("Local only (offline)", "local")
        self.stt_engine.setCurrentIndex(max(0, self.stt_engine.findData(s["stt_engine"])))
        self.stt_engine.setToolTip("Auto: tries Groq cloud STT first; on any error it uses the local\n"
                                   "model for that request and pauses cloud for 60 s. Without a Groq\n"
                                   "key, Auto behaves like Local only.")
        show = QCheckBox("Show keys")
        show.toggled.connect(lambda on: [w.setEchoMode(
            QLineEdit.Normal if on else QLineEdit.Password) for w in (self.gem_key, self.groq_key)])
        self.stt_lang = NoWheelComboBox(); self.stt_lang.setEditable(True)
        self.stt_lang.addItems(["", "th", "en"])
        self.stt_lang.setCurrentText(s["stt_language"])
        self.stt_lang.setToolTip("Empty = auto-detect. Set 'th' if Thai is often misrecognised.")
        self.local_model = self._voice_combo(s["local_stt_model"], ["small", "medium", "large-v3-turbo", "base"])
        self.local_model.setToolTip("Local model size (CPU, offline).\n"
                                    "small ≈ 480 MB download, ~500 MB RAM — good for Thai & English.\n"
                                    "large-v3-turbo is more accurate but slower and uses more RAM.")
        self.local_threads = NoWheelSpinBox(); self.local_threads.setRange(1, 16); self.local_threads.setValue(s["local_stt_threads"])
        self.local_unload = NoWheelSpinBox(); self.local_unload.setRange(0, 240)
        self.local_unload.setSpecialValueText("Never"); self.local_unload.setSuffix(" min")
        self.local_unload.setValue(s["local_stt_unload_minutes"])
        self.local_compute = self._voice_combo(s["local_stt_compute_type"], ["int8", "int8_float32", "float32"])
        self.llm_model = QLineEdit(s["llm_model"])
        self.history = NoWheelSpinBox(); self.history.setRange(1, 50); self.history.setValue(s["history_turns"])
        self.prompt = QPlainTextEdit(s["system_prompt"] or config.DEFAULT_SYSTEM_PROMPT)
        self.prompt.setMinimumHeight(150)
        reset = QPushButton("Reset persona to default")
        reset.clicked.connect(lambda: self.prompt.setPlainText(config.DEFAULT_SYSTEM_PROMPT))
        f.addRow("Gemini API key", self.gem_key)
        f.addRow("Groq API key (cloud STT)", self.groq_key)
        f.addRow("", show)
        f.addRow("Speech engine", self.stt_engine)
        f.addRow("Speech language", self.stt_lang)
        f.addRow("Local model", self.local_model)
        f.addRow("CPU threads", self.local_threads)
        f.addRow("Unload when idle", self.local_unload)
        f.addRow("Compute type", self.local_compute)
        f.addRow("LLM model", self.llm_model)
        f.addRow("Memory (exchanges)", self.history)
        f.addRow("Persona / instructions", self.prompt)
        f.addRow("", reset)
        self.tabs.addTab(a, "AI")

        # ---- Models
        md = QWidget(); ml = QVBoxLayout(md)
        dir_row = QHBoxLayout()
        self.models_dir = QLineEdit(config.LOCAL_STT_MODELS_DIR or str(stt_local.MODEL_DIR))
        self.models_dir.setToolTip("Folder where Whisper models are downloaded.\n"
                                   "Models already in the old folder stay there until you move them.")
        browse_dir = QPushButton("Browse…")
        browse_dir.clicked.connect(self._browse_models_dir)
        dir_row.addWidget(self.models_dir, 1); dir_row.addWidget(browse_dir)
        ml.addLayout(dir_row)
        self.models = QTableWidget(0, 3)
        self.models.setHorizontalHeaderLabels(["Model", "Size", "Status"])
        self.models.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.models.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.models.setEditTriggers(QTableWidget.NoEditTriggers)
        ml.addWidget(self.models)
        mrow = QHBoxLayout()
        refresh = QPushButton("Refresh"); refresh.clicked.connect(self._refresh_models)
        self.dl_model = self._voice_combo("", ["base", "small", "medium", "large-v3-turbo"])
        self.dl_btn = QPushButton("Download model")
        self.dl_btn.setToolTip("Downloads the selected model into the folder above (runs in background).")
        self.dl_btn.clicked.connect(self._download_model)
        delete = QPushButton("Delete selected")
        delete.setToolTip("Deletes the highlighted model from disk.")
        delete.clicked.connect(self._delete_model)
        for b in (refresh, self.dl_model, self.dl_btn, delete):
            mrow.addWidget(b)
        mrow.addStretch(1)
        ml.addLayout(mrow)
        self.models_status = QLabel("")
        self.models_status.setStyleSheet("color: #9ca3af;")
        self.models_status.setWordWrap(True)
        self.model_status.connect(self.models_status.setText)
        ml.addWidget(self.models_status)
        self.tabs.addTab(md, "Models")
        self._refresh_models()

        # ---- Apps
        p = QWidget(); pl = QVBoxLayout(p)
        pl.addWidget(QLabel("Add your own apps, files or links. Say “open <name>”."))
        self.apps = QTableWidget(0, 2)
        self.apps.setHorizontalHeaderLabels(["Name", "Path, URL or protocol"])
        self.apps.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for item in s["custom_apps"]:
            self._add_app_row(item.get("name", ""), item.get("target", ""))
        btns = QHBoxLayout()
        add = QPushButton("Add"); add.clicked.connect(lambda: self._add_app_row("", ""))
        browse = QPushButton("Browse…"); browse.clicked.connect(self._browse_app)
        rem = QPushButton("Remove"); rem.clicked.connect(self._remove_app)
        for b in (add, browse, rem):
            btns.addWidget(b)
        btns.addStretch(1)
        pl.addWidget(self.apps); pl.addLayout(btns)
        self.tabs.addTab(p, "Apps")

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setObjectName("primary")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.tabs.setCurrentIndex(start_tab)

    # ------------------------------------------------------------ helpers
    def _voice_combo(self, current: str, options) -> QComboBox:
        box = NoWheelComboBox(); box.setEditable(True)
        box.addItems(options)
        box.setCurrentText(current)
        return box

    def _fill_devices(self, current: str) -> None:
        self.device.clear()
        self.device.addItem("System default", "")
        for name in list_input_devices():
            self.device.addItem(name, name)
        self.device.setCurrentIndex(max(0, self.device.findData(current)))

    def _restart_mic(self) -> None:
        self.worker.restart_mic()
        QTimer.singleShot(1500, lambda: self._fill_devices(self.device.currentData() or ""))

    def _on_level(self, v: float) -> None:
        if self.isVisible():
            self.live.setValue(int(v * 100))

    def _add_app_row(self, name: str, target: str) -> None:
        r = self.apps.rowCount()
        self.apps.insertRow(r)
        self.apps.setItem(r, 0, QTableWidgetItem(name))
        self.apps.setItem(r, 1, QTableWidgetItem(target))

    def _browse_app(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose an app or file")
        if path:
            row = self.apps.currentRow()
            if row < 0:
                self._add_app_row("", path)
                row = self.apps.rowCount() - 1
            else:
                self.apps.item(row, 1).setText(path)
            if not self.apps.item(row, 0).text():
                import os
                self.apps.item(row, 0).setText(os.path.splitext(os.path.basename(path))[0].lower())

    def _remove_app(self) -> None:
        row = self.apps.currentRow()
        if row >= 0:
            self.apps.removeRow(row)

    def _hotkey_text(self) -> str:
        seq = self.hotkey.keySequence().toString(QKeySequence.PortableText)
        return seq.split(",")[0].strip() or config.settings["hotkey"]

    def _collect(self) -> dict:
        prompt = self.prompt.toPlainText().strip()
        apps = []
        for r in range(self.apps.rowCount()):
            name = (self.apps.item(r, 0).text() if self.apps.item(r, 0) else "").strip()
            target = (self.apps.item(r, 1).text() if self.apps.item(r, 1) else "").strip()
            if name and target:
                apps.append({"name": name, "target": target})
        return {
            "hotkey": self._hotkey_text(),
            "start_minimized": self.start_min.isChecked(),
            "notifications": self.notify.isChecked(),
            "input_device": self.device.currentData() or "",
            "speak_replies": self.speak_replies.isChecked(),
            "tts_engine": self.engine.currentData(),
            "voice_th": self.voice_th.currentText().strip(),
            "voice_en": self.voice_en.currentText().strip(),
            "tts_rate": self.rate.value(),
            "tts_volume": self.volume.value(),
            "mic_noise_filter": self.noise.value(),
            "gemini_api_key": self.gem_key.text().strip(),
            "groq_api_key": self.groq_key.text().strip(),
            "stt_engine": self.stt_engine.currentData() or "auto",
            "stt_language": self.stt_lang.currentText().strip(),
            "local_stt_model": self.local_model.currentText().strip() or config.DEFAULTS["local_stt_model"],
            "local_stt_threads": self.local_threads.value(),
            "local_stt_unload_minutes": self.local_unload.value(),
            "local_stt_compute_type": self.local_compute.currentText().strip() or "int8",
            "local_stt_models_dir": self.models_dir.text().strip(),
            "llm_model": self.llm_model.text().strip(),
            "history_turns": self.history.value(),
            "system_prompt": "" if prompt == config.DEFAULT_SYSTEM_PROMPT.strip() else prompt,
            "custom_apps": apps,
        }

    # ------------------------------------------------------------ model manager

    def _browse_models_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Choose model folder",
            self.models_dir.text().strip() or str(stt_local.MODEL_DIR))
        if path:
            self.models_dir.setText(path)

    @staticmethod
    def _fmt_size(n: int) -> str:
        return f"{n / 1e9:.2f} GB" if n >= 1_000_000_000 else f"{n / 1e6:.0f} MB"

    def _refresh_models(self) -> None:
        selected = config.settings["local_stt_model"].strip() or config.DEFAULTS["local_stt_model"]
        self.models.setRowCount(0)
        for name, path, size in stt_local.installed_models():
            r = self.models.rowCount()
            self.models.insertRow(r)
            item = QTableWidgetItem(name)
            item.setData(Qt.UserRole, str(path))
            self.models.setItem(r, 0, item)
            self.models.setItem(r, 1, QTableWidgetItem(self._fmt_size(size)))
            self.models.setItem(r, 2, QTableWidgetItem("✔ in use" if name == selected else ""))

    def _delete_model(self) -> None:
        row = self.models.currentRow()
        if row < 0 or not self.models.item(row, 0):
            return
        name = self.models.item(row, 0).text()
        path = self.models.item(row, 0).data(Qt.UserRole)
        answer = QMessageBox.question(
            self, APP_NAME,
            f"Delete model '{name}'?\n\n{path}\n\nIt will be downloaded again if you use it.",
            QMessageBox.Yes | QMessageBox.No)
        if answer != QMessageBox.Yes:
            return
        try:
            shutil.rmtree(path)
            self.model_status.emit(f"🗑 Deleted '{name}'")
        except OSError as e:
            self.model_status.emit(f"❌ Could not delete '{name}': {e}")
        self._refresh_models()

    def _download_model(self) -> None:
        name = self.dl_model.currentText().strip()
        if not name:
            return
        config.update({"local_stt_models_dir": self.models_dir.text().strip()}, save=False)
        stt_local.unload()   # re-resolve the folder before downloading into it
        self.dl_btn.setEnabled(False)
        self.model_status.emit("Preparing…")
        threading.Thread(target=self._run_download, args=(name,), daemon=True).start()

    def _run_download(self, name: str) -> None:
        try:
            config.update({"local_stt_model": name}, save=False)
            t0 = time.monotonic()
            stt_local.ensure_model(on_status=lambda msg: self.model_status.emit(msg))
            took_s = time.monotonic() - t0
            size = next((s for n, _, s in stt_local.installed_models() if n == name), 0)
            self.model_status.emit(
                f"✅ '{name}' ready ({self._fmt_size(size)}) — downloaded/loaded in {took_s:.1f}s")
        except Exception as e:
            self.model_status.emit(f"❌ {e}")
        finally:
            config.update({"local_stt_model": self._original.get("local_stt_model", name)}, save=False)
            self.dl_btn.setEnabled(True)
            self._refresh_models()

    def _test_voice(self) -> None:
        config.update(self._collect(), save=False)   # preview only; restored on Cancel
        text = {"th": "สวัสดีครับ นี่คือเสียงทดสอบ",
                "en": "Hello, this is a voice test."}
        lang = "th"
        for key, field in (("th", self.voice_th), ("en", self.voice_en)):
            if field.hasFocus():
                lang = key
        threading.Thread(target=tts.speak, args=(text[lang],), daemon=True).start()

    def _save(self) -> None:
        values = self._collect()
        config.update(values)
        try:
            autostart.set_enabled(self.autostart.isChecked())
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Could not change autostart: {e}")
        self.accept()

    def reject(self) -> None:
        config.update(self._original, save=False)   # undo any voice-test preview
        super().reject()


# ====================================================================== tray

class Tray:
    def __init__(self, app, window: MainWindow, worker, open_settings, quit_app):
        self.window, self.worker, self.open_settings = window, worker, open_settings
        self.tray = QSystemTrayIcon(make_icon(STATE_COLORS["listening"]))
        window.tray = self.tray
        self.menu = QMenu()

        # Actions are parented to the menu so Python's GC never deletes them.
        self.status = QAction("Starting…", self.menu); self.status.setEnabled(False)
        show = QAction("Open window", self.menu); show.triggered.connect(self.show_window)
        self.pause = QAction("Pause microphone", self.menu); self.pause.triggered.connect(
            lambda: worker.set_paused(not worker.paused))
        stop = QAction("Stop speaking", self.menu); stop.triggered.connect(worker.stop_speaking)

        settings = QAction("Settings…", self.menu); settings.triggered.connect(lambda: open_settings())
        quit_ = QAction(exit_icon(), "Exit", self.menu); quit_.triggered.connect(quit_app)

        for item in (self.status, None, show, self.pause, stop):
            self.menu.addSeparator() if item is None else self.menu.addAction(item)
        self.menu.addAction(settings)
        self.menu.addSeparator()
        self.menu.addAction(quit_)

        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activated)
        worker.state_changed.connect(self.on_state)
        self.tray.show()
        self.on_state("listening", "")

    def show_window(self) -> None:
        self.window.show()
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            if self.window.isVisible():
                self.window.hide()
            else:
                self.show_window()

    def on_state(self, state: str, detail: str) -> None:
        title = STATE_TITLES.get(state, state)
        self.tray.setIcon(make_icon(STATE_COLORS.get(state, "#6b7280")))
        self.tray.setToolTip(f"{APP_NAME} — {title}")
        self.status.setText(f"● {title}")
        self.pause.setText("Resume microphone" if state == "paused" else "Pause microphone")
        if state == "error" and config.settings["notifications"] and detail:
            self.tray.showMessage(APP_NAME, detail, QSystemTrayIcon.Warning, 4000)


# ====================================================================== entry

def main() -> None:
    config.load()
    if sys.stdout is None or sys.stderr is None:      # pythonw: log to a file instead
        config.APP_DIR.mkdir(parents=True, exist_ok=True)
        log = open(config.APP_DIR / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(STYLE)

    lock = QLockFile(QDir.temp().filePath("voice_assistant_gui.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, "Voice Assistant is already running (check the system tray).")
        return

    from worker import AssistantWorker   # imported late so the lock check is fast
    worker = AssistantWorker()
    holder = {}

    def open_settings(start_tab: int = 0) -> None:
        win = holder["window"]
        dlg = SettingsDialog(worker, win if win.isVisible() else None, start_tab)
        if dlg.exec() == QDialog.Accepted:
            worker.apply_settings()

    def quit_app() -> None:
        window.really_quit = True
        worker.shutdown()
        holder["tray"].tray.hide()
        app.quit()

    window = MainWindow(worker, open_settings)
    holder["window"] = window
    holder["tray"] = Tray(app, window, worker, open_settings, quit_app)
    worker.start()

    if "--minimized" in sys.argv or config.settings["start_minimized"]:
        if config.settings["notifications"]:
            holder["tray"].tray.showMessage(APP_NAME, "Listening in the system tray.",
                                            QSystemTrayIcon.Information, 3000)
    else:
        window.show()

    if not config.GEMINI_API_KEY:
        window.show()
        QTimer.singleShot(400, lambda: (
            QMessageBox.information(window, APP_NAME, "Welcome! Add your Gemini API key to get started."),
            open_settings(3)))

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
