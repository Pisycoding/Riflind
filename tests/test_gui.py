"""Small offscreen checks for the main user flow."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.omr.base_engine import OMREngineNotAvailableError  # noqa: E402
from core.omr.oemer_engine import OemerEngine  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402
from workers.conversion_worker import ConversionResult  # noqa: E402


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()

    def tearDown(self):
        self.window.close()

    def test_result_actions_are_hidden_until_conversion(self):
        self.assertFalse(self.window.result_card.isVisible())
        self.assertFalse(self.window.save_button.isEnabled())
        self.assertFalse(self.window.open_musicxml_button.isEnabled())
        self.assertIn("15 минут", self.window.time_hint_label.text())
        self.assertTrue(self.window.cancel_button.isHidden())
        self.assertIsNone(self.window.instrument_combo.currentData())
        self.assertTrue(self.window.clean_pdf_checkbox.isChecked())
        self.assertTrue(self.window.advanced_panel.isHidden())

    def test_advanced_settings_can_be_expanded(self):
        self.window.advanced_toggle.setChecked(True)

        self.assertFalse(self.window.advanced_panel.isHidden())
        self.assertTrue(self.window.advanced_toggle.text().endswith("▾"))

        self.window.advanced_toggle.setChecked(False)

        self.assertTrue(self.window.advanced_panel.isHidden())
        self.assertTrue(self.window.advanced_toggle.text().endswith("▸"))

    def test_pdf_page_range_is_marked_as_inclusive(self):
        self.assertEqual(
            self.window.pdf_page_label.text(),
            "Страницы PDF (включительно):",
        )

        with (
            patch("gui.main_window.get_pdf_page_count", return_value=12),
            patch(
                "gui.main_window.AudiverisEngine.check_availability",
                side_effect=OMREngineNotAvailableError,
            ),
        ):
            self.window._on_file_selected(Path("score.pdf"))

        self.assertEqual(
            self.window.pdf_page_label.text(),
            "Страницы PDF (1–12, включительно):",
        )

    def test_cancel_button_stops_active_worker(self):
        class FakeWorker:
            def __init__(self):
                self.was_cancelled = False
                self.running = True

            def isRunning(self):
                return self.running

            def cancel(self):
                self.was_cancelled = True
                self.running = False

        worker = FakeWorker()
        self.window.worker = worker
        self.window._set_ui_busy(True)

        self.assertFalse(self.window.cancel_button.isHidden())
        self.assertTrue(self.window.convert_button.isHidden())
        self.window._on_cancel_clicked()

        self.assertTrue(worker.was_cancelled)
        self.assertFalse(self.window.cancel_button.isEnabled())
        self.assertEqual(self.window.cancel_button.text(), "Отменяем...")

    def test_missing_audiveris_falls_back_to_oemer(self):
        audiveris_index = self.window.engine_combo.findData("audiveris")
        self.window.engine_combo.setCurrentIndex(audiveris_index)

        with (
            patch(
                "gui.main_window.AudiverisEngine.check_availability",
                side_effect=OMREngineNotAvailableError("not installed"),
            ),
            patch("gui.main_window.OemerEngine.check_availability"),
        ):
            message = self.window._select_available_engine()

        self.assertIsInstance(self.window.omr_engine, OemerEngine)
        self.assertEqual(self.window.engine_combo.currentData(), "oemer")
        self.assertIn("не установлен", message)

    def test_success_shows_review_flow_and_warning(self):
        result = ConversionResult(
            Path("result.mid"), Path("result.musicxml"), ["Проверьте такт 4."]
        )
        self.window._on_conversion_success(result)
        self.assertFalse(self.window.result_card.isHidden())
        self.assertTrue(self.window.save_button.isEnabled())
        self.assertTrue(self.window.open_musicxml_button.isEnabled())
        self.assertIn("Проверьте такт 4", self.window.review_summary.toPlainText())

    def test_open_review_explains_saving_edits_and_exporting_midi(self):
        self.window._last_result = ConversionResult(
            Path("result.mid"), Path("result.musicxml"), []
        )
        with (
            patch.object(
                self.window, "_save_musicxml", return_value=Path("review.musicxml")
            ),
            patch("gui.main_window.open_for_review", return_value="MuseScore"),
        ):
            self.window._on_open_musicxml_clicked()

        status = self.window.status_label.text()
        self.assertIn("Ctrl+S", status)
        self.assertIn("экспортируйте его отдельно", status)

    def test_text_remains_dark_with_system_dark_palette(self):
        original_palette = self.app.palette()
        dark_palette = QPalette(original_palette)
        dark_palette.setColor(QPalette.ColorRole.Window, QColor("#1E1E1E"))
        dark_palette.setColor(QPalette.ColorRole.WindowText, QColor("#FFFFFF"))
        dark_palette.setColor(QPalette.ColorRole.Base, QColor("#1E1E1E"))
        dark_palette.setColor(QPalette.ColorRole.Text, QColor("#FFFFFF"))
        dark_palette.setColor(QPalette.ColorRole.ButtonText, QColor("#FFFFFF"))

        try:
            self.app.setPalette(dark_palette)
            themed_window = MainWindow()
            themed_window.ensurePolished()

            self.assertEqual(
                themed_window.pdf_pages_edit.palette()
                .color(QPalette.ColorRole.Text)
                .name(),
                "#172033",
            )
            self.assertEqual(
                themed_window.convert_button.palette()
                .color(QPalette.ColorRole.ButtonText)
                .name(),
                "#ffffff",
            )
        finally:
            themed_window.close()
            self.app.setPalette(original_palette)


if __name__ == "__main__":
    unittest.main()
