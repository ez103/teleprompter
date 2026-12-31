"""Webcam and microphone capture."""

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, QUrl, Signal
from PySide6.QtMultimedia import (
    QAudioDevice,
    QAudioInput,
    QCamera,
    QCameraDevice,
    QCameraFormat,
    QMediaCaptureSession,
    QMediaFormat,
    QMediaRecorder,
    QVideoSink,
)

MIN_HEIGHT = 360
TAKE_FILTER = "Videos (*.mp4 *.mov *.mkv)"


def takes_folder() -> Path:
    videos = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MoviesLocation)
    return Path(videos) / "Teleprompter"


def best_formats(camera: QCameraDevice) -> list[QCameraFormat]:
    """The fastest format for each usable resolution, largest first."""
    best: dict[tuple[int, int], QCameraFormat] = {}
    for candidate in camera.videoFormats():
        size = candidate.resolution().toTuple()
        if size[1] >= MIN_HEIGHT and (size not in best or candidate.maxFrameRate() > best[size].maxFrameRate()):
            best[size] = candidate
    return [best[size] for size in sorted(best, key=lambda size: size[0] * size[1], reverse=True)]


class Recorder(QObject):
    """Shows the camera in `preview` and records takes to the takes folder."""

    elapsed = Signal("qlonglong")  # milliseconds
    finished = Signal(str)  # path of the take
    failed = Signal(str)

    def __init__(self, preview: QVideoSink, parent: QObject | None = None):
        super().__init__(parent)
        self.session = QMediaCaptureSession(self)
        self.session.setVideoSink(preview)
        self._audio_input = QAudioInput(self)
        self._camera: QCamera | None = None

        self._recorder = QMediaRecorder(self)
        media_format = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        media_format.setVideoCodec(QMediaFormat.VideoCodec.H264)
        media_format.setAudioCodec(QMediaFormat.AudioCodec.AAC)
        self._recorder.setMediaFormat(media_format)
        self._recorder.setQuality(QMediaRecorder.Quality.VeryHighQuality)
        self._recorder.durationChanged.connect(self.elapsed)
        self._recorder.recorderStateChanged.connect(self._on_state_changed)
        self._recorder.errorOccurred.connect(lambda _, message: self.failed.emit(message))
        self.session.setRecorder(self._recorder)

    @property
    def is_recording(self) -> bool:
        return self._recorder.recorderState() == QMediaRecorder.RecorderState.RecordingState

    def set_microphone(self, device: QAudioDevice) -> None:
        self._audio_input.setDevice(device)
        self.session.setAudioInput(self._audio_input)

    def set_camera(self, device: QCameraDevice, camera_format: QCameraFormat) -> None:
        self.release_camera()
        self._camera = QCamera(device, self)
        self._camera.setCameraFormat(camera_format)
        self._camera.errorOccurred.connect(lambda _, message: self.failed.emit(message))
        self.session.setCamera(self._camera)
        self._camera.start()

    def release_camera(self) -> None:
        if self._camera:
            self._camera.stop()
            self.session.setCamera(None)
            self._camera.deleteLater()
            self._camera = None

    def start(self) -> None:
        folder = takes_folder()
        folder.mkdir(parents=True, exist_ok=True)
        name = datetime.now().strftime("Take %Y-%m-%d %H.%M.%S.mp4")
        self._recorder.setOutputLocation(QUrl.fromLocalFile(str(folder / name)))
        self._recorder.record()

    def stop(self) -> None:
        self._recorder.stop()

    def _on_state_changed(self, state: QMediaRecorder.RecorderState) -> None:
        stopped = state == QMediaRecorder.RecorderState.StoppedState
        if stopped and self._recorder.error() == QMediaRecorder.Error.NoError:
            self.finished.emit(self._recorder.actualLocation().toLocalFile())
