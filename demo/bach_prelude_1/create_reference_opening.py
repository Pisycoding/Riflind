"""Create a two-bar comparison fragment from music21's BWV 846 corpus score.

Only the opening two bars have been visually checked against the supplied PDF.
This script is a diagnostic aid, not part of the image-to-MIDI converter.
"""

from pathlib import Path
import sys

from music21 import corpus, metadata, stream

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from core.midi.midi_exporter import ExportOptions, MidiExporter


output_dir = Path(__file__).resolve().parent
score = corpus.parse("bach/bwv846").measures(1, 2)
score.metadata = metadata.Metadata()
score.metadata.title = "Prelude I — comparison of measures 1–2"
score.metadata.composer = "Johann Sebastian Bach"

for part in score.parts:
    measures = list(part.getElementsByClass(stream.Measure))
    assert len(measures) == 2
    assert all(abs(float(m.duration.quarterLength) - 4.0) < 0.001 for m in measures)

xml_path = output_dir / "reference_opening_1-2.musicxml"
midi_path = output_dir / "reference_opening_1-2.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
score.write("musicxml", fp=str(xml_path))
print(xml_path)
print(midi_path)
