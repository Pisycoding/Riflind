#!/bin/sh
set -eu

if [ ! -x .venv/bin/python ]; then
    PYTHON_BIN="${PYTHON_BIN:-python3.12}"
    if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
        echo "Нужен Python 3.12. Установите его и повторите запуск."
        exit 1
    fi
    "$PYTHON_BIN" -m venv .venv
fi

PYTHON_VERSION="$(.venv/bin/python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [ "$PYTHON_VERSION" != "3.12" ]; then
    echo "В .venv используется Python $PYTHON_VERSION, а для oemer нужен Python 3.12."
    echo "Переименуйте старую .venv и запустите скрипт ещё раз."
    exit 1
fi

if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    .venv/bin/python -m ensurepip --upgrade
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

# oemer 0.1.8 ошибочно требует Windows/CUDA-пакет onnxruntime-gpu даже на Mac.
# Все реальные зависимости уже установлены из requirements.txt.
.venv/bin/python -m pip install --no-deps oemer==0.1.8

echo "Готово. Запуск: .venv/bin/python main.py"
