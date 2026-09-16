"""Check the first PDF page (bars 1–15) against independent MIDI.

The reference is a diagnostic, not output from the image-to-MIDI app.
This verifies played pitch/on/off timing, not engraving or every PDF mark.
"""

from collections import Counter
from fractions import Fraction
from pathlib import Path

import mido
from music21 import converter, stream


folder = Path(__file__).resolve().parent
draft = folder / "page1_repaired_draft.smf"
reference = folder / "reference_full_35bars_108bpm.smf"
page_end = 60  # 15 measures × 4 quarter-note beats


def first_page_events(path):
    midi = mido.MidiFile(path)
    result = Counter()
    for track in midi.tracks:
        tick = 0
        for message in track:
            tick += message.time
            position = Fraction(tick, midi.ticks_per_beat)
            if position > page_end:
                break
            if message.type == "note_on" and message.velocity > 0 and position < page_end:
                result[(position, "on", message.note)] += 1
            elif message.type == "note_off" or (
                message.type == "note_on" and message.velocity == 0
            ):
                result[(position, "off", message.note)] += 1
    return result


actual = first_page_events(draft)
expected = first_page_events(reference)
missing = expected - actual
extra = actual - expected
assert not missing and not extra, (missing.most_common(5), extra.most_common(5))

score = converter.parse(folder / "page1_repaired_draft.mxl")
assert all(len(list(part.getElementsByClass(stream.Measure))) == 35 for part in score.parts)
assert all(float(part.measure(16).offset) == page_end for part in score.parts)
print(f"First PDF page: {sum(actual.values())} MIDI note events match the reference.")
print("Bar 16 begins after exactly 60 quarter-note beats; score has 35 bars.")
