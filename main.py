import sys

from PySide6.QtWidgets import QApplication

from app.clock import begin_high_resolution
from app.ui.window import MainWindow


def main():
    begin_high_resolution()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
