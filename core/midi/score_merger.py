"""Join consecutive OMR pages into one music21 score."""

from __future__ import annotations

from copy import deepcopy

from music21 import stream


class ScoreMergeError(Exception):
    """OMR pages have incompatible score structures."""


def merge_scores(scores: list[stream.Score]) -> stream.Score:
    if not scores:
        raise ScoreMergeError("Нет распознанных страниц для объединения.")

    merged = deepcopy(scores[0])
    for score in scores[1:]:
        if len(merged.parts) != len(score.parts):
            raise ScoreMergeError(
                "На страницах распознано разное число партий. "
                "Попробуйте обработать страницы по отдельности."
            )
        for target, source in zip(merged.parts, score.parts):
            number = len(target.getElementsByClass(stream.Measure)) + 1
            for measure in source.getElementsByClass(stream.Measure):
                added = deepcopy(measure)
                added.number = number
                target.append(added)
                number += 1
    return merged
