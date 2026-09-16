# Передача проекта Sheet2MIDI

Этот архив подготовлен для продолжения работы другим разработчиком.

## Что внутри

- исходный код приложения: `core/`, `gui/`, `workers/`, `main.py`;
- зависимости и запуск: `requirements.txt`, `README.md`, `start.bat`;
- состояние и план работ: `PROJECT_STATUS.md`, `DESIGN_NOTES.md`;
- полная сверка первой прелюдии Баха в `demo/bach_prelude_1/`;
- проверенные MusicXML и MIDI: `full_prelude_checked_notes_draft.mxl` и
  `full_prelude_checked_notes_draft.smf`;
- скрипт полной проверки: `demo/bach_prelude_1/verify_full_prelude.py`;
- тесты в `tests/`.

## Как запустить

1. Установить Python 3.10 или новее.
2. В папке проекта выполнить `python -m venv .venv`.
3. Активировать окружение: `.venv\\Scripts\\activate`.
4. Установить зависимости: `pip install -r requirements.txt`.
5. Установить Audiveris отдельно или задать `AUDIVERIS_PATH`.
6. Запустить `start.bat` или `python main.py`.

Подробности и ограничения описаны в `README.md`.

## Важное о демонстрации

Автоматическое распознавание первой прелюдии дало черновик, который затем
был вручную исправлен по PDF и независимой цифровой сверке. Поэтому
`full_prelude_checked_notes_draft.*` показывает проверенный результат этой
конкретной пьесы, но не доказывает такую же точность для любой другой
партитуры. В приложении всё ещё нужно проверять результат после OMR.

Проверка запускается так:

```text
.venv\\Scripts\\python.exe demo/bach_prelude_1\\verify_full_prelude.py
.venv\\Scripts\\python.exe -m unittest discover -s tests -v
```

## Что исключено из архива

`.venv/`, `.local-tools/`, `.git/`, кэши `__pycache__/` и временная папка
`tmp/` не включены. Это локальные среды и инструменты; они не нужны для
передачи исходников и устанавливаются отдельно. Проверенный Audiveris
5.10.2 можно скачать по ссылке из `README.md`.
