"""Restore bar 8 in this specific PDF demo from the checked reference score.

The scanned bar and Mutopia both show the same C-major upper arpeggio,
B3 in the bass, and tied C4 notes. This is a manual, piece-specific patch.
"""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from music21 import converter, stream

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from core.midi.midi_exporter import ExportOptions, MidiExporter


folder = Path(__file__).resolve().parent
source = folder / "closer_draft_35bars.mxl"
output = folder / "bar8_repaired_draft.mxl"


def add_note(measure, pitch, duration, note_type, voice, staff, *, dot=False, tie=None):
    item = ET.SubElement(measure, "note")
    if pitch is None:
        ET.SubElement(item, "rest")
    else:
        pitch_node = ET.SubElement(item, "pitch")
        ET.SubElement(pitch_node, "step").text = pitch[0]
        ET.SubElement(pitch_node, "octave").text = str(pitch[1])
    ET.SubElement(item, "duration").text = str(duration)
    if tie:
        ET.SubElement(item, "tie", type=tie)
    ET.SubElement(item, "voice").text = str(voice)
    ET.SubElement(item, "type").text = note_type
    if dot:
        ET.SubElement(item, "dot")
    ET.SubElement(item, "staff").text = str(staff)
    if tie:
        notations = ET.SubElement(item, "notations")
        ET.SubElement(notations, "tied", type=tie)


def backup(measure):
    ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = "48"


with ZipFile(source) as original:
    xml_name = next(
        name for name in original.namelist()
        if name.endswith(".xml") and not name.startswith("META-INF/")
    )
    document = ET.fromstring(original.read(xml_name))
    bar = next(
        m for m in document.findall(".//part/measure") if m.get("number") == "8"
    )
    assert all(child.tag in {"note", "backup", "forward"} for child in bar)
    for child in list(bar):
        bar.remove(child)

    # Upper staff: eighth rest + six sixteenths, repeated twice.
    for _ in range(2):
        add_note(bar, None, 6, "eighth", 1, 1)
        for pitch in [("E", 4), ("G", 4), ("C", 5)] * 2:
            add_note(bar, pitch, 3, "16th", 1, 1)

    backup(bar)
    add_note(bar, ("B", 3), 24, "half", 5, 2)
    add_note(bar, ("B", 3), 24, "half", 5, 2)

    backup(bar)
    for _ in range(2):
        add_note(bar, None, 3, "16th", 6, 2)
        add_note(bar, ("C", 4), 9, "eighth", 6, 2, dot=True, tie="start")
        add_note(bar, ("C", 4), 12, "quarter", 6, 2, tie="stop")

    xml_bytes = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    with ZipFile(output, "w") as result:
        for info in original.infolist():
            result.writestr(
                info,
                xml_bytes if info.filename == xml_name else original.read(info.filename),
            )

score = converter.parse(output)
assert all(len(list(p.getElementsByClass(stream.Measure))) == 35 for p in score.parts)
assert all(float(p.measure(8).duration.quarterLength) == 4.0 for p in score.parts)
midi_path = folder / "bar8_repaired_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(output)
print(midi_path)
