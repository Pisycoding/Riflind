"""Checks for review hints that should accompany questionable OMR output."""

import unittest

from music21 import clef, note, stream

from core.midi.score_quality import mixed_treble_clef_warning


class ScoreQualityTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
