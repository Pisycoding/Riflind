"""
core/omr/oemer_engine.py

Реализация OMREngine на основе библиотеки `oemer` — end-to-end OMR
на нейросетях. По умолчанию инференс идёт через onnxruntime, поэтому
Java и TensorFlow НЕ требуются для базовой установки.

Установка:
    pip install oemer

Опционально (инференс через TensorFlow вместо onnxruntime):
    pip install oemer[tf]
    # и затем передавать use_tensorflow=True при создании OemerEngine

Важно:
    - Первый запуск скачивает веса моделей (~100-200 МБ) — предупреди
      пользователя, что нужен интернет при первом использовании.
    - oemer не предоставляет чистого Python API для получения объекта
      Score напрямую — консольная утилита `oemer` пишет .musicxml файл
      на диск. Поэтому мы вызываем её как подпроцесс, а не импортируем
      функции напрямую — так реализация устойчивее к внутренним
      изменениям библиотеки между версиями.
"""

from __future__ import annotations

import logging
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from core.omr.base_engine import (
    BaseOMREngine,
    OMRCancelledError,
    OMREngineNotAvailableError,
    OMRRecognitionError,
    OMRResult,
)

logger = logging.getLogger(__name__)
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_TIMESTAMP_PREFIX = re.compile(
    r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s+"
)
_PYTHON_WARNING = re.compile(r"\b([A-Za-z_]*Warning):\s*(.*)")


class OemerEngine(BaseOMREngine):
    """OMR-движок на основе библиотеки oemer.

    Args:
        timeout_seconds: Максимальное время ожидания распознавания
            одной страницы (oemer может быть медленным на CPU).
        use_tensorflow: Если True — передаёт флаг --use-tf, заставляя
            oemer использовать TensorFlow вместо onnxruntime (требует
            `pip install oemer[tf]`). По умолчанию False — используется
            onnxruntime, который проще ставится и не требует отдельной
            сборки под GPU/CUDA.
        without_deskew: Не запускать встроенное выравнивание oemer. Это нужно,
            когда изображение уже выровнено предобработкой Sheet2MIDI:
            повторный deskew способен исказить нотные линейки.
    """

    def __init__(
        self,
        timeout_seconds: int = 900,
        use_tensorflow: bool = False,
        without_deskew: bool = False,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.use_tensorflow = use_tensorflow
        self.without_deskew = without_deskew
        self._cancel_requested = threading.Event()
        self._process_lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None

    @property
    def name(self) -> str:
        return "oemer"

    def check_availability(self) -> None:
        """Проверяет, что консольная команда `oemer` доступна в PATH.

        Raises:
            OMREngineNotAvailableError: Если пакет не установлен.
        """
        if self._executable() is None and not self._bundled_oemer_available():
            raise OMREngineNotAvailableError(
                "Утилита 'oemer' не найдена в PATH.\n"
                "Установите её командой:\n"
                "    pip install oemer\n"
                "Также убедитесь, что окружение Python, в котором она "
                "установлена, совпадает с текущим интерпретатором."
            )

    def cancel(self) -> None:
        self._cancel_requested.set()
        with self._process_lock:
            process = self._process
            if process is not None and process.poll() is None:
                process.terminate()

    def recognize(
        self,
        image_path: str | Path,
        output_dir: str | Path,
    ) -> OMRResult:
        """Запускает oemer как подпроцесс и возвращает путь к MusicXML.

        Raises:
            OMREngineNotAvailableError: oemer не установлен.
            OMRRecognitionError: Процесс завершился с ошибкой или таймаутом.
        """
        self.check_availability()

        if self._cancel_requested.is_set():
            raise OMRCancelledError("Распознавание отменено.")

        image_path = Path(image_path)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        if not image_path.exists():
            raise OMRRecognitionError(f"Входное изображение не найдено: {image_path}")

        executable = self._executable()
        if executable is None:  # Защита от изменения окружения после проверки.
            raise OMREngineNotAvailableError("Команда 'oemer' больше недоступна.")

        cmd = self._recognition_command(executable, image_path, output_dir)

        logger.info("Запуск OMR (oemer): %s", " ".join(cmd))

        process_env = os.environ.copy()
        matplotlib_cache = output_dir / ".matplotlib"
        matplotlib_cache.mkdir(parents=True, exist_ok=True)
        process_env.setdefault("MPLCONFIGDIR", str(matplotlib_cache))

        process: subprocess.Popen[str] | None = None
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                env=process_env,
            )
            with self._process_lock:
                self._process = process
                if self._cancel_requested.is_set() and process.poll() is None:
                    process.terminate()
            _, stderr = process.communicate(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            if process is not None and process.poll() is None:
                process.kill()
                process.communicate()
            raise OMRRecognitionError(
                f"oemer превысил лимит времени ({self.timeout_seconds}с). "
                "Попробуйте уменьшить разрешение входного изображения."
            ) from exc
        except FileNotFoundError as exc:
            # На случай гонки: check_availability прошёл, но между вызовами
            # что-то изменилось (редкий, но реальный сценарий на CI/контейнерах).
            raise OMREngineNotAvailableError(
                "Команда 'oemer' пропала из PATH между проверкой и запуском."
            ) from exc
        finally:
            with self._process_lock:
                self._process = None

        if self._cancel_requested.is_set():
            raise OMRCancelledError("Распознавание отменено.")

        if process.returncode != 0:
            raise OMRRecognitionError(
                f"oemer завершился с кодом {process.returncode}.\n"
                f"stderr:\n{stderr.strip()[-2000:]}"
            )

        musicxml_path = self._find_output_musicxml(image_path, output_dir)
        if musicxml_path is None:
            raise OMRRecognitionError(
                "oemer завершился успешно, но выходной .musicxml файл "
                f"не найден в {output_dir}. Возможно, изменился формат "
                "именования выходных файлов в новой версии oemer."
            )

        warnings = self._extract_warnings(stderr)

        return OMRResult(
            musicxml_path=musicxml_path,
            warnings=warnings,
            engine_name=self.name,
            raw_stdout="",
        )

    # ------------------------------------------------------------------ #
    # Вспомогательные методы
    # ------------------------------------------------------------------ #

    def _recognition_command(
        self, executable: str, image_path: Path, output_dir: Path
    ) -> list[str]:
        """Build the CLI command separately so safety flags are testable."""
        cmd = self._command(executable) + [
            self._cli_path(image_path),
            "-o",
            self._cli_path(output_dir),
        ]
        if self.use_tensorflow:
            cmd.append("--use-tf")
        if self.without_deskew:
            cmd.append("-d")
        return cmd

    @staticmethod
    def _executable() -> str | None:
        """Ищет oemer в том же Python-окружении, что и приложение."""
        if getattr(sys, "frozen", False):
            return sys.executable if OemerEngine._bundled_oemer_available() else None

        script = Path(sys.executable).with_name(
            "oemer.exe" if os.name == "nt" else "oemer"
        )
        if script.is_file():
            return str(script)
        return shutil.which("oemer")

    @staticmethod
    def _command(executable: str) -> list[str]:
        """Выбирает платформенный способ запуска, не меняя Windows-путь."""
        if getattr(sys, "frozen", False):
            return [sys.executable, "--oemer-cli"]
        if sys.platform == "darwin":
            return [sys.executable, "-m", "core.omr.oemer_cli"]
        return [executable]

    @staticmethod
    def _bundled_oemer_available() -> bool:
        """Проверяет наличие встроенного пакета в автономной сборке."""
        return bool(
            getattr(sys, "frozen", False)
            and importlib.util.find_spec("oemer") is not None
        )

    @staticmethod
    def _cli_path(path: Path) -> str:
        """Передаёт oemer ASCII-путь: его cv2.imread не читает кириллицу на Windows."""
        resolved = str(path.resolve())
        if os.name != "nt" or resolved.isascii():
            return resolved

        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetShortPathNameW(
            resolved, buffer, len(buffer)
        )
        return buffer.value if 0 < length < len(buffer) else resolved

    def _find_output_musicxml(
        self, image_path: Path, output_dir: Path
    ) -> Path | None:
        """oemer добавляет .musicxml к имени файла, включая расширение.
        На Windows имя может стать коротким ASCII-алиасом (8.3).
        Ищем по маске на случай расхождений между версиями библиотеки.
        """
        expected_names = (
            f"{Path(self._cli_path(image_path)).name}.musicxml",
            f"{image_path.name}.musicxml",
            f"{image_path.stem}.musicxml",
        )
        for name in expected_names:
            expected = output_dir / name
            if expected.exists():
                return expected

        candidates = sorted(output_dir.glob("*.musicxml"))
        if candidates:
            logger.warning(
                "Ожидаемый файл %s не найден, использую первый найденный: %s",
                expected_names,
                candidates[0],
            )
            return candidates[0]

        return None

    def _extract_warnings(self, stderr: str) -> list[str]:
        """Collect warnings and collapse duplicates with varying log prefixes."""
        counts: dict[str, int] = {}
        for raw_line in stderr.splitlines():
            line = _ANSI_ESCAPE.sub("", raw_line).replace("\x00", "").strip()
            line = _TIMESTAMP_PREFIX.sub("", line).strip()
            if not line:
                continue

            python_warning = _PYTHON_WARNING.search(line)
            if python_warning:
                line = f"{python_warning.group(1)}: {python_warning.group(2).strip()}"
            elif not ("warning" in line.lower() or "warn" in line.lower()):
                continue

            counts[line] = counts.get(line, 0) + 1

        return [
            f"{message} (повторений: {count})" if count > 1 else message
            for message, count in counts.items()
        ]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    if len(sys.argv) < 2:
        print("Использование: python oemer_engine.py <изображение> [output_dir]")
        sys.exit(1)

    img = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "omr_output"

    engine = OemerEngine()
    try:
        result = engine.recognize(img, out_dir)
        print(f"MusicXML: {result.musicxml_path}")
        if result.warnings:
            print("Предупреждения:")
            for w in result.warnings:
                print(f"  - {w}")
    except OMREngineNotAvailableError as e:
        print(f"Движок недоступен: {e}")
        sys.exit(1)
    except OMRRecognitionError as e:
        print(f"Ошибка распознавания: {e}")
        sys.exit(1)
