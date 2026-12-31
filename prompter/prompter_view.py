"""The teleprompter: a hooded glass panel that scrolls the script past a reading line."""

import math
from bisect import bisect_right
from dataclasses import dataclass

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

FONT_SIZES = (28, 60)
VISIBLE_LINES = 5
READING_LINE = 1  # lines kept visible above the one being read
LINE_SPACING = 1.42
PARAGRAPH_GAP = 0.4  # lines
COLUMN_EMS = 17  # narrow enough to read without visible eye movement
BEZEL = 16
GUTTER = 52  # room for the reading markers
SCROLL_SMOOTHING = 0.35  # seconds to cover most of the distance to the target
FRAME_MS = 16

UNREAD = QColor("#ffffff")
READ = QColor("#60666d")


@dataclass(frozen=True)
class PlacedWord:
    text: str
    x: float
    width: float
    line: int


class PrompterView(QWidget):
    word_chosen = Signal(int)  # the reader clicked or scrolled to this word

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._paragraphs: list[list[str]] = []
        self._words: list[PlacedWord] = []
        self._line_tops: list[float] = []
        self._line_starts: list[int] = []
        self._position = 0
        self._scroll = 0.0
        self._message = ""
        self._live = False
        self._clock = QElapsedTimer()
        self._animation = QTimer(self, interval=FRAME_MS, timeout=self._animate)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_font_size(42)

    # State

    def set_script(self, paragraphs: list[list[str]]) -> None:
        self._paragraphs = paragraphs
        self._position = 0
        self._lay_out()

    def set_font_size(self, pixels: int) -> None:
        self._font = QFont("Segoe UI Semibold")
        self._font.setPixelSize(pixels)
        self._line_height = pixels * LINE_SPACING
        self._column = pixels * COLUMN_EMS
        self.updateGeometry()
        self._lay_out()

    def set_position(self, word: int) -> None:
        """Mark every word before `word` as read and scroll to it."""
        if word != self._position:
            self._position = word
            self._start_scrolling()

    def set_message(self, message: str) -> None:
        """Cover the script with large text, such as a countdown."""
        self._message = message
        self.update()

    def set_live(self, live: bool) -> None:
        """Light the tally lamp."""
        self._live = live
        self.update()

    def step_line(self, lines: int) -> None:
        if self._words:
            line = self._line_of(self._position) + lines
            self.word_chosen.emit(self._line_starts[max(0, min(line, len(self._line_starts) - 1))])

    def sizeHint(self) -> QSize:
        width = self._column + 2 * (GUTTER + BEZEL)
        return QSize(round(width), round(VISIBLE_LINES * self._line_height + 2 * BEZEL))

    # Layout and scrolling

    def _lay_out(self) -> None:
        metrics = QFontMetricsF(self._font)
        space = metrics.horizontalAdvance(" ")
        self._words, self._line_tops, self._line_starts = [], [], []
        top = 0.0
        for paragraph in self._paragraphs:
            x = math.inf
            for text in paragraph:
                width = metrics.horizontalAdvance(text)
                if x + width > self._column:
                    x = 0.0
                    self._line_tops.append(top)
                    self._line_starts.append(len(self._words))
                    top += self._line_height
                self._words.append(PlacedWord(text, x, width, len(self._line_tops) - 1))
                x += width + space
            top += PARAGRAPH_GAP * self._line_height
        self._scroll = self._scroll_target()
        self.update()

    def _line_of(self, word: int) -> int:
        return self._words[min(word, len(self._words) - 1)].line

    def _scroll_target(self) -> float:
        """Scroll continuously with the words read, keeping the current line at the markers."""
        if not self._words:
            return 0.0
        if self._position >= len(self._words):
            return self._line_tops[-1]
        word = self._words[self._position]
        top = self._line_tops[word.line]
        following = self._line_tops[word.line + 1] if word.line + 1 < len(self._line_tops) else top
        return top + (following - top) * (word.x / self._column - 0.5)

    def _start_scrolling(self) -> None:
        if not self._animation.isActive():
            self._clock.start()
            self._animation.start()
        self.update()

    def _animate(self) -> None:
        remaining = self._scroll_target() - self._scroll
        if abs(remaining) < 0.25:
            self._animation.stop()
        self._scroll += remaining * (1 - math.exp(-self._clock.restart() / 1000 / SCROLL_SMOOTHING))
        self.update()

    # Input

    def wheelEvent(self, event) -> None:
        if delta := event.angleDelta().y():
            self.step_line(-1 if delta > 0 else 1)

    def mousePressEvent(self, event) -> None:
        origin = self._text_origin()
        x, y = event.position().x() - origin.x(), event.position().y() - origin.y()
        line = bisect_right(self._line_tops, y) - 1
        for index in range(self._line_starts[line] if line >= 0 else len(self._words), len(self._words)):
            word = self._words[index]
            if word.line != line:
                break
            if x <= word.x + word.width:
                self.word_chosen.emit(index)
                break

    # Painting

    def _glass(self) -> QRectF:
        return QRectF(self.rect()).adjusted(BEZEL, BEZEL, -BEZEL, -BEZEL)

    def _text_origin(self) -> QPointF:
        glass = self._glass()
        return QPointF(glass.x() + GUTTER, glass.y() + READING_LINE * self._line_height - self._scroll)

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        self._paint_hood(painter)
        glass = self._glass()
        painter.setClipRect(glass)
        if self._message:
            self._paint_message(painter, glass)
        else:
            self._paint_script(painter)
            self._paint_fades(painter, glass)
            self._paint_markers(painter, glass)
        self._paint_reflection(painter, glass)

    def _paint_hood(self, painter: QPainter) -> None:
        frame = QRectF(self.rect())
        metal = QLinearGradient(frame.topLeft(), frame.bottomLeft())
        metal.setColorAt(0, QColor("#3a3e44"))
        metal.setColorAt(0.06, QColor("#26292d"))
        metal.setColorAt(1, QColor("#1a1c1f"))
        painter.setBrush(metal)
        painter.drawRoundedRect(frame, 10, 10)
        painter.setBrush(QColor("#000000"))
        painter.drawRect(self._glass())
        lamp = QPointF(frame.center().x(), BEZEL / 2)
        if self._live:
            painter.setBrush(QColor(229, 56, 45, 70))
            painter.drawEllipse(lamp, 16, 7)
        painter.setBrush(QColor(theme.RECORD if self._live else "#4a2623"))
        painter.drawEllipse(lamp, 4, 4)

    def _paint_script(self, painter: QPainter) -> None:
        painter.setFont(self._font)
        origin = self._text_origin()
        baseline = (self._line_height + QFontMetricsF(self._font).capHeight()) / 2
        first = max(0, bisect_right(self._line_tops, -origin.y() - self._line_height))
        for index in range(self._line_starts[first] if first < len(self._line_starts) else 0, len(self._words)):
            word = self._words[index]
            y = origin.y() + self._line_tops[word.line]
            if y > self.height():
                break
            painter.setPen(READ if index < self._position else UNREAD)
            painter.drawText(QPointF(origin.x() + word.x, y + baseline), word.text)
        painter.setPen(Qt.PenStyle.NoPen)

    def _paint_fades(self, painter: QPainter, glass: QRectF) -> None:
        """Text leaves and enters softly at the edges of the glass."""
        depth = self._line_height * 0.6
        for edge, inward in ((glass.top(), depth), (glass.bottom(), -depth)):
            fade = QLinearGradient(0, edge, 0, edge + inward)
            fade.setColorAt(0, QColor(0, 0, 0, 255))
            fade.setColorAt(1, QColor(0, 0, 0, 0))
            painter.fillRect(QRectF(glass.x(), min(edge, edge + inward), glass.width(), depth), fade)

    def _paint_markers(self, painter: QPainter, glass: QRectF) -> None:
        """Arrows on both sides point at the line to read."""
        y = glass.y() + (READING_LINE + 0.5) * self._line_height
        painter.setBrush(UNREAD)
        for edge, direction in ((glass.left(), 1), (glass.right(), -1)):
            tip = QPointF(edge + direction * 28, y)
            back = edge + direction * 12
            painter.drawPolygon(QPolygonF([tip, QPointF(back, y - 11), QPointF(back, y + 11)]))

    def _paint_message(self, painter: QPainter, glass: QRectF) -> None:
        font = QFont(self._font)
        font.setPixelSize(round(glass.height() * 0.6))
        painter.setFont(font)
        painter.setPen(UNREAD)
        painter.drawText(glass, Qt.AlignmentFlag.AlignCenter, self._message)
        painter.setPen(Qt.PenStyle.NoPen)

    def _paint_reflection(self, painter: QPainter, glass: QRectF) -> None:
        """A faint diagonal sheen, as on the angled beam-splitter glass."""
        slant, width = glass.height() * 0.5, glass.width() * 0.2
        left = glass.left() + glass.width() * 0.68
        sheen = QLinearGradient(glass.topLeft(), glass.bottomLeft())
        sheen.setColorAt(0, QColor(255, 255, 255, 16))
        sheen.setColorAt(1, QColor(255, 255, 255, 3))
        painter.setBrush(sheen)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(left, glass.top()),
                    QPointF(left + width, glass.top()),
                    QPointF(left + width - slant, glass.bottom()),
                    QPointF(left - slant, glass.bottom()),
                ]
            )
        )
