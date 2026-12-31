"""Third page: trim a take, fit it to a time limit and export it."""

from contextlib import suppress
from dataclasses import replace
from pathlib import Path
from subprocess import CalledProcessError
from tempfile import TemporaryDirectory

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTime, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .exporter import Exporter
from .media import EXPORT_FILTER, MAX_SPEED, Edit, format_time, loudness, shift_audio, suggest_trim
from .widgets import TrimBar, VideoView, label

RUSHED_SPEED = 1.25  # beyond this, speech starts to sound hurried
SYNC_STEP = 10  # milliseconds per slider step
SYNC_RANGE = 500


class ReviewPage(QWidget):
    retake_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._settings = QSettings()
        self._workspace = TemporaryDirectory(prefix="teleprompter-", ignore_cleanup_errors=True)
        self._take = ""  # the original recording
        self._source = ""  # what is played and exported: the take, or a copy with its audio shifted
        self._loading = False
        self._resume: tuple[float, bool] = (0.0, False)  # position and whether to play, once loaded
        self._duration = 0.0
        self._edit = Edit(0.0, 1.0)
        self._suggestion = (0.0, 1.0)

        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(QAudioOutput(self))
        self._player.setPitchCompensation(True)
        self._player.positionChanged.connect(self._on_position)
        self._player.playbackStateChanged.connect(self._on_playback)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(self._on_player_error)
        self._exporter = Exporter(self)
        self._exporter.progress.connect(lambda percent: self._progress.setValue(percent))
        self._exporter.finished.connect(self._on_exported)
        self._exporter.failed.connect(self._on_export_failed)

        video = VideoView()
        self._player.setVideoOutput(video.sink)
        self._trim_bar = TrimBar()
        self._trim_bar.trimmed.connect(self._on_trimmed)
        self._trim_bar.seeked.connect(self._seek)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(video, stretch=1)
        layout.addWidget(self._trim_bar)
        layout.addLayout(self._build_trim_row())
        layout.addLayout(self._build_export_row())
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, activated=self._toggle_playback)

    def _build_trim_row(self) -> QHBoxLayout:
        self._play_button = QPushButton("Play", clicked=self._toggle_playback)
        self._play_button.setFixedWidth(90)
        self._suggest_button = QPushButton(clicked=lambda: self._set_trim(*self._suggestion))
        self._reset_button = QPushButton("Undo trim", clicked=lambda: self._set_trim(0.0, self._duration))
        self._result = label()
        row = QHBoxLayout()
        row.addWidget(self._play_button)
        row.addWidget(self._suggest_button)
        row.addWidget(self._reset_button)
        row.addStretch()
        row.addWidget(self._result)
        return row

    def _build_export_row(self) -> QHBoxLayout:
        self._limit = QTimeEdit(displayFormat="mm:ss")
        self._limit.setSpecialValueText("None")
        self._limit.setToolTip("Minutes and seconds. The speed adjusts to fit.")
        self._limit.timeChanged.connect(self._fit_to_limit)
        self._speed = QDoubleSpinBox(minimum=0.5, maximum=MAX_SPEED, singleStep=0.01, value=1.0, suffix="x")
        self._speed.valueChanged.connect(self._on_speed)
        self._sync = QSlider(Qt.Orientation.Horizontal)
        self._sync.setRange(-SYNC_RANGE // SYNC_STEP, SYNC_RANGE // SYNC_STEP)
        self._sync.setPageStep(5)
        self._sync.setFixedWidth(140)
        self._sync.setToolTip("Drag right if you hear words before your lips move, left if you hear them after.")
        self._sync_label = label()
        self._sync_label.setFixedWidth(90)
        self._sync_delay = QTimer(self, singleShot=True, interval=250, timeout=self._apply_sync)
        self._sync.valueChanged.connect(self._on_sync)
        self._sync.setValue(int(self._settings.value("audio_sync", 0)) // SYNC_STEP)
        self._on_sync()
        self._progress = QProgressBar(textVisible=False)
        self._progress.setFixedWidth(100)
        self._retake_button = QPushButton("Record again", clicked=self._retake)
        self._export_button = QPushButton("Export…", clicked=self._export)
        self._export_button.setProperty("role", "primary")
        self._cancel_button = QPushButton("Cancel", clicked=self._cancel_export)

        row = QHBoxLayout()
        for name, field in (("Time limit", self._limit), ("Speed", self._speed)):
            field.setFixedWidth(90)
            row.addWidget(label(name, "muted"))
            row.addWidget(field)
            row.addSpacing(16)
        row.addWidget(label("Audio sync", "muted"))
        row.addWidget(self._sync)
        row.addWidget(self._sync_label)
        row.addStretch()
        for widget in (self._progress, self._cancel_button, self._retake_button, self._export_button):
            row.addWidget(widget)
        self._set_exporting(False)
        return row

    # Loading and closing

    def open(self, path: str) -> None:
        self._take = path
        self._duration = 0.0
        self._resume = (0.0, False)
        self._load()

    def _load(self) -> None:
        self._source = self._synced_take()
        self._player.setSource(QUrl.fromLocalFile(self._source))

    def _synced_take(self) -> str:
        """The take itself, or a temporary copy with its audio shifted by the sync setting."""
        for old_copy in Path(self._workspace.name).iterdir():
            with suppress(OSError):  # still being played; removed next time or on exit
                old_copy.unlink()
        offset = self._sync_offset()
        if not offset:
            return self._take
        copy = str(Path(self._workspace.name) / f"{Path(self._take).stem} {offset}.mkv")
        try:
            shift_audio(self._take, copy, offset / 1000)
        except (CalledProcessError, OSError):
            self._warn("Couldn't adjust the audio", "The original recording will be used instead.")
            return self._take
        return copy

    def close_media(self) -> None:
        self._exporter.cancel()
        self._sync_delay.stop()
        self._take = ""
        self._player.setSource(QUrl())

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        # "Loaded" is also reported when playback stops, so only trust it after "loading".
        if status == QMediaPlayer.MediaStatus.LoadingMedia:
            self._loading = True
        if status != QMediaPlayer.MediaStatus.LoadedMedia or not self._loading:
            return
        self._loading = False
        duration = self._player.duration() / 1000
        # A new take starts untrimmed; adjusting the sync of an open one keeps its trim.
        start = self._edit.start if self._duration else 0.0
        end = min(self._edit.end, duration) if self._duration and self._edit.end < self._duration else duration
        self._duration = duration

        levels = loudness(self._source)
        self._suggestion = suggest_trim(levels, duration)
        self._suggest_button.setText(
            f"Trim silence ({self._suggestion[0]:.1f}s start, {duration - self._suggestion[1]:.1f}s end)"
        )
        self._trim_bar.load(levels, duration)
        self._set_trim(start, end)

        position, playing = self._resume
        self._seek(max(start, position))
        self._player.setPlaybackRate(self._edit.speed)
        self._player.play() if playing else self._player.pause()  # pausing shows the current frame

    def _on_player_error(self, _, message: str) -> None:
        self._warn("Couldn't play the take", message)
        if not self._duration:  # it never opened, so there is nothing to review
            self._retake()

    # Editing

    def _set_trim(self, start: float, end: float) -> None:
        self._trim_bar.set_trim(start, end)
        self._on_trimmed(start, end)
        self._seek(start)

    def _on_trimmed(self, start: float, end: float) -> None:
        self._edit = replace(self._edit, start=start, end=end)
        self._fit_to_limit()

    def _limit_seconds(self) -> int:
        return QTime(0, 0).secsTo(self._limit.time())

    def _fit_to_limit(self) -> None:
        if limit := self._limit_seconds():
            self._speed.setValue(self._edit.fit(limit).speed)
        self._refresh()

    def _on_speed(self, speed: float) -> None:
        self._edit = replace(self._edit, speed=round(speed, 2))
        self._player.setPlaybackRate(speed)
        self._refresh()

    def _sync_offset(self) -> int:
        """Milliseconds by which the audio is played later than it was recorded."""
        return self._sync.value() * SYNC_STEP

    def _on_sync(self) -> None:
        offset = self._sync_offset()
        self._sync_label.setText(f"{abs(offset)} ms {'later' if offset > 0 else 'earlier'}" if offset else "0 ms")
        self._sync_delay.start()  # wait for the slider to settle

    def _apply_sync(self) -> None:
        self._settings.setValue("audio_sync", self._sync_offset())  # the lag is the camera's, so it recurs
        if self._take:
            self._resume = (self._player.position() / 1000, self._player.isPlaying())
            self._load()

    def _refresh(self) -> None:
        limit, final = self._limit_seconds(), self._edit.duration
        text = f"Recorded {format_time(self._duration)}, exports as <b>{format_time(final)}</b>"
        if limit and final > limit:
            text += f" <span style='color:{theme.RECORD}'>over the limit, trim more or raise the speed</span>"
        elif limit:
            text += f" <span style='color:{theme.GOOD}'>within the limit</span>"
        if self._edit.speed > RUSHED_SPEED:
            text += f" <span style='color:{theme.TRIM}'>may sound rushed</span>"
        self._result.setText(text)
        trim = (self._edit.start, self._edit.end)
        self._suggest_button.setEnabled(trim != self._suggestion)
        self._reset_button.setEnabled(trim != (0.0, self._duration))

    # Playback, within the trimmed range

    def _seek(self, seconds: float) -> None:
        self._player.setPosition(round(seconds * 1000))
        self._trim_bar.set_playhead(seconds)

    def _toggle_playback(self) -> None:
        if self._player.isPlaying():
            self._player.pause()
            return
        position = self._player.position() / 1000
        if not self._edit.start <= position < self._edit.end - 0.05:
            self._seek(self._edit.start)
        self._player.play()

    def _on_position(self, milliseconds: int) -> None:
        self._trim_bar.set_playhead(milliseconds / 1000)
        if self._player.isPlaying() and milliseconds / 1000 >= self._edit.end:
            self._player.pause()

    def _on_playback(self) -> None:
        self._play_button.setText("Pause" if self._player.isPlaying() else "Play")

    # Leaving and exporting

    def _retake(self) -> None:
        self.close_media()
        self.retake_requested.emit()

    def _export(self) -> None:
        self._player.pause()
        if self._sync_delay.isActive():
            self._sync_delay.stop()
            self._apply_sync()
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        suggestion = str(Path(folder) / f"{Path(self._take).stem} final.mp4")
        path, _ = QFileDialog.getSaveFileName(self, "Export video", suggestion, EXPORT_FILTER)
        if not path:
            return
        if Path(path) == Path(self._take):
            self._warn("Choose another name", "That would overwrite the original recording.")
            return
        self._set_exporting(True)
        self._exporter.start(self._source, path, self._edit)

    def _cancel_export(self) -> None:
        self._exporter.cancel()
        self._set_exporting(False)

    def _set_exporting(self, exporting: bool) -> None:
        self._progress.setValue(0)
        self._progress.setVisible(exporting)
        self._cancel_button.setVisible(exporting)
        self._retake_button.setVisible(not exporting)
        self._sync.setEnabled(not exporting)
        self._export_button.setEnabled(not exporting)

    def _on_exported(self, path: str) -> None:
        self._set_exporting(False)
        box = QMessageBox(QMessageBox.Icon.Information, "Video exported", f"Saved to {path}", parent=self)
        show = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is show:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def _on_export_failed(self, message: str) -> None:
        self._set_exporting(False)
        self._warn("Export failed", message)

    def _warn(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)
