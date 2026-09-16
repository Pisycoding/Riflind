"""
core/image_processing/preprocessor.py

Модуль предобработки фотографий/сканов нотных листов перед подачей
в OMR-движок (oemer / Audiveris).

Пайплайн:
    1. Загрузка и валидация изображения.
    2. Перевод в градации серого.
    3. Коррекция яркости/контраста (CLAHE).
    4. Удаление шума (Non-local Means / медианный фильтр).
    5. Адаптивная бинаризация (Ч/Б, чёрные ноты на белом фоне).
    6. Выравнивание угла наклона (deskew) по преобладающим горизонталям
       (нотным линейкам).
    7. Сохранение результата.

Зависимости:
    pip install opencv-python numpy
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class ImagePreprocessingError(Exception):
    """Базовое исключение для ошибок предобработки изображения."""


class ImageLoadError(ImagePreprocessingError):
    """Не удалось загрузить/прочитать файл изображения."""


class ImageValidationError(ImagePreprocessingError):
    """Изображение загружено, но не проходит базовую валидацию."""


@dataclass(frozen=True)
class PreprocessConfig:
    """Параметры пайплайна предобработки.

    Attributes:
        clahe_clip_limit: Порог контрастности для CLAHE.
        clahe_tile_grid_size: Размер сетки тайлов для CLAHE.
        denoise_strength: Сила подавления шума (Non-local Means, h-параметр).
        adaptive_block_size: Размер окна адаптивной бинаризации (нечётное число).
        adaptive_c: Константа вычитания в адаптивной бинаризации.
        deskew_enabled: Включить ли автоматическое выравнивание угла наклона.
        max_deskew_angle: Максимальный угол (градусы), который считаем
            допустимым для авто-коррекции (защита от ложных срабатываний).
        target_max_dimension: Если задано — изображение масштабируется так,
            чтобы наибольшая сторона не превышала это значение (px).
    """

    clahe_clip_limit: float = 2.0
    clahe_tile_grid_size: tuple[int, int] = (8, 8)
    denoise_strength: float = 10.0
    adaptive_block_size: int = 35
    adaptive_c: int = 15
    deskew_enabled: bool = True
    max_deskew_angle: float = 15.0
    target_max_dimension: int | None = 3000


class SheetMusicPreprocessor:
    """Инкапсулирует пайплайн предобработки скана нот."""

    def __init__(self, config: PreprocessConfig | None = None) -> None:
        self.config = config or PreprocessConfig()

    # ------------------------------------------------------------------ #
    # Публичный API
    # ------------------------------------------------------------------ #

    def process(self, input_path: str | Path) -> np.ndarray:
        """Полный пайплайн: загрузка → предобработка → бинарное изображение.

        Args:
            input_path: Путь к исходному изображению (jpg/png/tiff/bmp).

        Returns:
            Бинаризованное изображение (np.ndarray, dtype=uint8, 1 канал),
            готовое к передаче в OMR-движок.

        Raises:
            ImageLoadError: Файл не найден или не может быть прочитан OpenCV.
            ImageValidationError: Изображение слишком маленькое / повреждено.
        """
        image = self._load_image(input_path)
        image = self._validate(image)
        image = self._resize_if_needed(image)

        gray = self._to_grayscale(image)
        gray = self._equalize_brightness(gray)
        denoised = self._denoise(gray)
        binary = self._binarize(denoised)

        if self.config.deskew_enabled:
            binary = self._deskew(binary)

        return binary

    def process_and_save(
        self, input_path: str | Path, output_path: str | Path
    ) -> Path:
        """Выполняет process() и сохраняет результат на диск.

        Args:
            input_path: Путь к исходному изображению.
            output_path: Куда сохранить обработанное изображение.

        Returns:
            Path к сохранённому файлу.

        Raises:
            ImagePreprocessingError: При ошибке обработки.
            OSError: Если не удалось записать файл (нет прав, диск полон и т.д.)
        """
        result = self.process(input_path)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # cv2.imwrite() не умеет корректно писать файлы по путям с
        # не-ASCII символами на Windows (кириллица, например) — тихо
        # проваливается или пишет мимо. Обходим это так же, как при
        # чтении: кодируем изображение в память, пишем байты через
        # обычную Python-запись файла, которая юникод-пути обрабатывает
        # штатно.
        success, encoded = cv2.imencode(output_path.suffix, result)
        if not success:
            raise OSError(
                f"Не удалось закодировать изображение для сохранения "
                f"в формат {output_path.suffix}"
            )

        try:
            output_path.write_bytes(encoded.tobytes())
        except OSError as exc:
            raise OSError(
                f"Не удалось сохранить изображение в {output_path}: {exc}"
            ) from exc

        logger.info("Обработанное изображение сохранено: %s", output_path)
        return output_path

    # ------------------------------------------------------------------ #
    # Внутренние шаги пайплайна
    # ------------------------------------------------------------------ #

    def _load_image(self, input_path: str | Path) -> np.ndarray:
        path = Path(input_path)
        if not path.exists():
            raise ImageLoadError(f"Файл не найден: {path}")

        # imread возвращает None вместо исключения при ошибке чтения —
        # это частая причина "тихих" падений, поэтому проверяем явно.
        # IMREAD_COLOR гарантирует 3-канальное изображение на входе,
        # даже если исходник уже ч/б.
        try:
            data = np.fromfile(str(path), dtype=np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        except Exception as exc:  # повреждённый файл, неверный формат и т.п.
            raise ImageLoadError(f"Ошибка чтения файла {path}: {exc}") from exc

        if image is None:
            raise ImageLoadError(
                f"OpenCV не смог декодировать изображение: {path}. "
                "Проверьте, что формат поддерживается (jpg/png/bmp/tiff)."
            )
        return image

    def _validate(self, image: np.ndarray) -> np.ndarray:
        h, w = image.shape[:2]
        min_dimension = 200
        if h < min_dimension or w < min_dimension:
            raise ImageValidationError(
                f"Изображение слишком маленькое ({w}x{h}px). "
                f"Минимальный размер стороны: {min_dimension}px."
            )
        if image.size == 0:
            raise ImageValidationError("Пустое изображение (0 байт данных).")
        return image

    def _resize_if_needed(self, image: np.ndarray) -> np.ndarray:
        target = self.config.target_max_dimension
        if target is None:
            return image

        h, w = image.shape[:2]
        longest_side = max(h, w)
        if longest_side <= target:
            return image

        scale = target / longest_side
        new_size = (int(w * scale), int(h * scale))
        logger.debug("Масштабирование изображения %sx%s -> %s", w, h, new_size)
        return cv2.resize(image, new_size, interpolation=cv2.INTER_AREA)

    def _to_grayscale(self, image: np.ndarray) -> np.ndarray:
        if len(image.shape) == 2:
            return image
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    def _equalize_brightness(self, gray: np.ndarray) -> np.ndarray:
        """Выравнивает неравномерную яркость (тени от сгиба книги,
        неравномерное освещение при фотосъёмке) через CLAHE —
        адаптивную гистограммную эквализацию.
        """
        clahe = cv2.createCLAHE(
            clipLimit=self.config.clahe_clip_limit,
            tileGridSize=self.config.clahe_tile_grid_size,
        )
        return clahe.apply(gray)

    def _denoise(self, gray: np.ndarray) -> np.ndarray:
        """Non-local Means denoising — хорошо убирает шум камеры/сканера,
        сохраняя тонкие линии нотного стана и штили нот.
        """
        return cv2.fastNlMeansDenoising(
            gray,
            h=self.config.denoise_strength,
            templateWindowSize=7,
            searchWindowSize=21,
        )

    def _binarize(self, gray: np.ndarray) -> np.ndarray:
        """Адаптивная бинаризация: устойчива к неравномерному освещению
        лучше, чем глобальный порог Отсу, что важно для фото на телефон.
        """
        block_size = self.config.adaptive_block_size
        if block_size % 2 == 0:
            block_size += 1  # blockSize обязан быть нечётным

        return cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            blockSize=block_size,
            C=self.config.adaptive_c,
        )

    def _deskew(self, binary: np.ndarray) -> np.ndarray:
        """Выравнивает угол наклона листа, опираясь на минимальный
        охватывающий прямоугольник тёмных пикселей (нот/линеек).

        Если вычисленный угол превышает max_deskew_angle — считаем это
        ложным срабатыванием (например, изображение с преобладанием
        текста, а не пятилинейной нотации) и не трогаем изображение.
        """
        # Инвертируем: нам нужны белые объекты на чёрном фоне для minAreaRect
        inverted = cv2.bitwise_not(binary)
        coords = cv2.findNonZero(inverted)

        if coords is None:
            logger.warning("Deskew пропущен: не найдено объектов на изображении.")
            return binary

        angle = cv2.minAreaRect(coords)[-1]

        # В разных версиях OpenCV угол лежит в [-90, 0) или [0, 90).
        # Приводим оба варианта к отклонению от горизонтали [-45, 45).
        angle = (angle + 45) % 90 - 45

        if abs(angle) > self.config.max_deskew_angle:
            logger.warning(
                "Deskew пропущен: вычисленный угол %.2f° превышает лимит %.2f°",
                angle,
                self.config.max_deskew_angle,
            )
            return binary

        if abs(angle) < 0.1:
            return binary  # угол пренебрежимо мал, поворот не нужен

        h, w = binary.shape[:2]
        center = (w // 2, h // 2)
        rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)

        rotated = cv2.warpAffine(
            binary,
            rotation_matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=255,  # белый фон вместо чёрного после поворота
        )
        logger.debug("Deskew применён, угол коррекции: %.2f°", angle)
        return rotated


def preprocess_sheet_music(
    input_path: str | Path,
    output_path: str | Path | None = None,
    config: PreprocessConfig | None = None,
) -> np.ndarray:
    """Удобная функция-обёртка для быстрого вызова без создания класса вручную.

    Args:
        input_path: Путь к исходному изображению.
        output_path: Если указан — результат также сохраняется по этому пути.
        config: Кастомные параметры пайплайна (опционально).

    Returns:
        Обработанное бинарное изображение как np.ndarray.

    Example:
        >>> result = preprocess_sheet_music("scan.jpg", "scan_clean.png")
    """
    processor = SheetMusicPreprocessor(config)
    if output_path is not None:
        processor.process_and_save(input_path, output_path)
        return processor.process(input_path)  # для консистентности возврата
    return processor.process(input_path)


if __name__ == "__main__":
    # Быстрый ручной тест модуля.
    logging.basicConfig(level=logging.DEBUG)

    import sys

    if len(sys.argv) < 2:
        print("Использование: python preprocessor.py <входное_фото> [выходной_файл]")
        sys.exit(1)

    in_path = sys.argv[1]
    out_path = sys.argv[2] if len(sys.argv) > 2 else "preprocessed_output.png"

    try:
        preprocess_sheet_music(in_path, out_path)
        print(f"Готово: {out_path}")
    except ImagePreprocessingError as e:
        print(f"Ошибка предобработки: {e}")
        sys.exit(1)
