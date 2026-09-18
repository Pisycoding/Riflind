"""
workers/conversion_worker.py

Фоновый поток (QThread), который прогоняет весь пайплайн конвертации:

    фото/скан -> (опционально OpenCV) -> OMR-движок -> MusicXML -> MIDI

Вынесено в отдельный поток, потому что каждый шаг (особенно OMR на CPU)
может занимать от нескольких секунд до нескольких минут — выполнение
в главном потоке GUI привело бы к полному "зависанию" интерфейса
(Qt не может обрабатывать события отрисовки/кликов, пока главный поток
занят).

Зависимости:
    pip install PyQt6
    (или PySide6 — см. примечание в конце файла)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from core.image_processing.music_region import clean_music_region
from core.image_processing.pdf_pages import PDFPageError, render_pdf_pages
from core.image_processing.preprocessor import (
    ImagePreprocessingError,
    PreprocessConfig,
    SheetMusicPreprocessor,
)
from core.midi.midi_exporter import ExportOptions, MidiExporter, MidiExportError
from core.midi.score_merger import ScoreMergeError, merge_scores
from core.midi.score_quality import (
    repair_obvious_omr_errors,
    review_warnings,
)
from core.midi.musicxml_parser import (
    EmptyScoreError,
    MusicXMLParser,
    MusicXMLParsingError,
)
from core.omr.base_engine import (
    BaseOMREngine,
    OMRCancelledError,
    OMREngineError,
    OMREngineNotAvailableError,
    OMRRecognitionError,
)
from core.omr.audiveris_engine import AudiverisEngine

logger = logging.getLogger(__name__)


class ConversionStage(Enum):
    """Этапы пайплайна — используются для прогресс-бара в GUI."""

    PREPROCESSING = auto()
    OMR_RECOGNITION = auto()
    MIDI_EXPORT = auto()
    DONE = auto()


# Человекочитаемые подписи для прогресс-бара (можно локализовать отдельно)
STAGE_LABELS: dict[ConversionStage, str] = {
    ConversionStage.PREPROCESSING: "Обработка изображения...",
    ConversionStage.OMR_RECOGNITION: "Распознавание нот (OMR)...",
    ConversionStage.MIDI_EXPORT: "Экспорт в MIDI...",
    ConversionStage.DONE: "Готово",
}


@dataclass
class ConversionResult:
    """Итог успешной конвертации — то, что воркер отдаёт в GUI."""

    midi_path: Path
    musicxml_path: Path
    warnings: list[str]


class ConversionWorker(QThread):
    """Выполняет полный пайплайн конвертации в фоновом Qt-потоке.

    Сигналы:
        stage_changed(ConversionStage): испускается при переходе
            на новый этап пайплайна — использовать для обновления
            текста/прогресс-бара в UI.
        finished_ok(ConversionResult): пайплайн успешно завершён.
        failed(str): пайплайн упал с ошибкой; строка — сообщение,
            уже готовое для показа пользователю (без трейсбека).

    Пример использования в GUI:
        worker = ConversionWorker(image_path, omr_engine, output_dir)
        worker.stage_changed.connect(self.on_stage_changed)
        worker.finished_ok.connect(self.on_success)
        worker.failed.connect(self.on_error)
        worker.start()
    """

    stage_changed = pyqtSignal(ConversionStage)
    status_changed = pyqtSignal(str)
    finished_ok = pyqtSignal(ConversionResult)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()

    def __init__(
        self,
        image_path: str | Path,
        omr_engine: BaseOMREngine,
        output_dir: str | Path,
        preprocess_enabled: bool = False,
        page_numbers: list[int] | None = None,
        preprocess_config: PreprocessConfig | None = None,
        export_options: ExportOptions | None = None,
        clean_pdf_enabled: bool = True,
        instrument_profile: str | None = None,
        parent=None,
    ) -> None:
        """
        Args:
            image_path: Путь к исходному фото/скану нот.
            omr_engine: Реализация BaseOMREngine (OemerEngine или
                AudiverisEngine) — внедряется извне, воркер не знает,
                какой именно движок используется (Dependency Injection).
            output_dir: Директория для промежуточных и итоговых файлов.
            preprocess_enabled: Применить OpenCV перед распознаванием.
            page_numbers: Номера страниц PDF, начиная с 1.
            preprocess_config: Кастомные параметры OpenCV-обработки.
            export_options: Кастомные параметры MIDI-экспорта (темп и т.д.).
            clean_pdf_enabled: Автоматически убрать поля и заголовки PDF,
                если нотные станы обнаружены с достаточной уверенностью.
            instrument_profile: Ключ профиля диапазона для диагностических
                предупреждений (например, ``cello``); ``None`` — авто.
            parent: Родительский QObject (стандартный параметр Qt).
        """
        super().__init__(parent)
        self.image_path = Path(image_path)
        self.omr_engine = omr_engine
        self.output_dir = Path(output_dir)
        self.preprocess_enabled = preprocess_enabled
        self.page_numbers = page_numbers or [1]
        self.preprocess_config = preprocess_config
        self.export_options = export_options
        self.clean_pdf_enabled = clean_pdf_enabled
        self.instrument_profile = instrument_profile

    def cancel(self) -> None:
        """Просит поток остановиться и завершает активный OMR-процесс."""
        self.requestInterruption()
        self.omr_engine.cancel()

    def _ensure_not_cancelled(self) -> None:
        if self.isInterruptionRequested():
            raise OMRCancelledError("Распознавание отменено.")

    def run(self) -> None:
        """Точка входа потока. Вызывается автоматически через .start().

        Все исключения перехватываются здесь и превращаются в сигнал
        failed(str) — поток никогда не должен "тихо" падать, иначе
        GUI останется висеть в состоянии "обработка..." навсегда.
        """
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            self._ensure_not_cancelled()
            if self.image_path.suffix.lower() == ".pdf":
                result = self._run_pdf_conversion()
            else:
                omr_input_path = (
                    self._run_preprocessing() if self.preprocess_enabled else self.image_path
                )
                self._ensure_not_cancelled()
                musicxml_path = self._run_omr(omr_input_path)
                self._ensure_not_cancelled()
                result = self._run_midi_export(musicxml_path)
        except OMRCancelledError:
            logger.info("Конвертация отменена пользователем")
            self.cancelled.emit()
        except ConversionAbortedError as exc:
            # Пользовательская ошибка с уже понятным текстом — просто пробрасываем
            logger.warning("Конвертация прервана: %s", exc)
            self.failed.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 — последний рубеж защиты потока
            logger.exception("Неожиданная ошибка в ConversionWorker")
            self.failed.emit(
                f"Непредвиденная ошибка: {exc}. Подробности в логах приложения."
            )
        else:
            self.stage_changed.emit(ConversionStage.DONE)
            self.finished_ok.emit(result)

    # ------------------------------------------------------------------ #
    # Этапы пайплайна
    # ------------------------------------------------------------------ #

    def _run_preprocessing(
        self, source: Path | None = None, output_name: str = "preprocessed_input.png"
    ) -> Path:
        self.stage_changed.emit(ConversionStage.PREPROCESSING)

        preprocessor = SheetMusicPreprocessor(self.preprocess_config)
        # Имя намеренно ASCII-only и без пробелов, а не производное от
        # имени исходного файла: имя вроде "Снимок экрана ....png"
        # (кириллица — обычное дело для скриншотов на Windows) может
        # вызвать проблемы уже не в нашем коде, а внутри самой утилиты
        # oemer, если она сама использует cv2.imread на этот путь.
        preprocessed_path = self.output_dir / output_name

        try:
            preprocessor.process_and_save(source or self.image_path, preprocessed_path)
        except ImagePreprocessingError as exc:
            raise ConversionAbortedError(
                f"Не удалось обработать изображение: {exc}"
            ) from exc
        except OSError as exc:
            raise ConversionAbortedError(
                f"Не удалось сохранить обработанное изображение: {exc}"
            ) from exc

        return preprocessed_path

    def _run_pdf_conversion(self) -> ConversionResult:
        if isinstance(self.omr_engine, AudiverisEngine):
            self.stage_changed.emit(ConversionStage.OMR_RECOGNITION)
            self.status_changed.emit(
                f"Audiveris обрабатывает страницы PDF: {', '.join(map(str, self.page_numbers))}"
            )
            try:
                result = self.omr_engine.recognize_pdf(
                    self.image_path, self.output_dir / "omr", self.page_numbers
                )
            except OMRCancelledError:
                raise
            except OMREngineError as exc:
                raise ConversionAbortedError(
                    f"Не удалось распознать PDF с помощью Audiveris: {exc}"
                ) from exc
            self._last_omr_warnings = result.warnings
            return self._run_midi_export(result.musicxml_path)

        self.stage_changed.emit(ConversionStage.PREPROCESSING)
        try:
            images = render_pdf_pages(
                self.image_path, self.page_numbers, self.output_dir / "pdf_pages"
            )
        except PDFPageError as exc:
            raise ConversionAbortedError(str(exc)) from exc

        parser = MusicXMLParser()
        scores = []
        warnings: list[str] = []
        for index, (number, image) in enumerate(zip(self.page_numbers, images), 1):
            self._ensure_not_cancelled()
            page_input = image
            if self.clean_pdf_enabled:
                self.stage_changed.emit(ConversionStage.PREPROCESSING)
                try:
                    cleanup = clean_music_region(
                        image,
                        self.output_dir / f"cleaned_page_{number:03d}.png",
                    )
                except ImagePreprocessingError as exc:
                    raise ConversionAbortedError(
                        f"Не удалось выделить нотную область страницы {number}: {exc}"
                    ) from exc
                page_input = cleanup.path
                if cleanup.cleaned:
                    logger.info(
                        "За пределами нотной области страницы %s удалены помехи %s; "
                        "систем: %s",
                        number,
                        cleanup.box,
                        cleanup.system_count,
                    )
            omr_input = (
                self._run_preprocessing(
                    page_input, f"preprocessed_page_{number:03d}.png"
                )
                if self.preprocess_enabled
                else page_input
            )
            musicxml_path = self._run_omr(
                omr_input,
                f"Распознавание страницы {number} ({index} из {len(images)})...",
            )
            warnings.extend(getattr(self, "_last_omr_warnings", []))
            try:
                scores.append(parser.load(musicxml_path))
            except MusicXMLParsingError as exc:
                raise ConversionAbortedError(
                    f"Не удалось прочитать распознавание страницы {number}: {exc}"
                ) from exc

        try:
            score = merge_scores(scores)
        except ScoreMergeError as exc:
            raise ConversionAbortedError(str(exc)) from exc

        repair_warnings = repair_obvious_omr_errors(score)
        quality_warnings = review_warnings(score, self.instrument_profile)
        warnings[:0] = [*repair_warnings, *quality_warnings]

        self.stage_changed.emit(ConversionStage.MIDI_EXPORT)
        merged_xml = self.output_dir / f"{self.image_path.stem}.musicxml"
        midi_path = self.output_dir / f"{self.image_path.stem}.mid"
        try:
            saved_path = MidiExporter(self.export_options).export(score, midi_path)
            score.write("musicxml", fp=str(merged_xml), makeNotation=False)
        except Exception as exc:
            raise ConversionAbortedError(
                f"Не удалось сохранить результат PDF: {exc}"
            ) from exc
        return ConversionResult(saved_path, merged_xml, warnings)

    def _run_omr(self, preprocessed_path: Path, status: str | None = None) -> Path:
        self.stage_changed.emit(ConversionStage.OMR_RECOGNITION)
        if status:
            self.status_changed.emit(status)

        omr_output_dir = self.output_dir / "omr"
        try:
            result = self.omr_engine.recognize(preprocessed_path, omr_output_dir)
        except OMRCancelledError:
            raise
        except OMREngineNotAvailableError as exc:
            raise ConversionAbortedError(
                f"OMR-движок '{self.omr_engine.name}' недоступен: {exc}"
            ) from exc
        except OMRRecognitionError as exc:
            raise ConversionAbortedError(
                f"Не удалось распознать ноты: {exc}"
            ) from exc
        except OMREngineError as exc:  # прочие ошибки движка
            raise ConversionAbortedError(
                f"Ошибка OMR-движка '{self.omr_engine.name}': {exc}"
            ) from exc

        if result.warnings:
            logger.info(
                "OMR завершился с %d предупреждениями: %s",
                len(result.warnings),
                result.warnings,
            )

        self._last_omr_warnings = result.warnings
        return result.musicxml_path

    def _run_midi_export(self, musicxml_path: Path) -> ConversionResult:
        self.stage_changed.emit(ConversionStage.MIDI_EXPORT)

        parser = MusicXMLParser()
        try:
            score = parser.load(musicxml_path)
        except EmptyScoreError as exc:
            raise ConversionAbortedError(
                "Ноты не были распознаны на изображении. "
                "Попробуйте более чёткое фото или другой OMR-движок."
            ) from exc
        except MusicXMLParsingError as exc:
            raise ConversionAbortedError(
                f"Ошибка чтения результата распознавания: {exc}"
            ) from exc

        exporter = MidiExporter(self.export_options)
        midi_path = self.output_dir / f"{self.image_path.stem}.mid"
        review_xml_path = self.output_dir / f"{self.image_path.stem}.musicxml"

        warnings = list(getattr(self, "_last_omr_warnings", []))
        repair_warnings = repair_obvious_omr_errors(score)
        quality_warnings = review_warnings(score, self.instrument_profile)
        warnings[:0] = [*repair_warnings, *quality_warnings]

        try:
            saved_path = exporter.export(score, midi_path)
            score.write("musicxml", fp=str(review_xml_path), makeNotation=False)
        except (MidiExportError, OSError) as exc:
            raise ConversionAbortedError(
                f"Не удалось сохранить исправленный результат: {exc}"
            ) from exc

        return ConversionResult(
            midi_path=saved_path,
            musicxml_path=review_xml_path,
            warnings=warnings,
        )


class ConversionAbortedError(Exception):
    """Внутреннее исключение с уже готовым для показа пользователю текстом.

    Используется, чтобы отличить "ожидаемые" ошибки пайплайна
    (плохой скан, движок не установлен и т.п.) от неожиданных багов —
    первые показываем пользователю как есть, вторые логируем с трейсбеком.
    """


# ---------------------------------------------------------------------- #
# Примечание для PySide6
# ---------------------------------------------------------------------- #
# Если проект использует PySide6 вместо PyQt6, нужно заменить:
#   from PyQt6.QtCore import QThread, pyqtSignal
# на:
#   from PySide6.QtCore import QThread, Signal as pyqtSignal
# Остальной код (QThread, run(), .emit()) работает идентично в обеих
# биндингах — API Qt Core совместим между PyQt6 и PySide6.
