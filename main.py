import sys

from PySide6.QtWidgets import QApplication

from prompter import theme
from prompter.window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setOrganizationName("Teleprompter")
    app.setApplicationName("Teleprompter")
    theme.apply(app)
    window = MainWindow()
    window.showMaximized()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
