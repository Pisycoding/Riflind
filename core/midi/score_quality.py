"""Simple checks that flag likely recognition mistakes in a score."""

from __future__ import annotations

from music21 import clef, stream


def measure_duration_warning(score: stream.Score) -> str | None:
    """Warn when measure contents disagree with the recognized time signature.

    This is a review hint, not a correctness verdict: pickups, cadenzas and
    intentionally irregular bars can also trigger it.
    """
    affected: set[int] = set()
    for part in score.parts:
        for measure in part.getElementsByClass(stream.Measure):
            expected = measure.barDuration
            if expected is None or measure.number is None:
                continue
            if abs(float(measure.duration.quarterLength - expected.quarterLength)) > 0.125:
                affected.add(measure.number)

    if not affected:
        return None
    examples = ", ".join(map(str, sorted(affected)[:6]))
    return (
        f"В {len(affected)} тактах длительность не совпадает с размером "
        f"(например, {examples}). Проверьте эти места в нотном редакторе."
    )


def mixed_treble_clef_warning(score: stream.Score) -> str | None:
    """Flag an octave-down treble clef mixed with an ordinary treble clef.

    Both clefs can be intentional. In a scanned score, however, a switch
    between them at a new system may mean the clef sign was misread.
    """
    for part_index, part in enumerate(score.parts, 1):
        ordinary = False
        octave_down_bars: list[int] = []
        for measure in part.getElementsByClass(stream.Measure):
            mark = measure.clef
            if type(mark) is clef.TrebleClef:
                ordinary = True
            elif isinstance(mark, clef.Treble8vbClef):
                octave_down_bars.append(measure.number)
        if ordinary and octave_down_bars:
            examples = ", ".join(map(str, octave_down_bars[:5]))
            return (
                f"В партии {part_index} обычный скрипичный ключ чередуется "
                f"с ключом на октаву ниже (такты {examples}). Проверьте "
                "ключи по исходному изображению."
            )
    return None
