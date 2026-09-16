"""Repair confirmed OMR mistakes in the repeated-pattern bars 22–32.

Bars 28 and 32 are left untouched because their sounding notes already
match the checked reference. Bar 25 had a duplicated note onset from a
broken tie, despite matching pitch counts.
"""

from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from music21 import converter, stream

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from core.midi.midi_exporter import ExportOptions, MidiExporter
from repair_common import rebuild_arpeggio_bar


folder = Path(__file__).resolve().parent
source = folder / "opening_1-21_repaired_draft.mxl"
output = folder / "opening_1-32_repaired_draft.mxl"

reviewed_bars = {
    22: ([('A', 3), ('C', 4), ('E', 4, -1)], ('F', 2, 1), ('C', 3)),
    23: ([('B', 3), ('C', 4), ('D', 4)], ('A', 2, -1), ('F', 3)),
    24: ([('G', 3), ('B', 3), ('D', 4)], ('G', 2), ('F', 3)),
    25: ([('G', 3), ('C', 4), ('E', 4)], ('G', 2), ('E', 3)),
    26: ([('G', 3), ('C', 4), ('F', 4)], ('G', 2), ('D', 3)),
    27: ([('G', 3), ('B', 3), ('F', 4)], ('G', 2), ('D', 3)),
    29: ([('G', 3), ('C', 4), ('G', 4)], ('G', 2), ('E', 3)),
    30: ([('G', 3), ('C', 4), ('F', 4)], ('G', 2), ('D', 3)),
    31: ([('G', 3), ('B', 3), ('F', 4)], ('G', 2), ('D', 3)),
}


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
    for number, (upper, bass, sustained) in reviewed_bars.items():
        measure = measures[number - 1]
        assert measure.get("number") == str(number)
        rebuild_arpeggio_bar(measure, upper, bass, sustained)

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
    for p in score.parts for n in reviewed_bars
)
midi_path = folder / "opening_1-32_repaired_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(output)
print(midi_path)
