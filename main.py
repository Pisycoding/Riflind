"""
main.py

Точка входа приложения Sheet2MIDI.

Запуск:
    python main.py
"""

from __future__ import annotations

import logging
import sys

from PyQt6.QtWidgets import QApplication

from gui.main_window import MainWindow


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> int:
    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName("Sheet2MIDI")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
