import tempfile
import unittest
from pathlib import Path

from workers.conversion_worker import ConversionWorker


class FakeEngine:
    name = "fake"

    def __init__(self):
        self.was_cancelled = False

    def cancel(self):
        self.was_cancelled = True


class WorkerCancellationTests(unittest.TestCase):
    def test_cancel_interrupts_worker_and_engine(self):
        engine = FakeEngine()
        with tempfile.TemporaryDirectory() as output_dir:
            worker = ConversionWorker(
                image_path=Path("score.png"),
                omr_engine=engine,
                output_dir=output_dir,
            )
            worker.cancel()

        self.assertTrue(engine.was_cancelled)


if __name__ == "__main__":
    unittest.main()
