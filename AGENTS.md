# ProTyping Assistant: project rules

A Windows typing helper for blind and low-vision users (Python, PyQt5, `keyboard`, pyttsx3).

## Rules (from the upgrade brief)

1. Study and reuse the existing systems; do not duplicate speech, settings, dictionary or clipboard handling.
2. The corrector (phonetic spelling and LanguageTool) must work fully offline after the one-time download, with no API key.
3. Keep the installer small; download engine, data and Java runtime on first run with consent.
4. Never change the user's meaning when correcting; only Tone polish may rewrite style, and only when asked.
5. Everything is usable with keyboard and NVDA alone; announce every result by speech.
6. Respect the custom dictionary; never "correct" a word the user added.
7. Store the API key encrypted; never log it or the user's text.
8. Preserve capitalisation, punctuation, line breaks, emails, URLs and numbers.
9. Make reasonable decisions without asking and record them here.

## Agreed changes to the brief

- Alt+F8 (and later Alt+F10) acts on the selected text, or on the whole text when nothing is selected.
- The word suggestion list is removed.
- Rich formatting need not be preserved (the main use is messaging). Line breaks and emojis are.
- Voice typing: English and Urdu are both online (Google). Alt+F11 switches the language.
- Alt+F7 (Settings) already exists.

## Decisions (Phase 1)

- A line with any known Roman Urdu word is not corrected.
- A capitalised word is only fixed for swapped or doubled letters, so names survive.
- Lowercase names not in the custom dictionary can still be changed; adding them there protects them.
- Alt+F8 does nothing in consoles, File Explorer and on the desktop.
- Words shorter than three letters, chat shorthand, words with apostrophes or hyphens, mixed-case words
  and capitalised words inside a sentence are not corrected.
- `enuf` and similar chat spellings are left alone; rare dictionary words are never used as corrections.
- Ctrl+Z is the normal undo. Shift+Alt+F8 copies the text from before the last correction.
- Text over 10,000 characters is refused.
- The app cannot tell whether the cursor is in a text box. It pastes only when something changed.

## Decisions (Phase 2)

- Alt+F8 opens a two-item menu: spelling only, or spelling and grammar. Keys 1 and 2 also choose.
- Grammar runs the spelling layer first. Lines with Roman Urdu are not sent to LanguageTool.
- Style, redundancy and typographic suggestions are ignored; names and acronyms are not respelled.
- Engine: LanguageTool 6.8 and Azul Zulu 17 JRE, pinned with SHA-256, under the app data folder.
  (api.adoptium.net was offline for a security incident, so Temurin was not used.)
- The download is offered once at first start and again when grammar is chosen without it.
- Nothing is pasted if the user switched windows while the text was being checked.
- The Java server is tied to the app with a Windows job object, so it never outlives it.
- `language-tool-python` is not used: it retried endlessly on slow or proxied PCs, opened a console
  window and could leave Java running. `grammar.py` starts the server and calls its local API itself.
- Nothing stays selected while text is checked; it is compared again before pasting.

- Each line is checked up to three times, because one fix can reveal another.
- Tone polish is not being built for now. Alt+F10 and Alt+F11 keep their current jobs.
- The custom dictionary stays a text file edited in Notepad.
- Arrow keys are sent with `keybd_event`: `keyboard.send("right")` is the keypad key and leaves text
  selected when Num Lock is on.

## Tests

`python -m unittest discover tests`
