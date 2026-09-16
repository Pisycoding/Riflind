"""Regression checks for tempo handling in both export formats."""

import tempfile
import unittest
from pathlib import Path

import mido
from music21 import converter, note, stream, tempo

from core.midi.midi_exporter import ExportOptions, MidiExporter


class MidiTempoTests(unittest.TestCase):
    def _score_with_existing_tempo(self):
        score = stream.Score()
        score.insert(0, tempo.MetronomeMark(number=72))
        part = stream.Part()
        measure = stream.Measure(number=1)
        measure.append(note.Note("C4", quarterLength=4))
        part.append(measure)
        score.append(part)
        return score

    def test_force_tempo_replaces_original_in_midi_and_musicxml(self):
        score = self._score_with_existing_tempo()
        with tempfile.TemporaryDirectory() as temp:
            midi_path = Path(temp) / "out.mid"
            xml_path = Path(temp) / "out.musicxml"
            MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
                score, midi_path
            )
            score.write("musicxml", fp=str(xml_path))
            midi_tempos = [
                round(mido.tempo2bpm(event.tempo))
                for track in mido.MidiFile(midi_path).tracks
                for event in track
                if event.type == "set_tempo"
            ]
            xml_tempos = [
                round(mark.getQuarterBPM())
                for mark in converter.parse(xml_path)
                .recurse()
                .getElementsByClass(tempo.MetronomeMark)
            ]
        self.assertEqual(midi_tempos, [108])
        self.assertEqual(xml_tempos, [108])

    def test_existing_tempo_is_preserved_by_default(self):
        score = self._score_with_existing_tempo()
        with tempfile.TemporaryDirectory() as temp:
            midi_path = Path(temp) / "out.mid"
            MidiExporter(ExportOptions(default_tempo_bpm=108)).export(score, midi_path)
            midi_tempos = [
                round(mido.tempo2bpm(event.tempo))
                for track in mido.MidiFile(midi_path).tracks
                for event in track
                if event.type == "set_tempo"
            ]
        self.assertEqual(midi_tempos, [72])


if __name__ == "__main__":
    unittest.main()
