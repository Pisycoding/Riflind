"""Utilities for saving OMR output safely and opening it in a score editor."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


class ScoreEditorLaunchError(Exception):
    """A score editor or the operating-system opener could not be started."""


MUSICXML_SUFFIXES = {".musicxml", ".xml", ".mxl"}


def normalized_musicxml_target(source: Path, requested: Path) -> Path:
    """Keep the source format when saving so an XML file is never mislabeled MXL."""
    source_suffix = source.suffix.lower()
    suffix = source_suffix if source_suffix in MUSICXML_SUFFIXES else ".musicxml"
    if requested.suffix.lower() != suffix:
        requested = requested.with_suffix(suffix)
    return requested


def find_musescore_executable() -> Path | None:
    """Find common MuseScore installations on Windows, macOS and Linux."""
    candidates: list[Path] = []
    configured = os.environ.get("MUSESCORE_PATH")
    if configured:
        candidates.append(Path(configured).expanduser())

    candidates.extend(
        [
            Path(r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe"),
            Path(r"C:\Program Files\MuseScore 3\bin\MuseScore3.exe"),
            Path("/Applications/MuseScore 4.app/Contents/MacOS/mscore"),
            Path("/Applications/MuseScore 4.app/Contents/MacOS/MuseScore 4"),
            Path("/Applications/MuseScore 3.app/Contents/MacOS/mscore"),
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    for command in (
        "MuseScore4",
        "mscore4",
        "MuseScore3",
        "mscore3",
        "musescore",
        "mscore",
    ):
        found = shutil.which(command)
        if found:
            return Path(found)
    return None


def open_for_review(path: str | Path) -> str:
    """Open a persistent MusicXML file in MuseScore or the default desktop app.

    Returns a short description of the application used. The process is detached
    from Sheet2MIDI so closing the main window does not close the editor.
    """
    score_path = Path(path).resolve()
    if not score_path.is_file():
        raise ScoreEditorLaunchError(f"Файл нот не найден: {score_path}")

    executable = find_musescore_executable()
    try:
        if executable is not None:
            subprocess.Popen(  # noqa: S603 - executable is resolved locally
                [str(executable), str(score_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return "MuseScore"

        if sys.platform == "darwin":
            subprocess.Popen(
                ["/usr/bin/open", str(score_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        elif os.name == "nt":
            os.startfile(score_path)  # type: ignore[attr-defined]
        else:
            opener = shutil.which("xdg-open")
            if opener is None:
                raise ScoreEditorLaunchError(
                    "MuseScore не найден. Установите его или задайте MUSESCORE_PATH."
                )
            subprocess.Popen(
                [opener, str(score_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        return "приложение по умолчанию"
    except (OSError, subprocess.SubprocessError) as exc:
        raise ScoreEditorLaunchError(
            f"Не удалось открыть ноты. Откройте файл вручную: {score_path}"
        ) from exc

