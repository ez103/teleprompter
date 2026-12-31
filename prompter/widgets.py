"""Small custom widgets: video view, record button and trim bar."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtMultimedia import QVideoFrame, QVideoSink
from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

from . import theme


def label(text: str = "", role: str = "") -> QLabel:
    """A QLabel styled by the theme according to its role."""
    widget = QLabel(text)
    widget.setProperty("role", role)
    return widget


class VideoView(QWidget):
    """Shows the frames sent to `sink`, optionally mirrored as people expect to see themselves."""

    def __init__(self, mirrored: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self._placeholder = ""
        self._mirrored = mirrored
        self._frame = QVideoFrame()
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._show_frame)

    def set_placeholder(self, text: str) -> None:
        """Text shown until the first frame arrives."""
        self._placeholder = text
        self.update()

    def _show_frame(self, frame: QVideoFrame) -> None:
        self._frame = frame
        self.update()

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 6, 6)
        painter.setClipPath(shape)
        painter.fillRect(self.rect(), QColor("#000000"))
        if self._frame.isValid():
            if self._mirrored:
                painter.translate(self.width(), 0)
                painter.scale(-1, 1)
            self._frame.paint(painter, QRectF(self.rect()), QVideoFrame.PaintOptions())
        else:
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._placeholder)


class RecordButton(QAbstractButton):
    """A round button showing a dot to record or a square to stop."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._active = False
        self.setFixedSize(68, 68)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.set_active(False)

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setToolTip("Stop (Space)" if active else "Record (Space)")
        self.setAccessibleName("Stop" if active else "Record")
        self.update()

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        painter.setPen(QPen(QColor(theme.TEXT), 3))
        painter.drawEllipse(QRectF(self.rect()).adjusted(2, 2, -2, -2))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.RECORD).lighter(115 if self.underMouse() else 100))
        side, radius = (26, 5) if self._active else (52, 26)
        painter.drawRoundedRect(QRectF((68 - side) / 2, (68 - side) / 2, side, side), radius, radius)


class TrimBar(QWidget):
    """A waveform with draggable start and end handles and a playhead."""

    trimmed = Signal(float, float)  # start, end in seconds, while dragging
    seeked = Signal(float)

    HANDLE = 12
    MIN_LENGTH = 0.5  # seconds

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(72)
        self.setMouseTracking(True)
        self._drag: str | None = None
        self.load([], 1.0)

    def load(self, levels: list[float], duration: float) -> None:
        self._levels, self._duration = levels, duration
        self._playhead = 0.0
        self.set_trim(0.0, duration)

    def set_trim(self, start: float, end: float) -> None:
        self._start, self._end = start, end
        self.update()

    def set_playhead(self, seconds: float) -> None:
        self._playhead = seconds
        self.update()

    def _track(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self.HANDLE, 0, -self.HANDLE, 0)

    def _x(self, seconds: float) -> float:
        track = self._track()
        return track.x() + track.width() * seconds / self._duration

    def _seconds(self, x: float) -> float:
        track = self._track()
        return max(0.0, min(self._duration, (x - track.x()) / track.width() * self._duration))

    def _handle_at(self, x: float) -> str | None:
        """Handles sit outside the kept range, so each has its own grab area."""
        if abs(x - (self._x(self._start) - self.HANDLE / 2)) <= self.HANDLE:
            return "start"
        if abs(x - (self._x(self._end) + self.HANDLE / 2)) <= self.HANDLE:
            return "end"
        return None

    def mousePressEvent(self, event) -> None:
        self._drag = self._handle_at(event.position().x()) or "playhead"
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        seconds = self._seconds(x)
        match self._drag:
            case None:
                over_handle = self._handle_at(x) is not None
                self.setCursor(Qt.CursorShape.SizeHorCursor if over_handle else Qt.CursorShape.PointingHandCursor)
            case "playhead":
                self.seeked.emit(seconds)
            case "start":
                self.set_trim(max(0.0, min(seconds, self._end - self.MIN_LENGTH)), self._end)
                self.trimmed.emit(self._start, self._end)
            case "end":
                self.set_trim(self._start, min(self._duration, max(seconds, self._start + self.MIN_LENGTH)))
                self.trimmed.emit(self._start, self._end)

    def mouseReleaseEvent(self, _) -> None:
        self._drag = None

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = self._track()
        painter.fillRect(track, QColor(theme.PANEL))
        self._paint_waveform(painter, track)

        left, right = self._x(self._start), self._x(self._end)
        shade = QColor(21, 23, 26, 190)
        painter.fillRect(QRectF(track.left(), 0, left - track.left(), track.height()), shade)
        painter.fillRect(QRectF(right, 0, track.right() - right, track.height()), shade)

        painter.setPen(QPen(QColor(theme.TRIM), 2))
        painter.drawLine(QPointF(left, 1), QPointF(right, 1))
        painter.drawLine(QPointF(left, track.height() - 1), QPointF(right, track.height() - 1))
        for x in (left - self.HANDLE, right):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.TRIM))
            painter.drawRoundedRect(QRectF(x, 0, self.HANDLE, track.height()), 3, 3)
            painter.setPen(QPen(QColor(theme.BACKDROP), 2))
            middle = QPointF(x + self.HANDLE / 2, track.center().y())
            painter.drawLine(middle - QPointF(0, 8), middle + QPointF(0, 8))

        painter.setPen(QPen(QColor(theme.TEXT), 2))
        playhead = self._x(self._playhead)
        painter.drawLine(QPointF(playhead, 0), QPointF(playhead, track.height()))

    def _paint_waveform(self, painter: QPainter, track: QRectF) -> None:
        if not self._levels:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.MUTED))
        bars = int(track.width() // 4)
        peak = max(self._levels) or 1
        for bar in range(bars):
            first = bar * len(self._levels) // bars
            last = max(first + 1, (bar + 1) * len(self._levels) // bars)
            height = max(2.0, (track.height() - 16) * max(self._levels[first:last]) / peak)
            painter.drawRect(QRectF(track.x() + bar * 4, track.center().y() - height / 2, 2.5, height))
