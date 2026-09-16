"""
core/midi/midi_exporter.py

Экспортирует music21.stream.Score в .mid файл.

Зависимости:
    pip install music21
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from music21 import stream
from music21 import tempo as m21_tempo

logger = logging.getLogger(__name__)


class MidiExportError(Exception):
    """Ошибка при экспорте партитуры в MIDI."""


@dataclass(frozen=True)
class ExportOptions:
    """Настройки экспорта в MIDI.

    Attributes:
        default_tempo_bpm: Темп, применяемый, если в партитуре он
            не был распознан OMR-движком (частый случай — OMR обычно
            не читает текстовые пометки типа "Allegro").
        force_tempo: Если True — default_tempo_bpm применяется всегда,
            даже если в партитуре уже есть распознанный темп.
    """

    default_tempo_bpm: float = 120.0
    force_tempo: bool = False


class MidiExporter:
    """Экспортирует объект Score (из musicxml_parser) в файл .mid."""

    def __init__(self, options: ExportOptions | None = None) -> None:
        self.options = options or ExportOptions()

    def export(self, score: stream.Score, output_path: str | Path) -> Path:
        """Сохраняет партитуру в MIDI-файл.

        Args:
            score: Объект Score, полученный из MusicXMLParser.load().
            output_path: Путь для сохранения .mid файла.

        Returns:
            Path к сохранённому файлу.

        Raises:
            MidiExportError: Если music21 не смог выполнить экспорт
                (например, из-за повреждённой внутренней структуры
                партитуры после некорректного OMR-распознавания).
        """
        output_path = Path(output_path)
        if output_path.suffix.lower() not in {".mid", ".midi", ".smf"}:
            output_path = output_path.with_suffix(".mid")

        output_path.parent.mkdir(parents=True, exist_ok=True)

        self._ensure_tempo(score)

        try:
            score.write("midi", fp=str(output_path))
        except Exception as exc:  # music21 не документирует точные типы ошибок
            raise MidiExportError(
                f"Не удалось экспортировать в MIDI ({output_path}): {exc}"
            ) from exc

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise MidiExportError(
                f"music21 завершился без ошибки, но файл {output_path} "
                "не был создан или пуст."
            )

        logger.info("MIDI сохранён: %s", output_path)
        return output_path

    def _ensure_tempo(self, score: stream.Score) -> None:
        """Гарантирует, что в партитуре задан темп перед экспортом.

        OMR-движки почти никогда не распознают текстовые темповые
        пометки ("Allegro", "Andante"), поэтому без этого шага MIDI
        по умолчанию экспортируется с темпом 120 BPM от music21 —
        что часто и так ок, но мы делаем это явно и настраиваемо.
        """
        # recurse() returns the original elements with their actual parent
        # streams. flatten() returns derived elements: removing those can
        # leave the original tempo in place, so force_tempo would silently fail.
        existing_tempos = list(score.recurse().getElementsByClass(
            m21_tempo.MetronomeMark
        ))

        if existing_tempos and not self.options.force_tempo:
            logger.debug(
                "В партитуре уже есть темп (%s BPM), оставляю как есть.",
                existing_tempos[0].getQuarterBPM(),
            )
            return

        if existing_tempos and self.options.force_tempo:
            for t in existing_tempos:
                if t.activeSite is not None:
                    t.activeSite.remove(t)

        mark = m21_tempo.MetronomeMark(number=self.options.default_tempo_bpm)
        # A mark inside the first measure survives both MIDI and MusicXML
        # export. A mark directly on a Part can be dropped by the XML writer.
        first_part = score.parts[0] if score.parts else score
        measures = first_part.getElementsByClass(stream.Measure)
        target = measures.first() if measures else first_part
        target.insert(0, mark)
        logger.debug(
            "Темп не был распознан, применён дефолт: %s BPM",
            self.options.default_tempo_bpm,
        )


def convert_musicxml_to_midi(
    musicxml_path: str | Path,
    midi_output_path: str | Path,
    export_options: ExportOptions | None = None,
) -> Path:
    """Удобная функция «всё в одном» — от MusicXML сразу до .mid файла.

    Объединяет MusicXMLParser + MidiExporter для простых сценариев,
    где не нужна промежуточная ScoreInfo для UI.

    Args:
        musicxml_path: Путь к входному .musicxml.
        midi_output_path: Путь для сохранения .mid.
        export_options: Настройки экспорта (темп и т.д.).

    Returns:
        Path к сохранённому MIDI-файлу.

    Raises:
        MusicXMLParsingError: Ошибка на этапе чтения MusicXML.
        MidiExportError: Ошибка на этапе записи MIDI.

    Example:
        >>> convert_musicxml_to_midi("score.musicxml", "output.mid")
    """
    # Локальный импорт, чтобы избежать циклической зависимости модулей
    from core.midi.musicxml_parser import MusicXMLParser

    parser = MusicXMLParser()
    score = parser.load(musicxml_path)

    exporter = MidiExporter(export_options)
    return exporter.export(score, midi_output_path)


if __name__ == "__main__":
    import sys

    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) < 3:
        print("Использование: python midi_exporter.py <input.musicxml> <output.mid>")
        sys.exit(1)

    try:
        result_path = convert_musicxml_to_midi(sys.argv[1], sys.argv[2])
        print(f"Готово: {result_path}")
    except (MidiExportError,) as e:
        print(f"Ошибка экспорта: {e}")
        sys.exit(1)
