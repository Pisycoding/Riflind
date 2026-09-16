"""Checks for the safe MusicXML review workflow."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.music_review import normalized_musicxml_target, open_for_review


class MusicReviewTests(unittest.TestCase):
    def test_save_target_keeps_uncompressed_musicxml_format(self):
        source = Path("recognized.musicxml")
        self.assertEqual(
            normalized_musicxml_target(source, Path("edited.mxl")),
            Path("edited.musicxml"),
        )

    def test_save_target_keeps_compressed_mxl_format(self):
        source = Path("recognized.mxl")
        self.assertEqual(
            normalized_musicxml_target(source, Path("edited.musicxml")),
            Path("edited.mxl"),
        )

    def test_editor_receives_existing_absolute_path(self):
        with tempfile.TemporaryDirectory() as temp:
            score = Path(temp) / "score.musicxml"
            score.write_text("<score-partwise/>", encoding="utf-8")
            with patch(
                "core.music_review.find_musescore_executable",
                return_value=Path("/opt/MuseScore"),
            ), patch("core.music_review.subprocess.Popen") as popen:
                self.assertEqual(open_for_review(score), "MuseScore")
            self.assertEqual(popen.call_args.args[0][1], str(score.resolve()))


if __name__ == "__main__":
    unittest.main()
