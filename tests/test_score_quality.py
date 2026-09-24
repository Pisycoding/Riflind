"""Checks for review hints that should accompany questionable OMR output."""

import unittest

from music21 import clef, instrument, meter, note, stream, tempo

from core.midi.score_quality import (
    measure_duration_issues,
    instrument_name_warning,
    instrument_range_warning,
    large_leap_warning,
    missing_tempo_warning,
    missing_time_signature_warning,
    mixed_treble_clef_warning,
    repair_incomplete_internal_measures,
    repair_mixed_treble_octave_clefs,
    sparse_measure_warning,
)


class ScoreQualityTests(unittest.TestCase):
    @staticmethod
    def _single_part_score(*pitches: str) -> stream.Score:
        score = stream.Score()
        part = stream.Part()
        measure = stream.Measure(number=1)
        for pitch in pitches:
            measure.append(note.Note(pitch, quarterLength=1))
        part.append(measure)
        score.append(part)
        return score

    def test_missing_meter_and_tempo_are_flagged(self):
        score = self._single_part_score("C4")
        self.assertIsNotNone(missing_time_signature_warning(score))
        self.assertIsNotNone(missing_tempo_warning(score))

        first_measure = score.parts[0].measure(1)
        first_measure.timeSignature = meter.TimeSignature("4/4")
        first_measure.insert(0, tempo.MetronomeMark(number=96))
        self.assertIsNone(missing_time_signature_warning(score))
        self.assertIsNone(missing_tempo_warning(score))

    def test_unusually_sparse_internal_measure_is_flagged_without_repair(self):
        score = stream.Score()
        part = stream.Part()
        for number in range(1, 7):
            measure = stream.Measure(number=number)
            if number == 1:
                measure.timeSignature = meter.TimeSignature("4/4")
            if number == 3:
                measure.append(note.Rest(quarterLength=4))
            else:
                for pitch in ("C4", "E4", "G4", "C5", "E5", "G5"):
                    measure.append(note.Note(pitch, quarterLength=1))
            part.append(measure)
        score.append(part)

        warning = sparse_measure_warning(score)

        self.assertIsNotNone(warning)
        self.assertIn("такт 3", warning)
        self.assertIn("0 при обычных ~6", warning)
        self.assertEqual(len(list(part.measure(3).recurse().notes)), 0)

    def test_sparse_warning_ignores_edge_measures_and_sparse_parts(self):
        score = stream.Score()
        part = stream.Part()
        for number in range(1, 7):
            measure = stream.Measure(number=number)
            if number not in (1, 6):
                measure.append(note.Note("C4", quarterLength=1))
            part.append(measure)
        score.append(part)

        self.assertIsNone(sparse_measure_warning(score))

    def test_cello_range_and_large_leap_are_flagged(self):
        score = self._single_part_score("C3", "D7", "D3")
        self.assertIsNotNone(instrument_range_warning(score, "cello"))
        self.assertIsNotNone(large_leap_warning(score, "cello"))
        self.assertIsNone(instrument_range_warning(score, None))

    def test_instrument_name_conflict_is_flagged(self):
        score = self._single_part_score("C3")
        score.parts[0].insert(0, instrument.Piano())
        warning = instrument_name_warning(score, "cello")
        self.assertIsNotNone(warning)
        self.assertIn("piano", warning.casefold())

    def test_mixed_treble_clefs_are_flagged(self):
        score = stream.Score()
        part = stream.Part()
        for number, mark in [(1, clef.Treble8vbClef()), (2, clef.TrebleClef())]:
            measure = stream.Measure(number=number)
            measure.clef = mark
            measure.append(note.Note("C4", quarterLength=4))
            part.append(measure)
        score.append(part)
        warning = mixed_treble_clef_warning(score)
        self.assertIsNotNone(warning)
        self.assertIn("такты 1", warning)

    def test_consistent_treble_clef_is_not_flagged(self):
        score = stream.Score()
        part = stream.Part()
        measure = stream.Measure(number=1)
        measure.clef = clef.TrebleClef()
        measure.append(note.Note("C4", quarterLength=4))
        part.append(measure)
        score.append(part)
        self.assertIsNone(mixed_treble_clef_warning(score))

    def test_incomplete_internal_measure_is_padded_without_sounding_note(self):
        score = stream.Score()
        part = stream.Part()
        for number, length in ((1, 4), (2, 3), (3, 4)):
            measure = stream.Measure(number=number)
            if number == 1:
                measure.timeSignature = meter.TimeSignature("4/4")
            measure.append(note.Note("C4", quarterLength=length))
            part.append(measure)
        score.append(part)

        warning = repair_incomplete_internal_measures(score)

        repaired = part.measure(2)
        self.assertIsNotNone(warning)
        self.assertEqual(float(repaired.duration.quarterLength), 4.0)
        self.assertEqual(len(repaired.recurse().notes), 1)
        rests = list(repaired.recurse().getElementsByClass(note.Rest))
        self.assertEqual(len(rests), 1)
        self.assertTrue(rests[0].style.hideObjectOnPrint)
        self.assertEqual(measure_duration_issues(score), [])

    def test_first_and_last_short_measures_are_not_padded(self):
        score = stream.Score()
        part = stream.Part()
        for number, length in ((1, 1), (2, 4), (3, 2)):
            measure = stream.Measure(number=number)
            if number == 1:
                measure.timeSignature = meter.TimeSignature("4/4")
            measure.append(note.Note("C4", quarterLength=length))
            part.append(measure)
        score.append(part)

        self.assertIsNone(repair_incomplete_internal_measures(score))
        self.assertEqual(float(part.measure(1).duration.quarterLength), 1.0)
        self.assertEqual(float(part.measure(3).duration.quarterLength), 2.0)

    def test_rare_octave_clef_is_repaired_in_treble_dominated_part(self):
        score = stream.Score()
        part = stream.Part()
        for number, mark in (
            (1, clef.TrebleClef()),
            (2, clef.Treble8vbClef()),
            (3, clef.TrebleClef()),
            (4, clef.TrebleClef()),
        ):
            measure = stream.Measure(number=number)
            measure.insert(0, mark)
            measure.append(note.Note("C4", quarterLength=4))
            part.append(measure)
        score.append(part)

        warning = repair_mixed_treble_octave_clefs(score)

        self.assertIsNotNone(warning)
        repaired = list(part.measure(2).getElementsByClass(clef.Clef))
        self.assertEqual(len(repaired), 1)
        self.assertIs(type(repaired[0]), clef.TrebleClef)
        self.assertEqual(part.measure(2).recurse().notes[0].nameWithOctave, "C5")
        self.assertEqual(part.measure(3).recurse().notes[0].nameWithOctave, "C4")
        self.assertIsNone(mixed_treble_clef_warning(score))

    def test_consistent_octave_clef_is_not_repaired(self):
        score = stream.Score()
        part = stream.Part()
        for number in range(1, 4):
            measure = stream.Measure(number=number)
            measure.insert(0, clef.Treble8vbClef())
            measure.append(note.Note("C4", quarterLength=4))
            part.append(measure)
        score.append(part)

        self.assertIsNone(repair_mixed_treble_octave_clefs(score))


if __name__ == "__main__":
    unittest.main()
