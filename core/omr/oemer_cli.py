"""Совместимый запуск oemer на macOS.

oemer 0.1.8 всегда ставит CoreML первым ONNX-провайдером на macOS.
На некоторых версиях macOS CoreML не может создать временный каталог и
распознавание падает до начала инференса. Приложение использует стабильный
CPU-провайдер; Windows по-прежнему запускает штатный CLI с CUDA.
"""

from __future__ import annotations

import sys


def _force_cpu_provider() -> None:
    if sys.platform != "darwin":
        return

    import onnxruntime as ort

    original_session = ort.InferenceSession

    def cpu_session(*args, **kwargs):
        providers = kwargs.get("providers")
        if providers and "CoreMLExecutionProvider" in providers:
            kwargs["providers"] = ["CPUExecutionProvider"]
        return original_session(*args, **kwargs)

    ort.InferenceSession = cpu_session


def main() -> int:
    _force_cpu_provider()
    from oemer.ete import main as oemer_main

    result = oemer_main()
    return int(result) if result is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
