"""Repair bars 33–34 from the checked final system of the supplied PDF.

The OMR split upper notes between staves in bar 33 and distorted timing in
bar 34. Bar 35 was already added from the scan. This is piece-specific.
"""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import mido
from music21 import converter, stream

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from core.midi.midi_exporter import ExportOptions, MidiExporter
from repair_common import add_note, backup


folder = Path(__file__).resolve().parent
source = folder / "opening_1-32_repaired_draft.mxl"
output = folder / "full_prelude_checked_notes_draft.mxl"

upper_bars = {
    33: [
        ('F', 3), ('A', 3), ('C', 4), ('F', 4), ('C', 4), ('A', 3),
        ('C', 4), ('A', 3), ('F', 3), ('A', 3), ('F', 3), ('D', 3),
        ('F', 3), ('D', 3),
    ],
    34: [
        ('G', 4), ('B', 4), ('D', 5), ('F', 5), ('D', 5), ('B', 4),
        ('D', 5), ('B', 4), ('G', 4), ('B', 4), ('D', 4), ('F', 4),
        ('E', 4), ('D', 4),
    ],
}
lower_bars = {33: (('C', 2), ('C', 3)), 34: (('C', 2), ('B', 2))}


def rebuild_final_bar(measure, upper_pitches, bass_pitch, sustained_pitch):
    assert len(upper_pitches) == 14
    for child in list(measure):
        if child.tag not in {"print", "attributes"}:
            measure.remove(child)

    add_note(measure, None, 6, "eighth", 1, 1)
    for pitch in upper_pitches:
        add_note(measure, pitch, 3, "16th", 1, 1)

    backup(measure)
    add_note(measure, bass_pitch, 48, "whole", 5, 2)

    backup(measure)
    add_note(measure, None, 3, "16th", 6, 2)
    add_note(measure, sustained_pitch, 36, "half", 6, 2, dot=True, tie="start")
    # A dotted half lasts 36 divisions; the tied dotted eighth fills the bar.
    add_note(measure, sustained_pitch, 9, "eighth", 6, 2, dot=True, tie="stop")


with ZipFile(source) as original:
    xml_name = next(
        name for name in original.namelist()
        if name.endswith(".xml") and not name.startswith("META-INF/")
    )
    document = ET.fromstring(original.read(xml_name))
    part = document.find("part")
    assert part is not None
    measures = part.findall("measure")
    assert len(measures) == 35
    for number in (33, 34):
        measure = measures[number - 1]
        assert measure.get("number") == str(number)
        rebuild_final_bar(measure, upper_bars[number], *lower_bars[number])

    xml_bytes = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    with ZipFile(output, "w") as result:
        for info in original.infolist():
            result.writestr(
                info,
                xml_bytes if info.filename == xml_name else original.read(info.filename),
            )

score = converter.parse(output)
assert all(len(list(p.getElementsByClass(stream.Measure))) == 35 for p in score.parts)
assert all(
    abs(float(p.measure(n).duration.quarterLength) - 4.0) < 0.001
    for p in score.parts for n in (33, 34, 35)
)
midi_path = folder / "full_prelude_checked_notes_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)

# music21 writes one empty beat after the last sounding event. In this piece
# the final whole-note chord already ends at the barline, so remove that tail.
midi = mido.MidiFile(midi_path)
for track in midi.tracks:
    if track and track[-1].type == "end_of_track":
        track[-1].time = 0
midi.save(midi_path)
print(output)
print(midi_path)
