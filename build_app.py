"""Build a native, double-clickable Sheet2MIDI application with PyInstaller."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent


def main() -> int:
    if sys.version_info[:2] != (3, 12):
        print("Для сборки Sheet2MIDI требуется Python 3.12.", file=sys.stderr)
        return 2

    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller не найден. Установите requirements-build.txt в .venv.",
            file=sys.stderr,
        )
        return 2

    if sys.platform == "darwin":
        platform_dir = "macOS"
    elif sys.platform == "win32":
        platform_dir = "Windows"
    else:
        print(
            "Поддерживаются только сборки для macOS и Windows.",
            file=sys.stderr,
        )
        return 2
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(PROJECT_DIR / "dist" / platform_dir),
        str(PROJECT_DIR / "Sheet2MIDI.spec"),
    ]
    build_env = os.environ.copy()
    build_env["PYINSTALLER_CONFIG_DIR"] = str(
        PROJECT_DIR / ".cache" / "pyinstaller"
    )
    build_env["MPLCONFIGDIR"] = str(PROJECT_DIR / ".cache" / "matplotlib")
    return subprocess.run(
        command,
        cwd=PROJECT_DIR,
        env=build_env,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
