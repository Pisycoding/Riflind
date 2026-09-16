"""
core/omr/base_engine.py

Абстрактный интерфейс для OMR-движков (Optical Music Recognition).

Позволяет GUI и остальному приложению работать с любым движком
(oemer, Audiveris, в будущем — возможно PhotoScore API и т.п.)
через единый контракт, не зная деталей реализации (паттерн Strategy).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


class OMREngineError(Exception):
    """Базовое исключение для ошибок OMR-движка."""


class OMREngineNotAvailableError(OMREngineError):
    """Движок не установлен / не найден в системе (бинарник, модель и т.п.)."""


class OMRRecognitionError(OMREngineError):
    """Сам процесс распознавания завершился ошибкой (плохой скан,
    неподдерживаемая нотация, внутренний краш движка и т.д.)."""


class OMRCancelledError(OMREngineError):
    """Распознавание остановлено пользователем."""


@dataclass
class OMRResult:
    """Результат работы OMR-движка.

    Attributes:
        musicxml_path: Путь к сгенерированному MusicXML-файлу.
        warnings: Список нефатальных предупреждений от движка
            (например: "низкая уверенность распознавания в тактах 12-15").
        engine_name: Имя движка, который выдал результат (для логов/UI).
        raw_stdout: Сырой вывод консольного процесса, если применимо
            (полезно для отладки, показывать пользователю не обязательно).
    """

    musicxml_path: Path
    warnings: list[str] = field(default_factory=list)
    engine_name: str = "unknown"
    raw_stdout: str = ""


class BaseOMREngine(ABC):
    """Абстрактный базовый класс для всех OMR-движков.

    Наследники обязаны реализовать check_availability() и recognize().
    """

    def cancel(self) -> None:
        """Останавливает текущее распознавание, если движок это поддерживает."""


    @property
    @abstractmethod
    def name(self) -> str:
        """Человекочитаемое имя движка для отображения в GUI/логах."""
        raise NotImplementedError

    @abstractmethod
    def check_availability(self) -> None:
        """Проверяет, что движок готов к работе (установлен бинарник,
        доступна Java, скачаны модели и т.д.).

        Raises:
            OMREngineNotAvailableError: Если движок недоступен, с описанием,
                чего именно не хватает и как это исправить.
        """
        raise NotImplementedError

    @abstractmethod
    def recognize(
        self,
        image_path: str | Path,
        output_dir: str | Path,
    ) -> OMRResult:
        """Распознаёт ноты на изображении и возвращает путь к MusicXML.

        Args:
            image_path: Путь к предобработанному изображению
                (см. core.image_processing.preprocessor).
            output_dir: Директория для промежуточных и выходных файлов.

        Returns:
            OMRResult с путём к MusicXML и метаданными.

        Raises:
            OMREngineNotAvailableError: Движок не готов к работе.
            OMRRecognitionError: Ошибка в процессе распознавания.
        """
        raise NotImplementedError
