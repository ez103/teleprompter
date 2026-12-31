import ctypes
import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from prompter import theme
from prompter.window import MainWindow

ICON = Path(__file__).parent / "prompter" / "assets" / "icon.ico"


def main() -> int:
    if sys.platform == "win32":  # otherwise the taskbar groups the app under Python, with its icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Teleprompter.App")
    app = QApplication(sys.argv)
    app.setOrganizationName("Teleprompter")
    app.setApplicationName("Teleprompter")
    app.setWindowIcon(QIcon(str(ICON)))
    theme.apply(app)
    window = MainWindow()
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
