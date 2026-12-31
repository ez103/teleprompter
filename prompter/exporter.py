"""Run an ffmpeg export in the background."""

from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe
from PySide6.QtCore import QObject, QProcess, Signal

from .media import Edit, export_arguments, parse_progress


class Exporter(QObject):
    progress = Signal(int)  # percent
    finished = Signal(str)  # path of the exported video
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read_progress)
        self._process.finished.connect(self._finish)
        self._cancelled = False

    def start(self, source: str, destination: str, edit: Edit) -> None:
        self._cancelled = False
        self._duration = edit.duration
        self._destination = Path(destination)
        # Rendered beside the destination, which is only replaced once complete.
        self._partial = self._destination.with_stem(self._destination.stem + ".partial")
        self._process.start(get_ffmpeg_exe(), export_arguments(source, str(self._partial), edit))

    def cancel(self) -> None:
        self._cancelled = True
        self._process.kill()
        self._process.waitForFinished()

    def _read_progress(self) -> None:
        seconds = parse_progress(self._process.readAllStandardOutput().data().decode())
        if seconds is not None:
            self.progress.emit(min(100, int(100 * seconds / self._duration)))

    def _finish(self, exit_code: int) -> None:
        try:
            if exit_code == 0 and not self._cancelled:
                self._partial.replace(self._destination)
                self.finished.emit(str(self._destination))
                return
            self._partial.unlink(missing_ok=True)
        except OSError as error:
            self.failed.emit(str(error))
            return
        if not self._cancelled:
            message = self._process.readAllStandardError().data().decode(errors="replace").strip()
            self.failed.emit(message or "ffmpeg stopped unexpectedly.")
