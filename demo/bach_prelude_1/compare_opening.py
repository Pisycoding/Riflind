"""Compare pitch counts in the first 15 bars of OMR and reference scores.

This deliberately ignores rhythm and compares only bars before any possible
edition-dependent shift in numbering. It is a diagnostic, not an accuracy
percentage for the complete work.
"""

from collections import Counter
from pathlib import Path

from music21 import converter


folder = Path(__file__).resolve().parent
omr = converter.parse(folder / "audiveris_prelude_1.mxl")
corrected = converter.parse(folder / "clef_corrected_draft.mxl")
reference = converter.parse(
    folder / "reference_full_35bars_108bpm.smf", format="midi"
)


def pitch_counts(part, measure_number: int) -> Counter[int]:
    measure = part.measure(measure_number)
    return Counter(pitch.midi for event in measure.flatten().notes for pitch in event.pitches)


print("Bar | original overlap | corrected overlap | reference notes")
for number in range(1, 16):
    candidate = pitch_counts(omr.parts[0], number)
    repaired = pitch_counts(corrected.parts[0], number)
    expected = pitch_counts(reference.parts[1], number)
    old_overlap = sum((candidate & expected).values())
    new_overlap = sum((repaired & expected).values())
    print(f"{number:>3} | {old_overlap:>2} | {new_overlap:>2} | {sum(expected.values()):>2}")
