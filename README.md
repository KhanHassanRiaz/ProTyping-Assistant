# ProTyping Assistant

ProTyping Assistant is a Windows desktop typing helper that runs in the background and provides offline spelling and grammar correction, online English and Urdu voice typing, and custom text expansion shortcuts.

## Features

- **Text correction** (`Alt+F8`): Choose spelling only, or spelling and grammar, for the selected text or the whole text box. Offline; grammar needs a one-time download of about 100 MB. `Ctrl+Z` undoes it; `Shift+Alt+F8` copies the original text.
- **Voice typing** (`Alt+F9`): Toggle dictation mode.
  - **English** (`en-US`) and **Urdu** (`ur-PK`), both online via Google Speech Recognition. An internet connection is required.
- **Language switching** (`Alt+F11`): Switch between English and Urdu voice modes with spoken feedback.
- **Custom word expansion** (`Alt+F10`): Expand short codes from `custom_dictionary.txt` into full phrases.
- **Settings dialog** (`Alt+F7`): Configure "Start with Windows" and open instructions.
- **Exit** (`Alt+F12`): Quit the assistant.

## How it works

- Built with **Python + PyQt5** for the UI/dialogs.
- Uses **keyboard** hooks for global hotkeys and clipboard-based text replacement.
- Uses **SymSpell** and **Double Metaphone** for spelling correction and **SpeechRecognition** (Google) for voice typing.
- Stores user-specific state (custom dictionary, voice corrections, instructions copy, pid) under a local app data folder (e.g. `%LOCALAPPDATA%\ProTyping Assistant`).

## Project structure

- `main.py` — main application logic (hotkeys, voice typing, settings).
- `engine.py`, `grammar.py`, `ui.py` — the model download, grammar correction and the Alt+F8 menu.
- `spelling.py`, `correction.py` — the spelling corrector and how it reads and replaces text.
- `voice.py` — voice typing (microphone, recognition, pasting).
- `sounds.py` — the beeps.
- `tests/` — run with `python -m unittest discover tests`.
- `instructions.txt` — end-user usage guide (English and Roman Urdu).
- `file_version_info.txt` — Windows version info for packaged executable.
- `ProTyping Assistant.spec` — PyInstaller spec/build configuration.
- `.gitignore` — excludes build artifacts, binaries, models, and local packaging assets.

> Note: Large/binary assets such as packaged executables/installers, and icon files are intentionally excluded from source control by `.gitignore`.

## Requirements

Typical dependencies include:

- PyQt5
- keyboard
- pyperclip
- pyaudio
- pyttsx3
- SpeechRecognition
- symspellpy
- metaphone
- jellyfish
- numpy, onnxruntime, tokenizers

(Install according to your environment; some packages like `pyaudio` and global `keyboard` hooks may require Windows-specific setup.)

## Running from source

```bash
python main.py
```

Run on Windows. The app starts in the background and shows a settings dialog on startup.

## Building (Windows)

An example PyInstaller command used for packaging:

```bash
pyinstaller --noconsole --onefile --name="ProTyping Assistant" --icon="icon.ico" --version-file="file_version_info.txt" --add-data "instructions.txt;." --collect-all symspellpy --collect-all pyttsx3 --collect-all keyboard --collect-all pyperclip --collect-all pyaudio --collect-all speech_recognition main.py
```

## Custom dictionary & voice corrections

The app creates/uses editable files in its state folder:

- `custom_dictionary.txt` — map short codes to expanded text, e.g. `PK: Pakistan`
- `voice_corrections.txt` — map misheard phrases/words to corrected output

## Credits

Grammar correction uses [Unbabel/gec-t5_small](https://huggingface.co/Unbabel/gec-t5_small) (labelled Apache-2.0), in the 8-bit ONNX form published at [Alfre9s/ourfamilybook-grammar](https://huggingface.co/Alfre9s/ourfamilybook-grammar). It is downloaded on first use and is not part of the installer.

## License

No license file is included in this repository.
