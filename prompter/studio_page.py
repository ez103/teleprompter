"""Second page: read from the teleprompter while recording."""

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtMultimedia import QCameraFormat, QMediaDevices
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .media import format_time
from .prompter_view import FONT_SIZES, PrompterView
from .recorder import Recorder, best_formats
from .script import Script
from .speech import SpeechListener
from .tracker import ScriptTracker
from .widgets import RecordButton, VideoView, label

COUNTDOWN = 3
SIDE_WIDTH = 300


class StudioPage(QWidget):
    edit_requested = Signal()
    recorded = Signal(str)  # path of the take

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._settings = QSettings()
        self._devices = QMediaDevices(self)
        self._is_open = False
        self._script = Script.parse("")
        self._tracker = ScriptTracker([])
        self._count = 0
        self._countdown = QTimer(self, interval=1000, timeout=self._tick)

        self._prompter = PrompterView()
        self._prompter.word_chosen.connect(lambda word: self._jump(self._script.spoken_index(word)))
        self._self_view = VideoView(mirrored=True)
        self._self_view.setFixedSize(SIDE_WIDTH, SIDE_WIDTH * 9 // 16)
        self._recorder = Recorder(self._self_view.sink, self)
        self._recorder.elapsed.connect(lambda ms: self._clock.setText(format_time(ms / 1000)))
        self._recorder.finished.connect(self.recorded)
        self._recorder.failed.connect(self._on_failed)

        self._status = label("Loading voice tracking…", "muted")
        self._listener = SpeechListener(self)
        self._listener.heard.connect(self._on_heard)
        self._listener.status.connect(lambda text: self._status.setText(text or "Following your voice"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._prompter, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        layout.addWidget(self._build_deck())

        for key, action in {
            Qt.Key.Key_Space: self._toggle_recording,
            Qt.Key.Key_Up: lambda: self._prompter.step_line(-1),
            Qt.Key.Key_Down: lambda: self._prompter.step_line(1),
        }.items():
            QShortcut(QKeySequence(key), self, activated=action)

    # Construction

    def _build_deck(self) -> QFrame:
        deck = QFrame(objectName="deck")
        layout = QHBoxLayout(deck)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.addWidget(self._build_self_view_panel())
        layout.addStretch()
        layout.addLayout(self._build_transport())
        layout.addStretch()
        layout.addWidget(self._build_settings())
        return deck

    def _build_self_view_panel(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(SIDE_WIDTH)
        toggle = QPushButton("Hide self-view", focusPolicy=Qt.FocusPolicy.NoFocus)

        def switch() -> None:
            visible = self._self_view.isHidden()
            self._self_view.setVisible(visible)
            toggle.setText("Hide self-view" if visible else "Show self-view")

        toggle.clicked.connect(switch)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._self_view)
        layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        return panel

    def _build_transport(self) -> QVBoxLayout:
        self._clock = label(format_time(0), "clock")
        self._record_button = RecordButton()
        self._record_button.clicked.connect(self._toggle_recording)
        self._edit_button = QPushButton("Edit script", focusPolicy=Qt.FocusPolicy.NoFocus)
        self._edit_button.clicked.connect(self.edit_requested)
        top_button = QPushButton("Back to top", focusPolicy=Qt.FocusPolicy.NoFocus)
        top_button.clicked.connect(lambda: self._jump(0))
        for button in (self._edit_button, top_button):
            button.setFixedWidth(120)

        buttons = QHBoxLayout()
        buttons.setSpacing(24)
        for button in (self._edit_button, self._record_button, top_button):
            buttons.addWidget(button)
        layout = QVBoxLayout()
        layout.setSpacing(12)
        layout.addStretch()
        layout.addWidget(self._clock, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addLayout(buttons)
        layout.addWidget(self._status, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        return layout

    def _build_settings(self) -> QWidget:
        self._cameras = QComboBox()
        self._formats = QComboBox()
        self._microphones = QComboBox()
        for combo in (self._cameras, self._formats, self._microphones):
            combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # keep Space and arrows for the shortcuts
            combo.setMinimumContentsLength(1)
        self._cameras.currentIndexChanged.connect(self._list_formats)
        self._formats.currentIndexChanged.connect(self._use_camera)
        self._microphones.currentIndexChanged.connect(self._use_microphone)
        self._devices.videoInputsChanged.connect(self._list_devices)
        self._devices.audioInputsChanged.connect(self._list_devices)

        text_size = QSlider(Qt.Orientation.Horizontal, focusPolicy=Qt.FocusPolicy.NoFocus)
        text_size.setRange(*FONT_SIZES)
        text_size.valueChanged.connect(self._prompter.set_font_size)
        text_size.valueChanged.connect(lambda size: self._settings.setValue("text_size", size))
        text_size.setValue(int(self._settings.value("text_size", 42)))

        self._inputs = QWidget()
        inputs = QFormLayout(self._inputs)
        inputs.setContentsMargins(0, 0, 0, 0)
        inputs.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for name, combo in (("Camera", self._cameras), ("Quality", self._formats), ("Mic", self._microphones)):
            inputs.addRow(label(name, "muted"), combo)
        size_row = QHBoxLayout()
        size_row.addWidget(label("Text size", "muted"))
        size_row.addWidget(text_size)

        panel = QWidget()
        panel.setFixedWidth(SIDE_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._inputs)
        layout.addLayout(size_row)
        layout.addStretch()
        return panel

    @property
    def has_script(self) -> bool:
        return bool(self._script.spoken)

    # Opening and closing: devices are only in use while this page is open

    def open(self, script: Script | None = None) -> None:
        """Start the camera and voice tracking, with a new script if one is given."""
        self._is_open = True
        if script:
            self._script = script
            self._tracker = ScriptTracker(script.spoken)
            self._prompter.set_script(script.paragraphs)
            self._listener.expect(script.spoken)
        self._clock.setText(format_time(0))
        self._jump(0)
        self._list_devices()

    def close_devices(self) -> None:
        self._is_open = False
        self._recorder.release_camera()
        self._listener.stop()

    def _list_devices(self) -> None:
        if not self._is_open or self._recorder.is_recording:
            return
        _fill(self._cameras, [(c.description(), c) for c in self._devices.videoInputs()])
        _fill(self._microphones, [(m.description(), m) for m in self._devices.audioInputs()])
        self._list_formats()
        self._use_microphone()
        has_camera = self._cameras.count() > 0
        self._record_button.setEnabled(has_camera)
        self._self_view.set_placeholder("Waiting for camera" if has_camera else "No camera found")

    def _list_formats(self) -> None:
        camera = self._cameras.currentData()
        formats = best_formats(camera) if camera else []
        _fill(self._formats, [(_describe(camera_format), camera_format) for camera_format in formats])
        self._use_camera()

    def _use_camera(self) -> None:
        if self._is_open and self._formats.currentData():
            self._recorder.set_camera(self._cameras.currentData(), self._formats.currentData())

    def _use_microphone(self) -> None:
        if self._is_open and (microphone := self._microphones.currentData()):
            self._recorder.set_microphone(microphone)
            self._listener.listen_to(microphone)

    # Following the reader

    def _on_heard(self, words: list[str], final: bool, session: int) -> None:
        if session == self._listener.session and not self._countdown.isActive():
            self._prompter.set_position(self._script.displayed_index(self._tracker.hear(words, final)))

    def _jump(self, position: int) -> None:
        self._tracker.jump(position)
        self._prompter.set_position(self._script.displayed_index(position))
        self._listener.restart()

    # Recording

    def _toggle_recording(self) -> None:
        if self._countdown.isActive() or self._recorder.is_recording:
            self._stop()
        elif self._record_button.isEnabled():
            self._set_busy(True)
            self._count = COUNTDOWN
            self._prompter.set_message(str(self._count))
            self._countdown.start()

    def _tick(self) -> None:
        self._count -= 1
        if self._count == 1:
            self._recorder.start()  # a second early, so the first word is never clipped
        if self._count:
            self._prompter.set_message(str(self._count))
        else:
            self._end_countdown()
            self._prompter.set_live(True)

    def _end_countdown(self) -> None:
        self._countdown.stop()
        self._prompter.set_message("")
        self._jump(0)

    def _stop(self) -> None:
        self._end_countdown()
        self._set_busy(False)
        self._recorder.stop()

    def _set_busy(self, busy: bool) -> None:
        """Lock the settings from the start of the countdown until the take ends."""
        self._record_button.set_active(busy)
        self._inputs.setEnabled(not busy)
        self._edit_button.setEnabled(not busy)
        if not busy:
            self._prompter.set_live(False)

    def _on_failed(self, message: str) -> None:
        self._stop()
        QMessageBox.warning(self, "Recording problem", f"{message}\n\nCheck that no other app is using the camera.")


def _describe(camera_format: QCameraFormat) -> str:
    width, height = camera_format.resolution().toTuple()
    return f"{width} × {height}, {camera_format.maxFrameRate():.0f} fps"


def _fill(combo: QComboBox, items: list[tuple[str, object]]) -> None:
    """Replace a combo's items without signalling, keeping the selection if possible."""
    selected = combo.currentText()
    combo.blockSignals(True)
    combo.clear()
    for text, data in items:
        combo.addItem(text, data)
    combo.setCurrentIndex(max(0, combo.findText(selected)) if items else -1)
    combo.blockSignals(False)
