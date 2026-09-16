"""Compare every sounding note of the repaired demo with independent MIDI.

This verifies pitch and onset/offset timing, not expression or engraving.
The reference is not an output of the PDF-to-MIDI application.
"""

from collections import Counter
from fractions import Fraction
from pathlib import Path

import mido
from music21 import converter, stream

import sys
root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from core.midi.score_quality import measure_duration_warning


folder = Path(__file__).resolve().parent
draft = folder / "full_prelude_checked_notes_draft.smf"
reference = folder / "reference_full_35bars_108bpm.smf"


def note_events(path):
    midi = mido.MidiFile(path)
    events = Counter()
    by_track = []
    for track in midi.tracks:
        tick = 0
        track_events = Counter()
        for message in track:
            tick += message.time
            position = Fraction(tick, midi.ticks_per_beat)
            if message.type == "note_on" and message.velocity > 0:
                event = (position, "on", message.note)
                events[event] += 1
                track_events[event] += 1
            elif message.type == "note_off" or (
                message.type == "note_on" and message.velocity == 0
            ):
                event = (position, "off", message.note)
                events[event] += 1
                track_events[event] += 1
        by_track.append(track_events)
    return midi, events, by_track


actual_midi, actual, actual_tracks = note_events(draft)
reference_midi, expected, reference_tracks = note_events(reference)
missing = expected - actual
extra = actual - expected
assert not missing and not extra, (missing.most_common(5), extra.most_common(5))
assert sum(actual.values()) == 1098
assert abs(actual_midi.length - reference_midi.length) < 0.001
# The two files put piano staves in opposite track order. Compare them by
# musical role so a cross-staff OMR error cannot hide in the combined total.
assert actual_tracks[1] == reference_tracks[2]  # upper staff
assert actual_tracks[2] == reference_tracks[1]  # lower staff

score = converter.parse(folder / "full_prelude_checked_notes_draft.mxl")
assert all(len(list(part.getElementsByClass(stream.Measure))) == 35 for part in score.parts)
assert all(float(part.measure(35).offset) == 136.0 for part in score.parts)
assert measure_duration_warning(score) is None
print("35 bars: all 1098 MIDI note events match, including each staff separately.")
print(f"Both MIDI files end after {actual_midi.length:.3f} seconds at 108 BPM.")
