"""Third page: trim a take, fit it to a time limit and export it."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTime, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .exporter import Exporter
from .media import EXPORT_FILTER, MAX_SPEED, Edit, format_time, loudness, suggest_trim
from .widgets import TrimBar, VideoView, label

RUSHED_SPEED = 1.25  # beyond this, speech starts to sound hurried


class ReviewPage(QWidget):
    retake_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._source = ""
        self._duration = 0.0
        self._edit = Edit(0.0, 1.0)
        self._suggestion = (0.0, 1.0)

        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(QAudioOutput(self))
        self._player.setPitchCompensation(True)
        self._player.positionChanged.connect(self._on_position)
        self._player.playbackStateChanged.connect(self._on_playback)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(lambda _, message: self._warn("Couldn't play the take", message))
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
        self._progress = QProgressBar(textVisible=False)
        self._progress.setFixedWidth(160)
        self._retake_button = QPushButton("Record again", clicked=self._retake)
        self._export_button = QPushButton("Export…", clicked=self._export)
        self._export_button.setProperty("role", "primary")
        self._cancel_button = QPushButton("Cancel", clicked=self._cancel_export)

        row = QHBoxLayout()
        for name, field in (("Time limit", self._limit), ("Speed", self._speed)):
            field.setFixedWidth(110)
            row.addWidget(label(name, "muted"))
            row.addWidget(field)
            row.addSpacing(16)
        row.addStretch()
        for widget in (self._progress, self._cancel_button, self._retake_button, self._export_button):
            row.addWidget(widget)
        self._set_exporting(False)
        return row

    # Loading and closing

    def open(self, path: str) -> None:
        self._source = path
        self._duration = 0.0
        self._player.setSource(QUrl.fromLocalFile(path))

    def close_media(self) -> None:
        self._exporter.cancel()
        self._player.setSource(QUrl())

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and not self._duration:
            self._duration = self._player.duration() / 1000
            levels = loudness(self._source)
            self._suggestion = suggest_trim(levels, self._duration)
            self._trim_bar.load(levels, self._duration)
            start, end = self._suggestion
            self._suggest_button.setText(f"Trim silence ({start:.1f}s start, {self._duration - end:.1f}s end)")
            self._set_trim(0.0, self._duration)
            self._player.pause()  # shows the first frame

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
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
        suggestion = str(Path(folder) / f"{Path(self._source).stem} final.mp4")
        path, _ = QFileDialog.getSaveFileName(self, "Export video", suggestion, EXPORT_FILTER)
        if not path:
            return
        if Path(path) == Path(self._source):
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
        self._retake_button.setEnabled(not exporting)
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
