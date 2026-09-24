import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from core.omr.oemer_engine import OemerEngine


class OemerPlatformTests(unittest.TestCase):
    def test_macos_uses_cpu_compatibility_runner(self):
        with patch("core.omr.oemer_engine.sys.platform", "darwin"):
            command = OemerEngine._command("/unused/oemer")

        self.assertEqual(
            command,
            [sys.executable, "-m", "core.omr.oemer_cli"],
        )

    def test_windows_keeps_native_oemer_command(self):
        with (
            patch("core.omr.oemer_engine.sys.platform", "win32"),
            patch("core.omr.oemer_engine.sys.frozen", False, create=True),
        ):
            command = OemerEngine._command(r"C:\venv\Scripts\oemer.exe")

        self.assertEqual(command, [r"C:\venv\Scripts\oemer.exe"])

    def test_frozen_app_runs_embedded_oemer_through_itself(self):
        with (
            patch("core.omr.oemer_engine.sys.frozen", True, create=True),
            patch("core.omr.oemer_engine.sys.executable", "/Applications/Sheet2MIDI"),
        ):
            command = OemerEngine._command("/unused/oemer")

        self.assertEqual(
            command,
            ["/Applications/Sheet2MIDI", "--oemer-cli"],
        )

    def test_preprocessed_input_disables_second_deskew(self):
        engine = OemerEngine(without_deskew=True)
        with patch.object(engine, "_cli_path", side_effect=lambda path: str(path)):
            command = engine._recognition_command(
                "/unused/oemer", Path("input.png"), Path("output")
            )

        self.assertEqual(command[-1], "-d")

    def test_extract_warnings_collapses_repeated_python_warnings(self):
        engine = OemerEngine()
        stderr = (
            "2026-09-24 12:00:00 C:\\a.py:10: UserWarning: noisy input\n"
            "2026-09-24 12:00:01 C:\\b.py:42: UserWarning: noisy input\n"
            "2026-09-24 12:00:02 RuntimeWarning: separate issue\n"
            "ordinary progress output\n"
        )

        self.assertEqual(
            engine._extract_warnings(stderr),
            [
                "UserWarning: noisy input (повторений: 2)",
                "RuntimeWarning: separate issue",
            ],
        )

    def test_extract_warnings_strips_ansi_and_collapses_duplicates(self):
        engine = OemerEngine()
        stderr = "\x1b[33mCUDA warning: CPU fallback\x1b[0m\nCUDA warning: CPU fallback"

        self.assertEqual(
            engine._extract_warnings(stderr),
            ["CUDA warning: CPU fallback (повторений: 2)"],
        )


if __name__ == "__main__":
    unittest.main()
