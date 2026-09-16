"""Manually rebuild bars 9–12 of the supplied first-prelude scan.

Their repeated note pattern and accidentals are legible in the PDF and
cross-checked against the independent 35-bar reference MIDI.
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
source = folder / "opening_1-6_repaired_draft.mxl"
output = folder / "opening_1-12_repaired_draft.mxl"

reviewed_bars = {
    9: ([('E', 4), ('G', 4), ('C', 5)], ('A', 3), ('C', 4)),
    10: ([('D', 4), ('F', 4, 1), ('C', 5)], ('D', 3), ('A', 3)),
    11: ([('D', 4), ('G', 4), ('B', 4)], ('G', 3), ('B', 3)),
    12: ([('E', 4), ('G', 4), ('C', 5, 1)], ('G', 3), ('B', 3, -1)),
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
midi_path = folder / "opening_1-12_repaired_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(output)
print(midi_path)
