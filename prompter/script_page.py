"""First page: paste, type or open a script, or reopen an earlier take."""

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from .recorder import TAKE_FILTER, takes_folder
from .script import FILE_FILTER, Script, load_text
from .widgets import label


class ScriptPage(QWidget):
    ready = Signal(Script)
    take_chosen = Signal(str)  # path of an earlier take

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._settings = QSettings()
        self._editor = QPlainTextEdit(placeholderText="Paste your script here, drop a file on the window, or open one.")
        self._editor.setTabChangesFocus(True)
        self._summary = label(role="muted")
        self._start = QPushButton("Go to teleprompter", clicked=self._submit)
        self._start.setProperty("role", "primary")

        header = QHBoxLayout()
        header.addWidget(label("Script", "title"))
        header.addStretch()
        header.addWidget(QPushButton("Open a take…", clicked=self._browse_takes))
        header.addWidget(QPushButton("Open script…", clicked=self._browse))
        footer = QHBoxLayout()
        footer.addWidget(self._summary)
        footer.addStretch()
        footer.addWidget(self._start)

        column = QWidget(maximumWidth=860)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(24, 32, 24, 32)
        layout.setSpacing(16)
        layout.addLayout(header)
        layout.addWidget(self._editor)
        layout.addLayout(footer)
        QHBoxLayout(self).addWidget(column)

        self._editor.setAcceptDrops(False)  # let the page handle dropped files
        self.setAcceptDrops(True)
        self._editor.textChanged.connect(self._summarise)
        self._editor.setPlainText(self._settings.value("script", ""))
        self._summarise()

    def open_file(self, path: str) -> None:
        try:
            self._editor.setPlainText(load_text(path))
        except Exception as error:  # parsers raise many types; all mean "unreadable"
            QMessageBox.warning(self, "Couldn't open the script", str(error))

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.open_file(event.mimeData().urls()[0].toLocalFile())

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open script", filter=FILE_FILTER)
        if path:
            self.open_file(path)

    def _browse_takes(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open a take", str(takes_folder()), TAKE_FILTER)
        if path:
            self.take_chosen.emit(path)

    def _summarise(self) -> None:
        script = Script.parse(self._editor.toPlainText())
        minutes, seconds = divmod(round(script.estimated_seconds), 60)
        self._summary.setText(f"{script.word_count} words, about {minutes}:{seconds:02} at a steady pace")
        self._start.setEnabled(bool(script.spoken))

    def _submit(self) -> None:
        text = self._editor.toPlainText()
        self._settings.setValue("script", text)
        self.ready.emit(Script.parse(text))
