"""Tests for conservative masking of non-musical PDF page areas."""

import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from core.image_processing.music_region import clean_music_region


def write_png(path: Path, image: np.ndarray) -> None:
    success, encoded = cv2.imencode(".png", image)
    if not success:
        raise AssertionError("OpenCV failed to encode synthetic test image")
    path.write_bytes(encoded.tobytes())


class MusicRegionCleanupTests(unittest.TestCase):
    def test_header_is_removed_when_two_staves_are_detected(self):
        image = np.full((420, 640), 255, dtype=np.uint8)
        cv2.putText(
            image,
            "LARGE SCORE TITLE",
            (80, 42),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.9,
            0,
            2,
        )
        for staff_top in (130, 285):
            for offset in range(0, 41, 10):
                cv2.line(
                    image,
                    (35, staff_top + offset),
                    (605, staff_top + offset),
                    0,
                    1,
                )

        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.png"
            target = Path(temp) / "cleaned.png"
            write_png(source, image)

            result = clean_music_region(source, target)
            cleaned = cv2.imdecode(
                np.fromfile(str(target), dtype=np.uint8), cv2.IMREAD_GRAYSCALE
            )

        self.assertTrue(result.cleaned)
        self.assertEqual(result.system_count, 2)
        self.assertIsNotNone(result.box)
        self.assertGreater(result.box[1], 42)
        self.assertEqual(cleaned.shape, image.shape)
        self.assertTrue(np.all(cleaned[: result.box[1], :] == 255))
        self.assertTrue(np.any(cleaned[result.box[1] :, :] < 255))

    def test_uncertain_page_is_copied_without_cropping(self):
        image = np.full((300, 400), 255, dtype=np.uint8)
        cv2.putText(image, "TEXT", (40, 80), cv2.FONT_HERSHEY_SIMPLEX, 1, 0, 2)

        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source.png"
            target = Path(temp) / "result.png"
            write_png(source, image)
            result = clean_music_region(source, target)
            copied = cv2.imdecode(
                np.fromfile(str(target), dtype=np.uint8), cv2.IMREAD_GRAYSCALE
            )

        self.assertFalse(result.cleaned)
        self.assertIsNone(result.box)
        self.assertEqual(copied.shape, image.shape)


if __name__ == "__main__":
    unittest.main()
