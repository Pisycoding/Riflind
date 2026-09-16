"""Audiveris adapter for images and selected pages of a PDF score."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
from pathlib import Path

from core.omr.base_engine import (
    BaseOMREngine,
    OMRCancelledError,
    OMREngineNotAvailableError,
    OMRRecognitionError,
    OMRResult,
)


class AudiverisEngine(BaseOMREngine):
    def __init__(self, executable: str | Path | None = None, timeout_seconds: int = 900):
        self.executable = Path(executable) if executable else None
        self.timeout_seconds = timeout_seconds
        self._cancel_requested = threading.Event()
        self._process_lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    @property
    def name(self) -> str:
        return "Audiveris"

    def _find_executable(self) -> Path | None:
        candidates = [
            self.executable,
            Path(os.environ["AUDIVERIS_PATH"]) if os.environ.get("AUDIVERIS_PATH") else None,
            Path(__file__).resolve().parents[2]
            / ".local-tools"
            / "Audiveris.app"
            / "Contents"
            / "MacOS"
            / "Audiveris",
            Path(__file__).resolve().parents[2]
            / ".local-tools"
            / "Audiveris-portable"
            / "Audiveris"
            / "Audiveris.exe",
            Path(r"C:\Program Files\Audiveris\Audiveris.exe"),
            Path("/Applications/Audiveris.app/Contents/MacOS/Audiveris"),
            Path("/Applications/Audiveris.app/Contents/MacOS/audiveris"),
        ]
        for candidate in candidates:
            if candidate is not None and candidate.is_file():
                return candidate
        found = shutil.which("Audiveris") or shutil.which("audiveris")
        return Path(found) if found else None

    def check_availability(self) -> None:
        if self._find_executable() is None:
            raise OMREngineNotAvailableError(
                "Audiveris не найден. Установите его с официальной страницы "
                "https://github.com/Audiveris/audiveris/releases или выберите oemer. "
                "На macOS приложение также ищется в "
                ".local-tools/Audiveris.app внутри проекта."
            )

    def cancel(self) -> None:
        self._cancel_requested.set()
        with self._process_lock:
            process = self._process
            if process is not None and process.poll() is None:
                process.terminate()

    def recognize(self, image_path: str | Path, output_dir: str | Path) -> OMRResult:
        return self._run(Path(image_path), Path(output_dir), [])

    def recognize_pdf(
        self, pdf_path: str | Path, output_dir: str | Path, page_numbers: list[int]
    ) -> OMRResult:
        if not page_numbers:
            raise OMRRecognitionError("Не выбраны страницы PDF.")
        sorted_pages = sorted(set(page_numbers))
        ranges: list[str] = []
        start = end = sorted_pages[0]
        for number in sorted_pages[1:]:
            if number == end + 1:
                end = number
            else:
                ranges.append(str(start) if start == end else f"{start}-{end}")
                start = end = number
        ranges.append(str(start) if start == end else f"{start}-{end}")
        return self._run(Path(pdf_path), Path(output_dir), ["-sheets", *ranges])

    def _run(
        self, input_path: Path, output_dir: Path, selection_args: list[str]
    ) -> OMRResult:
        if self._cancel_requested.is_set():
            raise OMRCancelledError("Распознавание отменено.")

        executable = self._find_executable()
        if executable is None:
            self.check_availability()
            raise AssertionError("check_availability should have raised")
        if not input_path.is_file():
            raise OMRRecognitionError(f"Файл не найден: {input_path}")
        output_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(executable),
            "-batch",
            "-export",
            "-save",
            *selection_args,
            "-output",
            str(output_dir.resolve()),
            "--",
            str(input_path.resolve()),
        ]
        process_env = os.environ.copy()
        local_tessdata = (
            Path(__file__).resolve().parents[2]
            / ".local-tools"
            / "audiveris-tessdata"
        )
        if local_tessdata.is_dir():
            process_env["TESSDATA_PREFIX"] = str(local_tessdata)
        process: subprocess.Popen[str] | None = None
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                env=process_env,
            )
            with self._process_lock:
                self._process = process
                if self._cancel_requested.is_set() and process.poll() is None:
                    process.terminate()
            stdout, _ = process.communicate(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            if process is not None and process.poll() is None:
                process.kill()
                process.communicate()
            raise OMRRecognitionError(
                f"Audiveris не завершил распознавание за {self.timeout_seconds} секунд."
            ) from exc
        except OSError as exc:
            raise OMRRecognitionError(f"Не удалось запустить Audiveris: {exc}") from exc
        finally:
            with self._process_lock:
                self._process = None

        if self._cancel_requested.is_set():
            raise OMRCancelledError("Распознавание отменено.")

        candidates = sorted(output_dir.glob("*.mxl"))
        candidates += sorted(output_dir.glob("*.musicxml"))
        if process.returncode != 0 or not candidates:
            raise OMRRecognitionError(
                f"Audiveris завершился с кодом {process.returncode}. "
                f"Последние сообщения: {stdout[-2000:]}"
            )
        return OMRResult(
            musicxml_path=candidates[0],
            warnings=[line for line in stdout.splitlines() if "WARN" in line][-10:],
            engine_name=self.name,
            raw_stdout=stdout[-4000:],
        )
