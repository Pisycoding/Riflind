"""
gui/widgets/drop_area.py

Виджет для загрузки изображения нот двумя способами:
    1. Drag-and-drop файла из проводника/finder.
    2. Клик по области -> стандартный диалог выбора файла.

Испускает сигнал file_selected(Path) при успешном выборе файла.
Валидация формата/размера — на уровне этого виджета, чтобы
не пускать в пайплайн заведомо неподходящие файлы (например, .txt
случайно перетащенный на область).
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDropEvent, QPixmap
from PyQt6.QtWidgets import QFileDialog, QLabel, QVBoxLayout, QWidget

from core.image_processing.pdf_pages import PDFPageError, get_pdf_page_count

SUPPORTED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif", ".pdf"}
MAX_FILE_SIZE_MB = 50


class DropArea(QWidget):
    """Область для drag-and-drop и ручного выбора изображения нот.

    Сигналы:
        file_selected(Path): испускается при успешном выборе валидного
            файла изображения — либо через drag-and-drop, либо через диалог.
        validation_failed(str): испускается, если пользователь попытался
            загрузить неподходящий файл — строка содержит причину отказа
            для показа в UI (например, в статус-баре или QMessageBox).
    """

    file_selected = pyqtSignal(Path)
    validation_failed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._current_path: Path | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self.preview_label = QLabel(
            "Перетащите фото или скан нот сюда\nили кликните, чтобы выбрать файл"
        )
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setWordWrap(True)
        self.preview_label.setMinimumSize(400, 165)
        self.preview_label.setObjectName("dropAreaLabel")
        self.preview_label.setStyleSheet(
            """
            QLabel#dropAreaLabel {
                background: #FFFFFF;
                border: 2px dashed #B6BDC9;
                border-radius: 14px;
                font-size: 14px;
                color: #667085;
                padding: 20px;
            }
            """
        )

        layout.addWidget(self.preview_label)
        self.setLayout(layout)

    # ------------------------------------------------------------------ #
    # Обработка кликов (альтернатива drag-and-drop)
    # ------------------------------------------------------------------ #

    def mousePressEvent(self, event) -> None:  # noqa: N802 — Qt-конвенция именования
        if event.button() == Qt.MouseButton.LeftButton:
            self._open_file_dialog()
        super().mousePressEvent(event)

    def _open_file_dialog(self) -> None:
        extensions_filter = " ".join(f"*{ext}" for ext in SUPPORTED_EXTENSIONS)
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выберите фото или скан нот",
            "",
            f"Изображения ({extensions_filter})",
        )
        if file_path:
            self._try_accept_file(Path(file_path))

    # ------------------------------------------------------------------ #
    # Drag-and-drop события Qt
    # ------------------------------------------------------------------ #

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.preview_label.setStyleSheet(
                self.preview_label.styleSheet().replace("#B6BDC9", "#5B5CE2")
            )
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.preview_label.setStyleSheet(
            self.preview_label.styleSheet().replace("#5B5CE2", "#B6BDC9")
        )
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self.preview_label.setStyleSheet(
            self.preview_label.styleSheet().replace("#5B5CE2", "#B6BDC9")
        )

        urls = event.mimeData().urls()
        if not urls:
            event.ignore()
            return

        # Берём только первый файл — приложение обрабатывает по одному
        # изображению за раз (мульти-страничные партитуры — отдельная фича)
        local_path = Path(urls[0].toLocalFile())
        event.acceptProposedAction()
        self._try_accept_file(local_path)

    # ------------------------------------------------------------------ #
    # Валидация и приём файла
    # ------------------------------------------------------------------ #

    def _try_accept_file(self, path: Path) -> None:
        """Валидирует путь и, если всё ок, испускает file_selected.

        Не бросает исключений наружу — все проблемы уходят в сигнал
        validation_failed, чтобы GUI не падал на невалидном вводе.
        """
        if not path.exists():
            self.validation_failed.emit(f"Файл не найден: {path}")
            return

        if not path.is_file():
            self.validation_failed.emit(f"{path} — это не файл (возможно, папка).")
            return

        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            self.validation_failed.emit(
                f"Неподдерживаемый формат '{path.suffix}'. "
                f"Поддерживаются: {supported}"
            )
            return

        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > MAX_FILE_SIZE_MB:
            self.validation_failed.emit(
                f"Файл слишком большой ({size_mb:.1f} МБ). "
                f"Максимум: {MAX_FILE_SIZE_MB} МБ."
            )
            return

        if not self._update_preview(path):
            return
        self._current_path = path
        self.file_selected.emit(path)

    def _update_preview(self, path: Path) -> bool:
        """Показывает миниатюру загруженного изображения вместо текста-подсказки."""
        if path.suffix.lower() == ".pdf":
            try:
                count = get_pdf_page_count(path)
            except PDFPageError as exc:
                self.validation_failed.emit(str(exc))
                return False
            self.preview_label.setPixmap(QPixmap())
            self.preview_label.setText(f"PDF: {path.name}\nСтраниц: {count}")
            return True

        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            # Файл прошёл валидацию по расширению, но Qt не смог его
            # декодировать как изображение (повреждённый файл) —
            # не превращаем это в краш, просто не показываем превью.
            self.validation_failed.emit(
                f"Не удалось прочитать изображение: {path.name}"
            )
            return False

        scaled = pixmap.scaled(
            self.preview_label.width() - 20,
            self.preview_label.height() - 20,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)
        return True

    def reset(self) -> None:
        """Сбрасывает виджет в исходное состояние (например, после конвертации)."""
        self._current_path = None
        self.preview_label.setPixmap(QPixmap())
        self.preview_label.setText(
            "Перетащите фото или скан нот сюда\nили кликните, чтобы выбрать файл"
        )

    @property
    def current_path(self) -> Path | None:
        return self._current_path
