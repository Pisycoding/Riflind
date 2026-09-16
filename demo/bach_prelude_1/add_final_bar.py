"""Append the final chord visibly present in the PDF but absent from OMR.

The pitches are cross-checked against the independent 35-bar Mutopia MIDI.
This repairs this one example, not the general PDF conversion algorithm.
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
source = folder / "clef_corrected_draft.mxl"
fixed = folder / "closer_draft_35bars.mxl"


def add_whole_chord(measure, pitches, voice, staff):
    for index, (step, octave) in enumerate(pitches):
        xml_note = ET.SubElement(measure, "note")
        if index:
            ET.SubElement(xml_note, "chord")
        pitch = ET.SubElement(xml_note, "pitch")
        ET.SubElement(pitch, "step").text = step
        ET.SubElement(pitch, "octave").text = str(octave)
        ET.SubElement(xml_note, "duration").text = "48"  # 4 quarters × 12 divisions
        ET.SubElement(xml_note, "voice").text = str(voice)
        ET.SubElement(xml_note, "type").text = "whole"
        ET.SubElement(xml_note, "staff").text = str(staff)
        if index == 0:
            notations = ET.SubElement(xml_note, "notations")
            ET.SubElement(notations, "fermata", type="upright")


with ZipFile(source) as original:
    xml_name = next(
        name for name in original.namelist()
        if name.endswith(".xml") and not name.startswith("META-INF/")
    )
    document = ET.fromstring(original.read(xml_name))
    part = document.find("part")
    assert part is not None
    measures = part.findall("measure")
    assert len(measures) == 34 and measures[-1].get("number") == "34"
    assert part.find("measure/attributes/divisions").text == "12"

    last = ET.SubElement(part, "measure", number="35")
    add_whole_chord(last, [("E", 4), ("G", 4), ("C", 5)], voice=1, staff=1)
    ET.SubElement(ET.SubElement(last, "backup"), "duration").text = "48"
    add_whole_chord(last, [("C", 2), ("C", 3)], voice=5, staff=2)
    barline = ET.SubElement(last, "barline", location="right")
    ET.SubElement(barline, "bar-style").text = "light-heavy"

    xml_bytes = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    with ZipFile(fixed, "w") as result:
        for info in original.infolist():
            result.writestr(
                info,
                xml_bytes if info.filename == xml_name else original.read(info.filename),
            )

score = converter.parse(fixed)
assert all(len(list(p.getElementsByClass(stream.Measure))) == 35 for p in score.parts)
midi_path = folder / "closer_draft_35bars.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(fixed)
print(midi_path)
