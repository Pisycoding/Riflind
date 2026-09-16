"""Read selected PDF pages and render them as images for OMR."""

from __future__ import annotations

import re
from pathlib import Path

import pypdfium2 as pdfium


class PDFPageError(Exception):
    """The PDF cannot be read or the page selection is invalid."""


def get_pdf_page_count(path: str | Path) -> int:
    source = Path(path)
    try:
        # PDFium's Windows path handling is unreliable with Cyrillic filenames.
        with pdfium.PdfDocument(source.read_bytes()) as document:
            return len(document)
    except Exception as exc:
        raise PDFPageError(f"Не удалось открыть PDF: {exc}") from exc


def parse_page_selection(spec: str, page_count: int, max_pages: int = 10) -> list[int]:
    """Parse one-based page numbers such as ``3-4, 7``."""
    pages: set[int] = set()
    for token in spec.split(","):
        token = token.strip()
        if not token:
            raise PDFPageError("Укажите страницы PDF, например: 3-4")
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", token)
        if match is None:
            raise PDFPageError("Неверный формат страниц. Пример: 3-4, 7")
        start = int(match.group(1))
        end = int(match.group(2) or start)
        if start < 1 or end < start or end > page_count:
            raise PDFPageError(f"Выберите страницы от 1 до {page_count}.")
        if end - start + 1 > max_pages:
            raise PDFPageError(f"За один раз можно выбрать до {max_pages} страниц.")
        pages.update(range(start, end + 1))
        if len(pages) > max_pages:
            raise PDFPageError(f"За один раз можно выбрать до {max_pages} страниц.")
    return sorted(pages)


def render_pdf_pages(
    path: str | Path,
    page_numbers: list[int],
    output_dir: str | Path,
    dpi: int = 180,
) -> list[Path]:
    source = Path(path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    rendered: list[Path] = []
    try:
        with pdfium.PdfDocument(source.read_bytes()) as document:
            for number in page_numbers:
                if number < 1 or number > len(document):
                    raise PDFPageError(f"Страница {number} отсутствует в PDF.")
                page = document[number - 1]
                try:
                    bitmap = page.render(scale=dpi / 72)
                    try:
                        output = destination / f"page_{number:03d}.png"
                        bitmap.to_pil().save(output)
                        rendered.append(output)
                    finally:
                        bitmap.close()
                finally:
                    page.close()
    except PDFPageError:
        raise
    except Exception as exc:
        raise PDFPageError(f"Не удалось подготовить страницы PDF: {exc}") from exc
    return rendered
