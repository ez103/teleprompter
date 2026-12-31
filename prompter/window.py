"""The main window, moving between script, studio and review."""

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow, QStackedWidget

from .review_page import ReviewPage
from .script import Script
from .script_page import ScriptPage
from .studio_page import StudioPage


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(windowTitle="Teleprompter")
        self.setMinimumSize(1080, 700)
        self.script_page, self.studio, self.review = ScriptPage(), StudioPage(), ReviewPage()
        self._pages = QStackedWidget()
        for page in (self.script_page, self.studio, self.review):
            self._pages.addWidget(page)
        self.setCentralWidget(self._pages)

        self.script_page.ready.connect(self._show_studio)
        self.script_page.take_chosen.connect(self._show_review)
        self.studio.edit_requested.connect(self._show_script)
        self.studio.recorded.connect(self._show_review)
        self.review.retake_requested.connect(self._leave_review)
        QShortcut(QKeySequence("F11"), self, activated=self._toggle_full_screen)

    def _show_script(self) -> None:
        self.studio.close_devices()
        self._pages.setCurrentWidget(self.script_page)

    def _show_studio(self, script: Script | None = None) -> None:
        self._pages.setCurrentWidget(self.studio)
        self.studio.open(script)

    def _show_review(self, path: str) -> None:
        self.studio.close_devices()
        self._pages.setCurrentWidget(self.review)
        self.review.open(path)

    def _leave_review(self) -> None:
        """Record again, or choose a script first if a take was opened without one."""
        self._show_studio() if self.studio.has_script else self._show_script()

    def _toggle_full_screen(self) -> None:
        self.showMaximized() if self.isFullScreen() else self.showFullScreen()

    def closeEvent(self, event) -> None:
        self.studio.close_devices()
        self.review.close_media()
        event.accept()
