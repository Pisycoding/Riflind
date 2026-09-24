"""
gui/main_window.py

Главное окно приложения: связывает DropArea (загрузка фото) и
ConversionWorker (фоновая обработка), показывает прогресс и
итоговый результат.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from core.image_processing.pdf_pages import (
    PDFPageError,
    get_pdf_page_count,
    parse_page_selection,
)
from core.omr.base_engine import BaseOMREngine, OMREngineNotAvailableError
from core.omr.audiveris_engine import AudiverisEngine
from core.omr.oemer_engine import OemerEngine
from core.midi.midi_exporter import ExportOptions
from core.music_review import (
    ScoreEditorLaunchError,
    normalized_musicxml_target,
    open_for_review,
)
from gui.widgets.drop_area import DropArea
from workers.conversion_worker import (
    ConversionResult,
    ConversionStage,
    ConversionWorker,
    STAGE_LABELS,
)

logger = logging.getLogger(__name__)

# Примерный вес каждого этапа в общем прогресс-баре (в процентах).
# Подобрано эмпирически: OMR обычно самый долгий этап.
STAGE_PROGRESS: dict[ConversionStage, int] = {
    ConversionStage.PREPROCESSING: 20,
    ConversionStage.OMR_RECOGNITION: 70,
    ConversionStage.MIDI_EXPORT: 95,
    ConversionStage.DONE: 100,
}


class MainWindow(QMainWindow):
    """Главное окно приложения sheet2midi."""

    def __init__(self, omr_engine: BaseOMREngine | None = None) -> None:
        super().__init__()
        self.setWindowTitle("Sheet2MIDI — ноты в MIDI")
        self.resize(780, 820)
        self.setMinimumSize(680, 700)

        # Движок можно внедрить извне (для тестов/выбора в настройках);
        # по умолчанию используем OemerEngine.
        self._engine_override = omr_engine
        self.omr_engine: BaseOMREngine = omr_engine or OemerEngine()
        self.worker: ConversionWorker | None = None
        self._last_result: ConversionResult | None = None
        self._temp_dir: tempfile.TemporaryDirectory | None = None
        self._page_count: int | None = None

        self._build_ui()
        self._connect_signals()

    # ------------------------------------------------------------------ #
    # Построение интерфейса
    # ------------------------------------------------------------------ #

    def _build_ui(self) -> None:
        content = QWidget()
        content.setObjectName("central")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 26, 32, 28)
        layout.setSpacing(16)

        title = QLabel("Sheet2MIDI")
        title.setObjectName("title")
        layout.addWidget(title)
        subtitle = QLabel(
            "Превратите печатные ноты в MIDI, затем проверьте результат в MuseScore."
        )
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        source_heading = QLabel("1  Добавьте партитуру")
        source_heading.setObjectName("sectionTitle")
        layout.addWidget(source_heading)

        self.drop_area = DropArea()
        layout.addWidget(self.drop_area)

        settings_card = QFrame()
        settings_card.setObjectName("card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(20, 16, 20, 18)
        settings_layout.setSpacing(12)
        settings_heading = QLabel("2  Настройте распознавание")
        settings_heading.setObjectName("sectionTitle")
        settings_layout.addWidget(settings_heading)

        self.pdf_page_row = QWidget()
        pdf_page_layout = QHBoxLayout(self.pdf_page_row)
        pdf_page_layout.setContentsMargins(0, 0, 0, 0)
        self.pdf_page_label = QLabel("Страницы PDF (включительно):")
        pdf_page_layout.addWidget(self.pdf_page_label)
        self.pdf_pages_edit = QLineEdit("1")
        self.pdf_pages_edit.setPlaceholderText("Например: 3-4")
        pdf_page_layout.addWidget(self.pdf_pages_edit)
        self.pdf_page_row.setVisible(False)
        settings_layout.addWidget(self.pdf_page_row)

        self.advanced_toggle = QPushButton("Расширенные настройки ▸")
        self.advanced_toggle.setObjectName("advancedButton")
        self.advanced_toggle.setCheckable(True)
        settings_layout.addWidget(self.advanced_toggle)

        self.advanced_panel = QWidget()
        advanced_layout = QVBoxLayout(self.advanced_panel)
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(12)

        self.clean_pdf_checkbox = QCheckBox(
            "Автоматически убрать поля и заголовки PDF"
        )
        self.clean_pdf_checkbox.setChecked(True)
        self.clean_pdf_checkbox.setVisible(False)
        advanced_layout.addWidget(self.clean_pdf_checkbox)

        engine_row = QHBoxLayout()
        engine_row.addWidget(QLabel("Распознавание нот:"))
        self.engine_combo = QComboBox()
        if self._engine_override is None:
            self.engine_combo.addItem("oemer", "oemer")
            self.engine_combo.addItem("Audiveris (удобнее для PDF)", "audiveris")
        else:
            self.engine_combo.addItem(self._engine_override.name, "custom")
            self.engine_combo.setEnabled(False)
        engine_row.addWidget(self.engine_combo)
        advanced_layout.addLayout(engine_row)

        instrument_row = QHBoxLayout()
        instrument_row.addWidget(QLabel("Инструмент для проверки:"))
        self.instrument_combo = QComboBox()
        self.instrument_combo.addItem("Не указывать", None)
        self.instrument_combo.addItem("Виолончель", "cello")
        self.instrument_combo.addItem("Скрипка", "violin")
        self.instrument_combo.addItem("Флейта", "flute")
        self.instrument_combo.addItem("Фортепиано", "piano")
        instrument_row.addWidget(self.instrument_combo)
        advanced_layout.addLayout(instrument_row)

        self.preprocess_checkbox = QCheckBox(
            "Улучшить фото перед распознаванием (тени, шум, наклон)"
        )
        advanced_layout.addWidget(self.preprocess_checkbox)

        tempo_row = QHBoxLayout()
        tempo_row.addWidget(QLabel("Темп MIDI, если не распознан (BPM):"))
        self.tempo_spin = QSpinBox()
        self.tempo_spin.setRange(20, 300)
        self.tempo_spin.setValue(120)
        tempo_row.addWidget(self.tempo_spin)
        tempo_row.addStretch()
        advanced_layout.addLayout(tempo_row)
        self.advanced_panel.setVisible(False)
        settings_layout.addWidget(self.advanced_panel)
        layout.addWidget(settings_card)

        self.status_label = QLabel("Готов к работе. Загрузите изображение нот.")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        self.time_hint_label = QLabel(
            "⏱ Распознавание одной страницы может занять до 15 минут."
        )
        self.time_hint_label.setObjectName("timeHint")
        self.time_hint_label.setWordWrap(True)
        layout.addWidget(self.time_hint_label)

        self.convert_button = QPushButton("Конвертировать в MIDI")
        self.convert_button.setObjectName("primaryButton")
        self.convert_button.setMinimumHeight(46)
        self.convert_button.setEnabled(False)
        layout.addWidget(self.convert_button)

        self.cancel_button = QPushButton("Отменить обработку")
        self.cancel_button.setObjectName("cancelButton")
        self.cancel_button.setMinimumHeight(42)
        self.cancel_button.setVisible(False)
        layout.addWidget(self.cancel_button)

        self.result_card = QFrame()
        self.result_card.setObjectName("resultCard")
        result_layout = QVBoxLayout(self.result_card)
        result_layout.setContentsMargins(20, 16, 20, 18)
        result_layout.setSpacing(10)
        result_title = QLabel("3  Проверьте и сохраните результат")
        result_title.setObjectName("sectionTitle")
        result_layout.addWidget(result_title)
        self.review_summary = QTextBrowser()
        self.review_summary.setObjectName("reviewSummary")
        self.review_summary.setMinimumHeight(92)
        self.review_summary.setMaximumHeight(138)
        result_layout.addWidget(self.review_summary)

        self.open_musicxml_button = QPushButton("Сохранить и открыть в MuseScore")
        self.open_musicxml_button.setObjectName("reviewButton")
        self.open_musicxml_button.setMinimumHeight(42)
        self.open_musicxml_button.setEnabled(False)
        result_layout.addWidget(self.open_musicxml_button)

        result_buttons = QHBoxLayout()
        self.save_button = QPushButton("Сохранить MIDI...")
        self.save_button.setEnabled(False)
        result_buttons.addWidget(self.save_button)
        self.save_musicxml_button = QPushButton("Сохранить MusicXML...")
        self.save_musicxml_button.setEnabled(False)
        result_buttons.addWidget(self.save_musicxml_button)
        result_layout.addLayout(result_buttons)
        self.result_card.setVisible(False)
        layout.addWidget(self.result_card)
        layout.addStretch()

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll_area.setWidget(content)
        self.setCentralWidget(self._scroll_area)
        base_style = """
            QWidget#central {
                background: #F5F7FB; color: #172033; font-weight: 400;
            }
            QWidget#central QLabel { color: #172033; }
            QScrollArea { background: #F5F7FB; border: none; }
            QLabel#title { font-size: 30px; font-weight: 700; color: #111827; }
            QLabel#subtitle { font-size: 14px; color: #667085; }
            QLabel#sectionTitle { font-size: 16px; font-weight: 650; color: #172033; }
            QLabel#status {
                background: #EEF2FF; color: #3446A8; border-radius: 10px;
                padding: 11px 14px;
            }
            QLabel#timeHint {
                background: #FFF7ED; color: #9A4C13;
                border: 1px solid #FED7AA; border-radius: 9px;
                padding: 9px 12px;
            }
            QFrame#card, QFrame#resultCard {
                background: white; border: 1px solid #E4E7EC; border-radius: 14px;
            }
            QFrame#resultCard { border-color: #B7E4C7; }
            QTextBrowser#reviewSummary {
                background: transparent; border: none; color: #344054;
                padding: 0px;
            }
            QLineEdit, QComboBox, QSpinBox {
                background: white; color: #172033;
                selection-background-color: #5B5CE2; selection-color: white;
                border: 1px solid #D0D5DD; border-radius: 7px;
                padding: 6px 9px; min-height: 24px;
            }
            QComboBox QAbstractItemView {
                background: white; color: #172033;
                selection-background-color: #EEF2FF;
                selection-color: #3446A8;
                border: 1px solid #D0D5DD;
            }
            QCheckBox { color: #172033; }
            QPushButton {
                background: white; color: #172033;
                border: 1px solid #C9CED8; border-radius: 9px;
                padding: 9px 14px; font-weight: 600;
            }
            QPushButton:hover { background: #F4F6FA; }
            QPushButton:disabled { color: #98A2B3; background: #F2F4F7; }
            QPushButton#advancedButton {
                background: transparent; color: #3446A8; border: none;
                border-radius: 0px; padding: 4px 0px; text-align: left;
            }
            QPushButton#advancedButton:hover { color: #1F2D7A; }
            QPushButton#advancedButton:disabled {
                background: transparent; color: #98A2B3;
            }
            QPushButton#primaryButton {
                background: #5B5CE2; color: white; border: none; font-size: 15px;
            }
            QPushButton#primaryButton:hover { background: #4B4CCB; }
            QPushButton#cancelButton {
                background: #E85D75; color: white; border: none;
                font-size: 14px;
            }
            QPushButton#cancelButton:hover { background: #D94B65; }
            QPushButton#cancelButton:disabled { background: #F3A6B3; color: white; }
            QPushButton#reviewButton { background: #172033; color: white; border: none; }
            QPushButton#reviewButton:hover { background: #28354D; }
            QProgressBar {
                border: none; border-radius: 5px; background: #E4E7EC;
                color: #172033;
                text-align: center; min-height: 10px;
            }
            QProgressBar::chunk { background: #5B5CE2; border-radius: 5px; }
            QMessageBox { background: #F5F7FB; }
            QMessageBox QLabel { color: #172033; }
            """
        asset_dir = Path(__file__).with_name("assets").as_posix()
        arrow_style = """
            QCheckBox::indicator {
                width: 16px; height: 16px; background: white;
                border: 1px solid #B6BDC9; border-radius: 3px;
            }
            QCheckBox::indicator:checked {
                background: #5B5CE2; border-color: #5B5CE2;
                image: url(%s);
            }
            QComboBox::drop-down {
                subcontrol-origin: padding; subcontrol-position: top right;
                width: 32px; border: none;
            }
            QComboBox::down-arrow {
                image: url(%s); width: 12px; height: 8px;
            }
            QSpinBox::up-button, QSpinBox::down-button {
                subcontrol-origin: border; width: 25px;
                background: #F4F3FF; border-left: 1px solid #D0D5DD;
            }
            QSpinBox::up-button {
                subcontrol-position: top right; border-top-right-radius: 7px;
            }
            QSpinBox::down-button {
                subcontrol-position: bottom right; border-bottom-right-radius: 7px;
            }
            QSpinBox::up-arrow {
                image: url(%s); width: 10px; height: 7px;
            }
            QSpinBox::down-arrow {
                image: url(%s); width: 10px; height: 7px;
            }
            """ % (
            f"{asset_dir}/checkmark.svg",
            f"{asset_dir}/chevron_down.svg",
            f"{asset_dir}/chevron_up.svg",
            f"{asset_dir}/chevron_down.svg",
        )
        self.setStyleSheet(base_style + arrow_style)

    def _connect_signals(self) -> None:
        self.drop_area.file_selected.connect(self._on_file_selected)
        self.drop_area.validation_failed.connect(self._on_validation_failed)
        self.convert_button.clicked.connect(self._on_convert_clicked)
        self.cancel_button.clicked.connect(self._on_cancel_clicked)
        self.save_button.clicked.connect(self._on_save_clicked)
        self.save_musicxml_button.clicked.connect(self._on_save_musicxml_clicked)
        self.open_musicxml_button.clicked.connect(self._on_open_musicxml_clicked)
        self.engine_combo.currentIndexChanged.connect(self._on_engine_changed)
        self.advanced_toggle.toggled.connect(self._on_advanced_toggled)

    def _on_advanced_toggled(self, expanded: bool) -> None:
        self.advanced_panel.setVisible(expanded)
        marker = "▾" if expanded else "▸"
        self.advanced_toggle.setText(f"Расширенные настройки {marker}")

    # ------------------------------------------------------------------ #
    # Обработчики событий DropArea
    # ------------------------------------------------------------------ #

    def _on_file_selected(self, path: Path) -> None:
        self.status_label.setText(f"Выбран файл: {path.name}")
        is_pdf = path.suffix.lower() == ".pdf"
        self._page_count = get_pdf_page_count(path) if is_pdf else None
        if self._page_count is not None:
            self.pdf_page_label.setText(
                f"Страницы PDF (1–{self._page_count}, включительно):"
            )
            self.pdf_pages_edit.setText("1")
        self.pdf_page_row.setVisible(is_pdf)
        self.clean_pdf_checkbox.setVisible(is_pdf)
        if is_pdf and self._engine_override is None:
            try:
                AudiverisEngine().check_availability()
            except OMREngineNotAvailableError:
                self.engine_combo.setCurrentIndex(0)
            else:
                self.engine_combo.setCurrentIndex(1)
        self._on_engine_changed()
        self.convert_button.setEnabled(True)
        self.save_button.setEnabled(False)
        self.save_musicxml_button.setEnabled(False)
        self.open_musicxml_button.setEnabled(False)
        self.result_card.setVisible(False)
        self._last_result = None

    def _on_validation_failed(self, reason: str) -> None:
        QMessageBox.warning(self, "Некорректный файл", reason)

    def _on_engine_changed(self) -> None:
        is_pdf = self._page_count is not None
        uses_pdf_directly = is_pdf and self.engine_combo.currentData() == "audiveris"
        self.preprocess_checkbox.setEnabled(
            not uses_pdf_directly and not (self.worker and self.worker.isRunning())
        )
        self.clean_pdf_checkbox.setEnabled(
            is_pdf
            and not uses_pdf_directly
            and not (self.worker and self.worker.isRunning())
        )

    # ------------------------------------------------------------------ #
    # Запуск конвертации
    # ------------------------------------------------------------------ #

    def _on_convert_clicked(self) -> None:
        image_path = self.drop_area.current_path
        if image_path is None:
            # Защита от гонки состояний — кнопка не должна быть активна
            # без выбранного файла, но проверяем явно на всякий случай.
            QMessageBox.warning(self, "Ошибка", "Сначала выберите файл изображения.")
            return

        page_numbers = None
        if self._page_count is not None:
            try:
                page_numbers = parse_page_selection(
                    self.pdf_pages_edit.text(), self._page_count
                )
            except PDFPageError as exc:
                QMessageBox.warning(self, "Страницы PDF", str(exc))
                return

        # Проверяем доступность движка ДО запуска потока — так пользователь
        # сразу получит понятную инструкцию по установке, а не через
        # 10 секунд ожидания в потоке.
        try:
            fallback_message = self._select_available_engine()
        except OMREngineNotAvailableError as exc:
            QMessageBox.critical(self, "OMR-движок недоступен", str(exc))
            return
        if fallback_message:
            QMessageBox.information(
                self,
                "Используем oemer",
                fallback_message,
            )

        self._last_result = None
        self._set_ui_busy(True)
        self._cleanup_temp_dir()
        self._temp_dir = tempfile.TemporaryDirectory(prefix="sheet2midi_")
        work_dir = Path(self._temp_dir.name)
        self.worker = ConversionWorker(
            image_path=image_path,
            omr_engine=self.omr_engine,
            output_dir=work_dir,
            preprocess_enabled=self.preprocess_checkbox.isChecked(),
            page_numbers=page_numbers,
            export_options=ExportOptions(default_tempo_bpm=self.tempo_spin.value()),
            clean_pdf_enabled=self.clean_pdf_checkbox.isChecked(),
            instrument_profile=self.instrument_combo.currentData(),
        )
        self.worker.stage_changed.connect(self._on_stage_changed)
        self.worker.status_changed.connect(self.status_label.setText)
        self.worker.finished_ok.connect(self._on_conversion_success)
        self.worker.failed.connect(self._on_conversion_failed)
        self.worker.cancelled.connect(self._on_conversion_cancelled)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _select_available_engine(self) -> str | None:
        """Select the requested engine, falling back from Audiveris to oemer."""
        if self._engine_override is not None:
            self.omr_engine.check_availability()
            return None

        without_deskew = self.preprocess_checkbox.isChecked()
        if self.engine_combo.currentData() != "audiveris":
            self.omr_engine = OemerEngine(without_deskew=without_deskew)
            self.omr_engine.check_availability()
            return None

        audiveris = AudiverisEngine()
        try:
            audiveris.check_availability()
        except OMREngineNotAvailableError as audiveris_error:
            fallback = OemerEngine(without_deskew=without_deskew)
            try:
                fallback.check_availability()
            except OMREngineNotAvailableError as oemer_error:
                raise OMREngineNotAvailableError(
                    "Не найдены ни Audiveris, ни oemer.\n\n"
                    f"Audiveris: {audiveris_error}\n\n"
                    f"oemer: {oemer_error}"
                ) from oemer_error
            self.omr_engine = fallback
            oemer_index = self.engine_combo.findData("oemer")
            if oemer_index >= 0:
                self.engine_combo.setCurrentIndex(oemer_index)
            return (
                "Audiveris не установлен, поэтому эта конвертация будет "
                "выполнена доступным движком oemer. Устанавливать Audiveris "
                "для продолжения не требуется."
            )

        self.omr_engine = audiveris
        return None

    def _set_ui_busy(self, busy: bool) -> None:
        self.convert_button.setEnabled(not busy)
        self.convert_button.setVisible(not busy)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy)
        self.cancel_button.setText("Отменить обработку")
        self.drop_area.setEnabled(not busy)
        self.advanced_toggle.setEnabled(not busy)
        self.preprocess_checkbox.setEnabled(not busy)
        self.pdf_pages_edit.setEnabled(not busy)
        self.tempo_spin.setEnabled(not busy)
        self.instrument_combo.setEnabled(not busy)
        if self._engine_override is None:
            self.engine_combo.setEnabled(not busy)
        self._on_engine_changed()
        self.save_button.setEnabled(not busy and self._last_result is not None)
        self.save_musicxml_button.setEnabled(
            not busy and self._last_result is not None
        )
        self.open_musicxml_button.setEnabled(
            not busy and self._last_result is not None
        )
        self.progress_bar.setVisible(busy)
        if busy:
            self.progress_bar.setValue(0)

    def _on_cancel_clicked(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            return
        self.cancel_button.setEnabled(False)
        self.cancel_button.setText("Отменяем...")
        self.status_label.setText("Останавливаем распознавание...")
        self.worker.cancel()

    # ------------------------------------------------------------------ #
    # Обработчики сигналов ConversionWorker
    # ------------------------------------------------------------------ #

    def _on_stage_changed(self, stage: ConversionStage) -> None:
        self.status_label.setText(STAGE_LABELS[stage])
        self.progress_bar.setValue(STAGE_PROGRESS.get(stage, 0))

    def _on_conversion_success(self, result: ConversionResult) -> None:
        self._last_result = result
        self._set_ui_busy(False)
        self.save_button.setEnabled(True)
        self.save_musicxml_button.setEnabled(True)
        self.open_musicxml_button.setEnabled(True)

        message = "MIDI создан. Перед передачей обязательно сравните ноты с оригиналом."
        if result.warnings:
            message += f"\n\nНужно проверить ({len(result.warnings)}):\n"
            message += "\n".join(f"• {w}" for w in result.warnings[:5])
            if len(result.warnings) > 5:
                message += f"\n• И ещё {len(result.warnings) - 5} предупреждений."
        else:
            message += (
                "\n\nАвтоматические проверки не нашли явных проблем, "
                "но OMR всё равно может ошибаться в нотах и знаках."
            )
        self.review_summary.setPlainText(message)
        self.result_card.setVisible(True)
        self.status_label.setText("Конвертация завершена — перейдите к проверке нот.")
        QTimer.singleShot(
            0, lambda: self._scroll_area.ensureWidgetVisible(self.result_card, 0, 24)
        )

    def _on_conversion_failed(self, error_message: str) -> None:
        self._set_ui_busy(False)
        self.result_card.setVisible(False)
        self.status_label.setText("Ошибка конвертации.")
        QMessageBox.critical(self, "Ошибка конвертации", error_message)

    def _on_conversion_cancelled(self) -> None:
        self._set_ui_busy(False)
        self.result_card.setVisible(False)
        self.status_label.setText("Обработка отменена. Можно выбрать другой файл.")

    def _on_worker_finished(self) -> None:
        if self._last_result is None:
            self._cleanup_temp_dir()
        self._on_engine_changed()

    def _cleanup_temp_dir(self) -> None:
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    # ------------------------------------------------------------------ #
    # Сохранение результата
    # ------------------------------------------------------------------ #

    def _on_save_clicked(self) -> None:
        if self._last_result is None:
            return

        default_name = self._last_result.midi_path.name
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить MIDI файл",
            default_name,
            "MIDI файлы (*.mid *.midi *.smf)",
        )
        if not target_path:
            return

        try:
            target = Path(target_path)
            target.write_bytes(self._last_result.midi_path.read_bytes())
        except OSError as exc:
            QMessageBox.critical(
                self, "Ошибка сохранения", f"Не удалось сохранить файл: {exc}"
            )
            return

        self.status_label.setText(f"Сохранено: {target.name}")

    def _on_save_musicxml_clicked(self) -> None:
        target = self._save_musicxml("Сохранить ноты для исправления")
        if target is not None:
            self.status_label.setText(f"Ноты сохранены: {target.name}")

    def _save_musicxml(self, title: str) -> Path | None:
        if self._last_result is None:
            return None
        source = self._last_result.musicxml_path
        suffix = source.suffix.lower()
        file_filter = (
            "Сжатый MusicXML (*.mxl)"
            if suffix == ".mxl"
            else "MusicXML (*.musicxml)"
        )
        target_path, _ = QFileDialog.getSaveFileName(
            self,
            title,
            source.name,
            file_filter,
        )
        if not target_path:
            return None
        target = normalized_musicxml_target(source, Path(target_path))
        try:
            target.write_bytes(source.read_bytes())
        except OSError as exc:
            QMessageBox.critical(
                self, "Ошибка сохранения", f"Не удалось сохранить файл: {exc}"
            )
            return None
        return target

    def _on_open_musicxml_clicked(self) -> None:
        target = self._save_musicxml("Сохранить копию перед проверкой")
        if target is None:
            return
        try:
            editor_name = open_for_review(target)
        except ScoreEditorLaunchError as exc:
            QMessageBox.warning(self, "Не удалось открыть редактор", str(exc))
            self.status_label.setText(f"Ноты сохранены: {target.name}")
            return
        self.status_label.setText(
            f"Файл {target.name} открыт: {editor_name}. Сверьте ноты с оригиналом, "
            "сохраните правки в MuseScore (Ctrl+S). Чтобы получить MIDI с правками, "
            "экспортируйте его отдельно в MuseScore."
        )

    # ------------------------------------------------------------------ #
    # Корректное завершение приложения
    # ------------------------------------------------------------------ #

    def closeEvent(self, event) -> None:  # noqa: N802 — Qt-конвенция
        """Закрываем окно только после завершения фоновой обработки."""
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(
                self,
                "Конвертация выполняется",
                "Дождитесь завершения конвертации перед закрытием приложения.",
            )
            event.ignore()
            return
        self._cleanup_temp_dir()
        event.accept()
