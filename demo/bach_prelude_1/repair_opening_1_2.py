"""Rebuild the first two bars of this one Bach PDF demo.

The upper arpeggios and two sustained lower pitches were checked against
the supplied PDF and the independent BWV 846 opening. This is a manual
example repair, not a general correction rule for arbitrary scanned music.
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
source = folder / "bar8_repaired_draft.mxl"
output = folder / "opening_1-2_repaired_draft.mxl"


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
    assert measures[0].findtext("attributes/divisions") == "12"
    assert measures[0].findtext("attributes/time/beats") == "4"
    assert measures[0].findtext("attributes/time/beat-type") == "4"

    rebuild_arpeggio_bar(
        measures[0], [("G", 4), ("C", 5), ("E", 5)], ("C", 4), ("E", 4), tempo=108
    )
    rebuild_arpeggio_bar(
        measures[1], [("A", 4), ("D", 5), ("F", 5)], ("C", 4), ("D", 4)
    )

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
    for p in score.parts for n in (1, 2)
)
midi_path = folder / "opening_1-2_repaired_draft.smf"
MidiExporter(ExportOptions(default_tempo_bpm=108, force_tempo=True)).export(
    score, midi_path
)
print(output)
print(midi_path)
