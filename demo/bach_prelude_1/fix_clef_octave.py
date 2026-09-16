"""Correct six visibly misread treble-clef bars in this one PDF example.

The source PDF shows an ordinary treble clef at every system. Audiveris
mistook the clef in bars 1 and 7 for a treble clef one octave down, which
affects those bars and the following two until the next explicit clef.
This is a piece-specific reviewed correction, not a generic OMR rule.
"""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from music21 import clef, converter, stream

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from core.midi.midi_exporter import ExportOptions, MidiExporter


folder = Path(__file__).resolve().parent
source = folder / "audiveris_prelude_1.mxl"
fixed = folder / "clef_corrected_draft.mxl"
affected_bars = {1, 2, 3, 7, 8, 9}

with ZipFile(source) as original:
    xml_names = [
        name for name in original.namelist()
        if name.endswith(".xml") and not name.startswith("META-INF/")
    ]
    assert len(xml_names) == 1
    xml_name = xml_names[0]
    document = ET.fromstring(original.read(xml_name))

    corrected_notes = 0
    corrected_clefs = 0
    for measure in document.findall(".//part/measure"):
        number = int(measure.get("number", "0"))
        if number not in affected_bars:
            continue
        for clef_element in measure.findall("./attributes/clef"):
            if clef_element.get("number") != "1":
                continue
            octave_change = clef_element.find("clef-octave-change")
            if octave_change is not None and octave_change.text == "-1":
                clef_element.remove(octave_change)
                corrected_clefs += 1
        for xml_note in measure.findall("note"):
            if xml_note.findtext("staff") != "1":
                continue
            octave = xml_note.find("pitch/octave")
            if octave is not None:
                octave.text = str(int(octave.text) + 1)
                corrected_notes += 1

    assert corrected_clefs == 2, corrected_clefs
    assert corrected_notes >= 60, corrected_notes
    xml_bytes = ET.tostring(document, encoding="utf-8", xml_declaration=True)
    with ZipFile(fixed, "w") as corrected:
        for info in original.infolist():
            corrected.writestr(
                info,
                xml_bytes if info.filename == xml_name else original.read(info.filename),
            )

score = converter.parse(fixed)
upper = score.parts[0]
assert all(
    not isinstance(measure.clef, clef.Treble8vbClef)
    for measure in upper.getElementsByClass(stream.Measure)
)
midi_path = folder / "clef_corrected_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(f"Corrected {corrected_notes} notes in {len(affected_bars)} bars")
print(fixed)
print(midi_path)
