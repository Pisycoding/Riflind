"""
core/midi/musicxml_parser.py

Загружает MusicXML (результат работы OMR-движка) и превращает его
в объект music21.stream.Score, попутно валидируя, что распознанные
данные вообще пригодны для дальнейшей конвертации в MIDI.

Зависимости:
    pip install music21
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from music21 import converter
from music21 import stream

# ВАЖНО: путь импорта MusicXMLImportException менялся между версиями
# music21. В версиях 10.x класс живёт в musicxml.xmlObjects; в некоторых
# более старых версиях он был доступен через musicxml.xmlToM21.
# Пробуем современный путь, с фолбэком на старый — так модуль переживёт
# и понижение версии music21 в чужом окружении.
try:
    from music21.musicxml.xmlObjects import MusicXMLImportException
except ImportError:  # pragma: no cover — совместимость со старыми music21
    from music21.musicxml.xmlToM21 import MusicXMLImportException

logger = logging.getLogger(__name__)


class MusicXMLParsingError(Exception):
    """Базовое исключение для ошибок парсинга MusicXML."""


class MusicXMLFileError(MusicXMLParsingError):
    """Файл не найден, повреждён или не является валидным MusicXML."""


class EmptyScoreError(MusicXMLParsingError):
    """Файл распарсился, но не содержит нот (OMR ничего не распознал)."""


@dataclass
class ScoreInfo:
    """Краткая сводка по распознанной партитуре — полезно показать
    пользователю в GUI перед экспортом в MIDI, чтобы он мог оценить
    качество распознавания на глаз.

    Attributes:
        num_parts: Количество партий/инструментов.
        num_measures: Количество тактов (берётся по первой партии).
        detected_tempo_bpm: Темп в BPM, если он указан явно в MusicXML;
            иначе None (тогда экспортёр применит дефолтное значение).
        detected_key: Тональность, если music21 смог её определить.
        duration_quarter_length: Длина партитуры в четвертных долях.
    """

    num_parts: int
    num_measures: int
    detected_tempo_bpm: float | None
    detected_key: str | None
    duration_quarter_length: float


class MusicXMLParser:
    """Обёртка над music21.converter для загрузки и валидации MusicXML."""

    def load(self, musicxml_path: str | Path) -> stream.Score:
        """Загружает MusicXML-файл в объект music21.stream.Score.

        Args:
            musicxml_path: Путь к .musicxml/.xml файлу (обычно — вывод
                core.omr.*_engine).

        Returns:
            Объект Score, готовый к дальнейшей обработке/экспорту.

        Raises:
            MusicXMLFileError: Файл не найден или не парсится как MusicXML.
            EmptyScoreError: Партитура пуста (нет нот) — типичный признак
                того, что OMR не смог ничего распознать на изображении.
        """
        path = Path(musicxml_path)
        if not path.exists():
            raise MusicXMLFileError(f"Файл не найден: {path}")

        try:
            score = converter.parse(str(path))
        except MusicXMLImportException as exc:
            raise MusicXMLFileError(
                f"music21 не смог разобрать MusicXML ({path}): {exc}"
            ) from exc
        except Exception as exc:  # music21 иногда кидает generic-исключения
            raise MusicXMLFileError(
                f"Неожиданная ошибка при разборе {path}: {exc}"
            ) from exc

        if not isinstance(score, stream.Score):
            # На случай, если converter вернул Part/Opus вместо Score —
            # приводим к единому типу, с которым работает остальной код.
            score = score.expandRepeats() if hasattr(score, "expandRepeats") else score

        self._validate_not_empty(score, path)
        return score

    def get_info(self, score: stream.Score) -> ScoreInfo:
        """Извлекает краткую сводку по партитуре для отображения в UI.

        Не бросает исключений — все поля best-effort, отсутствующие
        данные превращаются в None, а не в падение.
        """
        parts = score.parts
        num_parts = len(parts) if parts else 1

        try:
            num_measures = len(score.parts[0].getElementsByClass("Measure"))
        except (IndexError, AttributeError):
            num_measures = len(score.getElementsByClass("Measure"))

        tempo_bpm = self._extract_tempo(score)
        key_str = self._extract_key(score)

        return ScoreInfo(
            num_parts=num_parts,
            num_measures=num_measures,
            detected_tempo_bpm=tempo_bpm,
            detected_key=key_str,
            duration_quarter_length=float(score.duration.quarterLength),
        )

    # ------------------------------------------------------------------ #
    # Внутренние методы
    # ------------------------------------------------------------------ #

    def _validate_not_empty(self, score: stream.Score, source_path: Path) -> None:
        note_count = len(score.flatten().notes)
        if note_count == 0:
            raise EmptyScoreError(
                f"MusicXML из {source_path} не содержит нот. "
                "Скорее всего, OMR-движок не смог распознать нотный текст "
                "на изображении — попробуйте повторить с более чётким "
                "сканом или другим движком."
            )

    def _extract_tempo(self, score: stream.Score) -> float | None:
        try:
            tempos = score.flatten().getElementsByClass("MetronomeMark")
            if tempos:
                return float(tempos[0].getQuarterBPM())
        except Exception:  # noqa: BLE001 — best-effort извлечение метаданных
            logger.debug("Не удалось извлечь темп из партитуры", exc_info=True)
        return None

    def _extract_key(self, score: stream.Score) -> str | None:
        try:
            keys = score.flatten().getElementsByClass("KeySignature")
            if keys:
                return str(keys[0])
        except Exception:  # noqa: BLE001
            logger.debug("Не удалось извлечь тональность из партитуры", exc_info=True)
        return None
