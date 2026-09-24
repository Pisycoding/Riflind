"""Checks and conservative repairs for likely OMR recognition mistakes."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from music21 import clef, meter, note, stream, tempo


@dataclass(frozen=True)
class InstrumentProfile:
    """Expected range and naming hints for a selected instrument."""

    label: str
    lowest_midi: int
    highest_midi: int
    name_fragments: tuple[str, ...]
    monophonic: bool = True


INSTRUMENT_PROFILES: dict[str, InstrumentProfile] = {
    "cello": InstrumentProfile(
        "виолончели", 36, 84, ("cello", "violoncello", "виолонч")
    ),
    "violin": InstrumentProfile("скрипки", 55, 100, ("violin", "скрип")),
    "flute": InstrumentProfile("флейты", 60, 98, ("flute", "флейт")),
    "piano": InstrumentProfile(
        "фортепиано", 21, 108, ("piano", "фортепиано"), False
    ),
}


@dataclass(frozen=True)
class MeasureDurationIssue:
    """A measure whose recognized duration disagrees with its time signature."""

    part_number: int
    measure_number: int
    actual: float
    expected: float

    @property
    def missing(self) -> float:
        return self.expected - self.actual


def missing_time_signature_warning(score: stream.Score) -> str | None:
    """Warn when OMR produced no explicit meter anywhere in the score."""
    signatures = list(score.recurse().getElementsByClass(meter.TimeSignature))
    if signatures:
        return None
    return (
        "Размер не распознан. MIDI может получить неверные границы тактов; "
        "задайте размер при проверке MusicXML."
    )


def missing_tempo_warning(score: stream.Score) -> str | None:
    """Warn before MidiExporter inserts its playback fallback tempo."""
    marks = list(score.recurse().getElementsByClass(tempo.MetronomeMark))
    if marks:
        return None
    return (
        "Темп не распознан. Для MIDI будет использовано значение из поля "
        "«Темп MIDI»."
    )


def instrument_name_warning(
    score: stream.Score, profile_key: str | None
) -> str | None:
    """Flag an OMR instrument label that conflicts with the user selection."""
    profile = INSTRUMENT_PROFILES.get(profile_key or "")
    if profile is None:
        return None
    names = [
        str(part.partName).casefold()
        for part in score.parts
        if part.partName
    ]
    if not names or any(
        fragment in name
        for name in names
        for fragment in profile.name_fragments
    ):
        return None
    recognized = ", ".join(sorted(set(names)))
    return (
        f"Выбран профиль {profile.label}, но OMR назвал партию «{recognized}». "
        "Проверьте инструмент и ключ."
    )


def instrument_range_warning(
    score: stream.Score, profile_key: str | None
) -> str | None:
    """Report notes outside the conservative range of a selected instrument."""
    profile = INSTRUMENT_PROFILES.get(profile_key or "")
    if profile is None:
        return None

    outside: list[tuple[str, int | None]] = []
    for part in score.parts:
        for event in part.recurse().notes:
            for pitch in event.pitches:
                if not profile.lowest_midi <= pitch.midi <= profile.highest_midi:
                    outside.append((pitch.nameWithOctave, event.measureNumber))
    if not outside:
        return None
    examples = ", ".join(
        f"{name} (такт {measure})" if measure is not None else name
        for name, measure in outside[:6]
    )
    return (
        f"Найдено {len(outside)} нот вне ожидаемого диапазона {profile.label} "
        f"({examples}). Это вероятные ошибки распознавания."
    )


def large_leap_warning(
    score: stream.Score,
    profile_key: str | None,
    threshold_semitones: int = 24,
) -> str | None:
    """Flag repeated implausible leaps in a selected monophonic instrument."""
    profile = INSTRUMENT_PROFILES.get(profile_key or "")
    if profile is None or not profile.monophonic:
        return None

    suspicious: list[tuple[str, str, int | None]] = []
    for part in score.parts:
        previous: note.Note | None = None
        for event in part.flatten().notes:
            if not isinstance(event, note.Note):
                previous = None
                continue
            if previous is not None:
                distance = abs(event.pitch.midi - previous.pitch.midi)
                if distance > threshold_semitones:
                    suspicious.append(
                        (
                            previous.pitch.nameWithOctave,
                            event.pitch.nameWithOctave,
                            event.measureNumber,
                        )
                    )
            previous = event
    if not suspicious:
        return None
    examples = ", ".join(
        f"{left}→{right} (такт {measure})"
        for left, right, measure in suspicious[:5]
    )
    return (
        f"Обнаружено {len(suspicious)} скачков больше двух октав "
        f"({examples}). Проверьте эти места по оригиналу."
    )


def review_warnings(
    score: stream.Score, instrument_profile: str | None = None
) -> list[str]:
    """Collect non-destructive checks shown after recognition."""
    return [
        warning
        for warning in (
            measure_duration_warning(score),
            sparse_measure_warning(score),
            mixed_treble_clef_warning(score),
            missing_time_signature_warning(score),
            missing_tempo_warning(score),
            instrument_name_warning(score, instrument_profile),
            instrument_range_warning(score, instrument_profile),
            large_leap_warning(score, instrument_profile),
        )
        if warning
    ]


def sparse_measure_warning(score: stream.Score) -> str | None:
    """Flag unusually sparse internal measures without changing their notes.

    This is only a review hint. A full-bar rest can be intentional, so the
    message asks the user to compare it with the source instead of repairing it.
    First and last measures are excluded because pickups and shortened endings
    are common. Parts with consistently sparse writing are also ignored.
    """
    suspicious: list[tuple[int, int, int, int]] = []
    for part_number, part in enumerate(score.parts, 1):
        measures = list(part.getElementsByClass(stream.Measure))
        internal = measures[1:-1]
        if len(internal) < 3:
            continue

        note_counts = [
            sum(len(event.pitches) for event in measure.recurse().notes)
            for measure in internal
        ]
        active_counts = [count for count in note_counts if count > 0]
        if len(active_counts) < 2:
            continue

        typical = int(median(active_counts))
        if typical < 5:
            continue
        sparse_limit = max(1, typical // 5)
        for measure, count in zip(internal, note_counts):
            if count <= sparse_limit and measure.number is not None:
                suspicious.append(
                    (part_number, int(measure.number), count, typical)
                )

    if not suspicious:
        return None

    examples = "; ".join(
        f"такт {measure_number}, партия {part_number}: {count} при обычных ~{typical}"
        for part_number, measure_number, count, typical in suspicious[:6]
    )
    extra = len(suspicious) - 6
    if extra > 0:
        examples += f"; ещё {extra} мест"
    return (
        "В активной партии есть необычно малочисленные такты: "
        f"{examples}. Сверьте их с оригиналом: это может быть намеренная пауза."
    )


def measure_duration_issues(score: stream.Score) -> list[MeasureDurationIssue]:
    """Return precise duration mismatches instead of only a summary string."""
    issues: list[MeasureDurationIssue] = []
    for part_number, part in enumerate(score.parts, 1):
        for measure in part.getElementsByClass(stream.Measure):
            expected = measure.barDuration
            if expected is None or measure.number is None:
                continue
            actual_length = float(measure.duration.quarterLength)
            expected_length = float(expected.quarterLength)
            if abs(actual_length - expected_length) > 0.125:
                issues.append(
                    MeasureDurationIssue(
                        part_number=part_number,
                        measure_number=int(measure.number),
                        actual=actual_length,
                        expected=expected_length,
                    )
                )
    return issues


def measure_duration_warning(score: stream.Score) -> str | None:
    """Warn when measure contents disagree with the recognized time signature.

    This is a review hint, not a correctness verdict: pickups, cadenzas and
    intentionally irregular bars can also trigger it.
    """
    issues = measure_duration_issues(score)
    if not issues:
        return None
    examples = ", ".join(
        f"{issue.measure_number} (партия {issue.part_number}, "
        f"{issue.actual:g}/{issue.expected:g} долей)"
        for issue in issues[:6]
    )
    return (
        f"В {len(issues)} местах длительность не совпадает с размером "
        f"(например, {examples}). Проверьте эти места в нотном редакторе."
    )


def repair_incomplete_internal_measures(score: stream.Score) -> str | None:
    """Pad underfilled internal measures with invisible rests.

    OMR sometimes drops one voice or a note group.  The missing notes cannot be
    reconstructed safely without a reference score, but an invisible rest keeps
    the following measures aligned in MIDI instead of letting the performance
    drift early.  First and last measures are deliberately skipped because they
    can be legitimate pickups or shortened endings.
    """
    repaired: list[tuple[int, int]] = []
    for part_number, part in enumerate(score.parts, 1):
        measures = list(part.getElementsByClass(stream.Measure))
        for measure in measures[1:-1]:
            expected = measure.barDuration
            if expected is None or measure.number is None:
                continue
            actual = float(measure.duration.quarterLength)
            expected_length = float(expected.quarterLength)
            deficit = expected_length - actual
            if deficit <= 0.125:
                continue

            padding = note.Rest(quarterLength=deficit)
            padding.style.hideObjectOnPrint = True
            measure.insert(actual, padding)
            repaired.append((part_number, int(measure.number)))

    if not repaired:
        return None
    examples = ", ".join(
        f"{measure_number} (партия {part_number})"
        for part_number, measure_number in repaired[:8]
    )
    return (
        f"Автоматически выровнено {len(repaired)} неполных тактов "
        f"скрытыми паузами: {examples}. Ритм следующих тактов сохранён, "
        "но в этих местах OMR мог пропустить ноты — их нужно сверить с оригиналом."
    )


def repair_mixed_treble_octave_clefs(score: stream.Score) -> str | None:
    """Replace likely false Treble8vb clefs in otherwise treble-clef parts.

    A real octave-down treble clef normally remains consistent for the part.
    One or two such clefs mixed into a part dominated by ordinary treble clefs
    are a common OMR error and transpose the following passage by an octave.
    """
    repaired: list[tuple[int, int, int]] = []
    for part_number, part in enumerate(score.parts, 1):
        measures = list(part.getElementsByClass(stream.Measure))
        explicit: list[tuple[int, stream.Measure, clef.Clef]] = []
        for measure_index, measure in enumerate(measures):
            for mark in measure.getElementsByClass(clef.Clef):
                explicit.append((measure_index, measure, mark))

        ordinary_count = sum(
            type(mark) is clef.TrebleClef for _, _, mark in explicit
        )
        octave_marks = [
            (explicit_index, measure_index, measure, mark)
            for explicit_index, (measure_index, measure, mark) in enumerate(explicit)
            if isinstance(mark, clef.Treble8vbClef)
        ]
        if ordinary_count < 2 or not octave_marks or len(octave_marks) > 2:
            continue

        for explicit_index, measure_index, measure, mark in octave_marks:
            next_measure_index = (
                explicit[explicit_index + 1][0]
                if explicit_index + 1 < len(explicit)
                else len(measures)
            )
            affected_measures = measures[measure_index:next_measure_index]
            transposed_notes = 0
            for affected_measure in affected_measures:
                for event in affected_measure.recurse().notes:
                    event.transpose(12, inPlace=True)
                    transposed_notes += 1

            offset = mark.offset
            measure.remove(mark)
            measure.insert(offset, clef.TrebleClef())
            if measure.number is not None:
                repaired.append(
                    (part_number, int(measure.number), transposed_notes)
                )

    if not repaired:
        return None
    examples = ", ".join(
        f"с такта {measure_number} (партия {part_number}, нот: {note_count})"
        for part_number, measure_number, note_count in repaired
    )
    return (
        "Исправлены подозрительные скрипичные ключи на октаву ниже и "
        f"высота соответствующих нот: {examples}. Эти фрагменты всё равно "
        "стоит сверить с оригиналом."
    )


def repair_obvious_omr_errors(score: stream.Score) -> list[str]:
    """Apply only repairs that do not invent pitches or delete sounding notes."""
    return [
        message
        for message in (
            repair_mixed_treble_octave_clefs(score),
            repair_incomplete_internal_measures(score),
        )
        if message
    ]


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
