"""Set the PDF's printed tempo on Mutopia's public-domain BWV 846 MIDI.

Source: https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=5
This is an independent comparison score, not output of the OMR pipeline.
"""

from pathlib import Path

import mido


folder = Path(__file__).resolve().parent
source = folder / "mutopia_original.mid"
output = folder / "reference_full_35bars_108bpm.smf"
midi = mido.MidiFile(source)
tempo_events = [event for track in midi.tracks for event in track if event.type == "set_tempo"]
assert len(tempo_events) == 1, "Expected one tempo event in the source MIDI"
tempo_events[0].tempo = mido.bpm2tempo(108)

note_ends = []
for track in midi.tracks:
    ticks = 0
    for event in track:
        ticks += event.time
        if event.type == "note_off" or (event.type == "note_on" and event.velocity == 0):
            note_ends.append(ticks)
assert max(note_ends) / midi.ticks_per_beat == 140, "Expected 35 measures of 4/4"

midi.save(output)
print(output)
