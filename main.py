"""
main.py

Точка входа приложения Sheet2MIDI.

Запуск:
    python main.py
"""

from __future__ import annotations

import logging
import sys


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def main() -> int:
    # В собранном PyInstaller-приложении нет отдельного интерпретатора Python
    # и консольного файла ``oemer``. OemerEngine запускает второй экземпляр
    # приложения с этим служебным флагом.
    if len(sys.argv) > 1 and sys.argv[1] == "--oemer-cli":
        sys.argv = ["oemer", *sys.argv[2:]]
        from core.omr.oemer_cli import main as oemer_main

        result = oemer_main()
        return result if isinstance(result, int) else 0

    configure_logging()

    # Импортируем GUI только в обычном режиме. Служебному процессу oemer не
    # нужно загружать Qt, что ускоряет запуск и не создаёт лишнее окно.
    from PyQt6.QtWidgets import QApplication

    from gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Sheet2MIDI")
    app.setOrganizationName("Sheet2MIDI")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
