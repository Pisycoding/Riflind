# Одноразовая задача: собрать Sheet2MIDI для Windows

Эта инструкция предназначена для Codex, открывшего проект на компьютере с
Windows. Выполни задачу сразу, прежде чем заниматься другими изменениями.

Если текущая система не Windows, не выполняй сборку и не удаляй этот файл.

## Результат

Нужно создать автономную Windows-сборку Sheet2MIDI, которую обычный
пользователь запускает двойным щелчком без Python, PyCharm, терминала и
bat-файлов.

Ожидаемые артефакты:

- `dist\Windows\Sheet2MIDI\Sheet2MIDI.exe` — приложение;
- `dist\Windows\Sheet2MIDI-Windows-x64.zip` — архив для передачи пользователю.

Не добавляй Python-окружение, исходный код или инструменты сборки в архив
отдельно: все необходимые runtime-зависимости и модели oemer должен включить
PyInstaller.

## Порядок работы

1. Убедись, что работаешь из корня этого проекта и система — Windows x64.
2. Проверь состояние Git и сохрани все существующие пользовательские
   изменения. Не откатывай и не перезаписывай их.
3. Используй 64-битный Python 3.12. Не используй Python 3.13 или новее для
   этой сборки, поскольку зависимости oemer с ними несовместимы.
4. Создай отдельное окружение `.venv-windows`, чтобы не трогать окружение,
   скопированное с другого компьютера:

   ```powershell
   py -3.12 -m venv .venv-windows
   .venv-windows\Scripts\python -m ensurepip --upgrade
   .venv-windows\Scripts\python -m pip install --upgrade pip
   .venv-windows\Scripts\python -m pip install -r requirements.txt
   .venv-windows\Scripts\python -m pip install -r requirements-build.txt
   ```

   Если Python 3.12 отсутствует, объясни владельцу, что требуется установить,
   и запроси разрешение перед системной установкой. После установки продолжи
   задачу самостоятельно.
5. Запусти тесты:

   ```powershell
   .venv-windows\Scripts\python -m unittest discover -s tests -v
   ```

   Исправь обнаруженные проблемы упаковки, но не меняй бизнес-логику без
   необходимости.
6. Собери приложение существующим сборщиком:

   ```powershell
   .venv-windows\Scripts\python build_app.py
   ```

   Используй `Sheet2MIDI.spec`; не заменяй автономное приложение ярлыком на
   Python, bat-файлом или скриптом запуска.
7. Проверь как минимум следующее:

   - файл `dist\Windows\Sheet2MIDI\Sheet2MIDI.exe` существует;
   - приложение запускается без консольного окна и показывает GUI;
   - служебный запуск встроенного oemer завершается с кодом 0:

     ```powershell
     $process = Start-Process `
       -FilePath "dist\Windows\Sheet2MIDI\Sheet2MIDI.exe" `
       -ArgumentList "--oemer-cli", "--help" `
       -Wait -PassThru
     if ($process.ExitCode -ne 0) { throw "Embedded oemer check failed" }
     ```

   - модели oemer находятся внутри сборки;
   - по возможности выполни полное тестовое распознавание изображения из
     `demo` и проверь появление непустого `.musicxml`.
8. Создай архив для передачи:

   ```powershell
   Compress-Archive `
     -Path "dist\Windows\Sheet2MIDI" `
     -DestinationPath "dist\Windows\Sheet2MIDI-Windows-x64.zip" `
     -Force
   ```

9. Вычисли SHA-256 архива и сообщи владельцу абсолютные пути к `.exe` и ZIP,
   размер архива, результат тестов и проверки oemer.

## Самоудаление инструкции

Только после успешной сборки, проверки GUI, проверки встроенного oemer и
создания ZIP удали этот файл точной командой из корня проекта:

```powershell
Remove-Item -LiteralPath ".\AGENTS.md"
```

Если любой обязательный этап не выполнен, не удаляй `AGENTS.md`: сообщи
владельцу конкретную ошибку и оставь инструкцию для продолжения работы.
