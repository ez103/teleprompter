"""Offline streaming speech recognition, biased towards the script being read."""

import io
import json
import threading
from collections.abc import Callable
from pathlib import Path
from queue import SimpleQueue
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

import vosk
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
MODEL_DIR = Path.home() / ".cache" / "vosk"
SAMPLE_RATE = 16_000
CHUNK_BYTES = SAMPLE_RATE // 10 * 2  # 100 ms of 16-bit audio
PHRASE_LENGTH = 12  # words per phrase of the recogniser's script-specific language model


def load_model(on_download: Callable[[int], None] = lambda percent: None) -> vosk.Model:
    """Load the speech model, downloading it (40 MB) the first time."""
    path = MODEL_DIR / MODEL_NAME
    if not path.exists():
        archive = io.BytesIO()
        with urlopen(MODEL_URL, timeout=20) as response:
            size = int(response.headers["Content-Length"])
            while chunk := response.read(1 << 18):
                archive.write(chunk)
                on_download(100 * archive.tell() // size)
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        # Unpack beside the destination, so an interrupted install never looks complete.
        with TemporaryDirectory(dir=MODEL_DIR) as unpacked:
            ZipFile(archive).extractall(unpacked)
            (Path(unpacked) / MODEL_NAME).rename(path)
    return vosk.Model(str(path))


vosk.SetLogLevel(-1)


class Recognizer:
    """Turns 16 kHz mono PCM into words, expecting to hear `script_words`."""

    def __init__(self, model: vosk.Model, script_words: list[str]):
        known = [word for word in script_words if model.vosk_model_find_word(word) >= 0]
        phrases = [" ".join(known[i : i + PHRASE_LENGTH]) for i in range(0, len(known), PHRASE_LENGTH // 2)]
        self._recognizer = vosk.KaldiRecognizer(model, SAMPLE_RATE, json.dumps([*phrases, "[unk]"]))

    def accept(self, pcm: bytes) -> tuple[list[str], bool]:
        """Return the words of the current utterance and whether they are final."""
        final = bool(self._recognizer.AcceptWaveform(pcm))
        result = json.loads(self._recognizer.Result() if final else self._recognizer.PartialResult())
        return result.get("text" if final else "partial", "").split(), final

    def reset(self) -> None:
        self._recognizer.Reset()


class SpeechListener(QObject):
    """Streams a microphone through a `Recognizer` on a background thread."""

    heard = Signal(list, bool, int)  # words of the current utterance, is final, session
    status = Signal(str)  # download progress or an error, then "" when ready

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.session = 0  # results from an earlier session are stale
        self._inbox: SimpleQueue[bytes | list[str]] = SimpleQueue()  # audio, or a new script
        self._source: QAudioSource | None = None
        threading.Thread(target=self._run, daemon=True).start()

    def expect(self, script_words: list[str]) -> None:
        self._inbox.put(script_words)

    def listen_to(self, microphone: QAudioDevice) -> None:
        self.stop()
        audio_format = QAudioFormat()
        audio_format.setSampleRate(SAMPLE_RATE)
        audio_format.setChannelCount(1)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._source = QAudioSource(microphone, audio_format, self)
        if stream := self._source.start():
            stream.readyRead.connect(lambda: self._inbox.put(stream.readAll().data()))
        else:
            self.status.emit("The microphone could not be opened")

    def stop(self) -> None:
        if self._source:
            self._source.stop()
            self._source.deleteLater()
            self._source = None

    def restart(self) -> None:
        """Forget everything heard so far, because the reader has moved."""
        self.session += 1

    def _run(self) -> None:
        try:
            model = load_model(
                lambda percent: self.status.emit(f"Downloading voice model (first run only)… {percent}%")
            )
        except Exception as error:  # whatever failed, manual scrolling still works
            self.status.emit(f"Voice tracking unavailable, scroll with the mouse wheel ({error})")
            return
        recognizer, session, audio = None, self.session, b""
        while True:
            item = self._inbox.get()
            if isinstance(item, list):
                recognizer, audio = Recognizer(model, item), b""
                self.status.emit("")
                continue
            audio += item
            if recognizer is None or len(audio) < CHUNK_BYTES:
                continue
            if session != self.session:
                session = self.session
                recognizer.reset()
            words, final = recognizer.accept(audio)
            self.heard.emit(words, final, session)
            audio = b""
