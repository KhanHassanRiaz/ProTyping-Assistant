# ProTyping Assistant: project rules

A Windows typing helper for blind and low-vision users (Python, PyQt5, `keyboard`, pyttsx3).

## Rules (from the upgrade brief)

1. Study and reuse the existing systems; do not duplicate speech, settings, dictionary or clipboard handling.
2. The corrector (phonetic spelling and grammar) must work fully offline after the one-time download, with no API key.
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
- Grammar runs the spelling layer first. Lines with Roman Urdu are not corrected.
- LanguageTool and Java were replaced by a local model (the owner chose it after a comparison):
  an 8-bit ONNX export of `Unbabel/gec-t5_small`, about 97 MB, from a third-party Hugging Face
  repository (`Alfre9s/ourfamilybook-grammar`), pinned by revision and SHA-256.
- Open before any sale: the model is labelled Apache-2.0, but its training data (cLang-8) is
  non-commercial.
- The model's answer is checked sentence by sentence and dropped if it swaps words, numbers or
  pronouns, moves a "not", or looks cut short or padded. Missing a fix is better than changing meaning.
- Links, addresses, emoji and non-Latin text are never sent to the model; custom words, chat
  shorthand, numbers, file names and handles are restored.
- The download is offered once at first start and again when grammar is chosen without it.
- Nothing is pasted if the user switched windows or the text changed while it was being checked.
- Nothing stays selected while text is checked.
- Tone polish is not being built for now. Alt+F10 and Alt+F11 keep their current jobs.
- The custom dictionary stays a text file edited in Notepad.
- Arrow keys are sent with `keybd_event`: `keyboard.send("right")` is the keypad key and leaves text
  selected when Num Lock is on.

## Decisions (selected text)

- The cautious rules above are for whole texts. Selected text is corrected more boldly, because
  the user has pointed at it. The custom dictionary still wins.
- One selected word: chat spellings, missing apostrophes, `thay`/`tha`/`thi` and rare or capitalised
  words are corrected too. Other known Roman Urdu words stay ("nahi" would become "nazi").
  The new word is spoken ("Corrected to they"), because it is a guess. It never goes to the grammar model.
- A longer selection: a Roman Urdu word no longer stops its line, but in such a line only near-certain
  fixes are made. These lines still do not go to the grammar model.

## Tests

`python -m unittest discover tests`
