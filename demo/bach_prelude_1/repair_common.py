"""MusicXML building blocks for manually checked bars in this Bach demo."""

import xml.etree.ElementTree as ET


def add_note(measure, pitch, duration, note_type, voice, staff, *, dot=False, tie=None):
    item = ET.SubElement(measure, "note")
    if pitch is None:
        ET.SubElement(item, "rest")
    else:
        pitch_node = ET.SubElement(item, "pitch")
        ET.SubElement(pitch_node, "step").text = pitch[0]
        if len(pitch) > 2:
            ET.SubElement(pitch_node, "alter").text = str(pitch[2])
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
        ET.SubElement(ET.SubElement(item, "notations"), "tied", type=tie)


def backup(measure):
    ET.SubElement(ET.SubElement(measure, "backup"), "duration").text = "48"


def rebuild_arpeggio_bar(measure, upper_pattern, bass_pitch, sustained_pitch, *, tempo=None):
    """Rebuild the visible two-half-bar arpeggio in the supplied PDF."""
    for child in list(measure):
        if child.tag not in {"print", "attributes"}:
            measure.remove(child)

    if tempo is not None:
        direction = ET.SubElement(measure, "direction", placement="above")
        direction_type = ET.SubElement(direction, "direction-type")
        metronome = ET.SubElement(direction_type, "metronome")
        ET.SubElement(metronome, "beat-unit").text = "quarter"
        ET.SubElement(metronome, "per-minute").text = str(tempo)
        ET.SubElement(direction, "staff").text = "1"
        ET.SubElement(direction, "sound", tempo=str(tempo))

    for _ in range(2):
        add_note(measure, None, 6, "eighth", 1, 1)
        for pitch in upper_pattern * 2:
            add_note(measure, pitch, 3, "16th", 1, 1)

    backup(measure)
    for _ in range(2):
        add_note(measure, bass_pitch, 24, "half", 5, 2)

    backup(measure)
    for _ in range(2):
        add_note(measure, None, 3, "16th", 6, 2)
        add_note(measure, sustained_pitch, 9, "eighth", 6, 2, dot=True, tie="start")
        add_note(measure, sustained_pitch, 12, "quarter", 6, 2, tie="stop")
