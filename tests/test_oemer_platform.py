import sys
import unittest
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
        with patch("core.omr.oemer_engine.sys.platform", "win32"):
            command = OemerEngine._command(r"C:\venv\Scripts\oemer.exe")

        self.assertEqual(command, [r"C:\venv\Scripts\oemer.exe"])


if __name__ == "__main__":
    unittest.main()
