"""Conservative detection and masking of non-musical page areas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from core.image_processing.preprocessor import ImageLoadError, ImagePreprocessingError


@dataclass(frozen=True)
class MusicRegionCleanupResult:
    """Result of a safe music-region cleanup attempt.

    ``box`` uses Pillow/OpenCV-style coordinates: left, top, right, bottom.
    It is ``None`` when system detection was not confident enough. The page
    canvas is deliberately preserved so OMR sees the original note scale.
    """

    path: Path
    cleaned: bool
    box: tuple[int, int, int, int] | None = None
    system_count: int = 0


def _read_grayscale(path: Path) -> np.ndarray:
    if not path.is_file():
        raise ImageLoadError(f"Файл не найден: {path}")
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    except Exception as exc:  # pragma: no cover - backend-specific failures
        raise ImageLoadError(f"Ошибка чтения файла {path}: {exc}") from exc
    if image is None:
        raise ImageLoadError(f"OpenCV не смог декодировать изображение: {path}")
    return image


def detect_music_vertical_bounds(image: np.ndarray) -> tuple[int, int, int] | None:
    """Return top, bottom and detected system count, or ``None``.

    Only vertical bounds are detected. Horizontal masking is avoided because
    instrument names and notes with ledger lines may extend beyond the usual
    staff width.
    """
    if image.ndim != 2 or image.size == 0:
        return None
    height, width = image.shape
    if height < 200 or width < 200:
        return None

    _, ink = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)

    # A complete system is a wide, dense horizontal band. Joining nearby ink
    # works better than searching for five pristine staff lines: noteheads,
    # stems and old scan defects often break those lines into many fragments.
    joined = cv2.morphologyEx(
        ink,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, width // 19), 3)),
    )
    joined = cv2.dilate(
        joined,
        cv2.getStructuringElement(cv2.MORPH_RECT, (9, 7)),
    )
    contours, _ = cv2.findContours(
        joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    wide_bands = sorted(
        (cv2.boundingRect(contour) for contour in contours),
        key=lambda box: box[1],
    )
    wide_bands = [
        box
        for box in wide_bands
        if box[2] >= width * 0.55
        and box[3] <= height * 0.25
    ]
    systems: list[tuple[int, int, int, int]] = []
    for box in wide_bands:
        if systems and box[1] <= systems[-1][1] + systems[-1][3] + 5:
            left = min(systems[-1][0], box[0])
            top = systems[-1][1]
            right = max(systems[-1][0] + systems[-1][2], box[0] + box[2])
            bottom = max(systems[-1][1] + systems[-1][3], box[1] + box[3])
            systems[-1] = (left, top, right - left, bottom - top)
        else:
            systems.append(box)
    systems = [box for box in systems if box[3] >= max(14, height * 0.025)]
    if len(systems) < 2:
        return None

    margin = max(10, round(height * 0.006))
    # Enter the first detected band slightly instead of keeping space above it.
    # Dense title/tempo text can touch the band through a slur; preserving that
    # text is worse for pitch recognition than trimming the very top of a slur.
    top_trim = max(8, round(height * 0.005))
    top = min(height, systems[0][1] + top_trim)
    last = systems[-1]
    bottom = min(height, last[1] + last[3] + margin)

    # Reject tiny or nearly unchanged regions: the former is dangerous, while
    # the latter creates another file without removing meaningful noise.
    crop_height = bottom - top
    if crop_height < height * 0.35 or crop_height > height * 0.97:
        return None
    return top, bottom, len(systems)


def clean_music_region(
    input_path: str | Path,
    output_path: str | Path,
) -> MusicRegionCleanupResult:
    """Mask page headers/footers when system detection is confident.

    The output keeps the original dimensions: physically cropping a page
    changes the apparent note scale during oemer's internal normalization and
    can reduce pitch accuracy. If no safe bounds are found, the original pixels
    are written unchanged.
    """
    source = Path(input_path)
    destination = Path(output_path)
    image = _read_grayscale(source)
    bounds = detect_music_vertical_bounds(image)

    if bounds is None:
        result = image
        cleaned = False
        box = None
        system_count = 0
    else:
        top, bottom, system_count = bounds
        result = np.full_like(image, 255)
        result[top:bottom, :] = image[top:bottom, :]
        cleaned = True
        box = (0, top, image.shape[1], bottom)

    destination.parent.mkdir(parents=True, exist_ok=True)
    success, encoded = cv2.imencode(destination.suffix or ".png", result)
    if not success:
        raise ImagePreprocessingError(
            f"Не удалось закодировать очищенную страницу: {destination}"
        )
    try:
        destination.write_bytes(encoded.tobytes())
    except OSError as exc:
        raise ImagePreprocessingError(
            f"Не удалось сохранить очищенную страницу {destination}: {exc}"
        ) from exc

    return MusicRegionCleanupResult(destination, cleaned, box, system_count)
