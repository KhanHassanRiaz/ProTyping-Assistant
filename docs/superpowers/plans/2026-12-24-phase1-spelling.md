# Phase 1: Offline Spelling Correction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or superpowers:subagent-driven-development) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Alt+F8 fixes the spelling of the selected text, or of the whole text box when nothing is selected, and announces the result.

**Architecture:** `spelling.py` is pure text in, text out. `correction.py` captures and replaces text through the clipboard. `main.py` only wires them to hotkeys and loses the suggestion list.

**Tech Stack:** Python 3.12, symspellpy, `metaphone` (Double Metaphone), `jellyfish` (Soundex), existing keyboard, pyperclip and pyttsx3.

**Spec:** the user's ProTyping Assistant brief (chat), with the changes listed below. Copy it into `AGENTS.md` in Task 1.

## Changes agreed with the user (they override the brief)

- Selected text only when there is a selection, otherwise the whole text. Same rule later for Alt+F10.
- The word suggestion list is removed, with no replacement hotkey.
- Formatting is not preserved. Line breaks and emojis are.
- Voice input was changed: English and Urdu are both online. Alt+F11 stays language switching.
- Alt+F7 settings already exists.

## Global Constraints

- Layers 1 and 2 work fully offline, with no API key.
- Never change a word in the custom dictionary (every word of every key and value in `custom_dictionary.txt`).
- Preserve capitalisation, punctuation, line breaks, emails, URLs, numbers and code-like tokens.
- Never log the user's text.
- Every result is spoken through the existing `speak_text`. Keyboard and NVDA only.
- Reuse existing dictionary loading (`load_dictionaries`) and `paste_via_clipboard` from `voice.py`.

## Review Focus

- Roman Urdu messages: left unchanged. The current dictionary would turn "nahi" into "nazi" and "aap" into "map".
- Chat shorthand and names ("u", "ur", "plz", "Hassan"): left unchanged.
- Alt+F8 with the cursor outside a text box: nothing is pasted, and the old clipboard comes back.
- Very long text (over 10,000 characters): refused with "Text is too long".
- Alt+F8 pressed twice quickly: the second press is ignored.

---

### Task 1: Project rules

**Files:** Create `AGENTS.md`, `requirements.txt`.

- [ ] Write `AGENTS.md`: the nine rules of brief section 9, the agreed changes above, and a "Decisions" list.
- [ ] Write `requirements.txt` with the libraries the app imports plus `metaphone` and `jellyfish`; `pip install metaphone jellyfish`.

### Task 2: Spelling engine

**Files:** Create `spelling.py`, `tests/test_spelling.py`.

**Produces:** `SpellCorrector(sym_spell)`; `SpellCorrector.correct(text: str, protected: set[str]) -> str`; `protected_words(custom_map: dict, extra_lines: list[str]) -> set[str]` (lower case).

- [ ] Write failing tests, using the real frequency dictionary:

```python
self.assertEqual(fix("I will recieve teh file"), "I will receive the file")
self.assertEqual(fix("Nolij is power"), "Knowledge is power")
self.assertEqual(fix("wich one"), "which one")
self.assertEqual(fix("RECIEVE"), "RECEIVE")
same = "mail a.b@x.com, see https://x.com/teh, v2.1, my_var, 50% 🙂\n\nplz u ur"
self.assertEqual(fix(same), same)
self.assertEqual(fix("ask Hassan about it"), "ask Hassan about it")
self.assertEqual(fix("han bhai mujhe nahi pata, aap kaisay hain"), "han bhai mujhe nahi pata, aap kaisay hain")
self.assertEqual(fix("teh freind", protected={"teh"}), "teh friend")
```

- [ ] Implement. Skip rules, in order: protected word; under 3 letters or a chat-shorthand entry; token containing digits, `@`, `_`, `/`, `.` inside, or mixed case; capitalised word not at a sentence start; known word; a line that looks Roman Urdu (two or more hits in a built-in list of common Roman Urdu words that are not English).
- [ ] Correction rule: prefer candidates whose Double Metaphone key equals the word's (Soundex if the key is empty), from both SymSpell (distance 2 or less) and a phonetic index over the dictionary; rank by string similarity, then frequency. Without a phonetic match accept only a distance-1 candidate that is clearly the most frequent. Otherwise leave the word.
- [ ] Run `python -m unittest discover tests`: all pass. If "Nolij" cannot pass without breaking another test, stop and report it; do not special-case the word.

### Task 3: Capture and replace

**Files:** Create `correction.py`, `tests/test_correction.py`.

**Consumes:** `SpellCorrector.correct`, `voice.paste_via_clipboard`.

**Produces:** `TextCorrection(correct: Callable[[str], str], speak, beep)` with `run()` and `copy_original()`.

- [ ] Write failing tests with a fake keyboard and clipboard:
  - selection: only it is replaced, spoken "Selection corrected";
  - no selection: Ctrl+A, Ctrl+C, paste, spoken "Text corrected";
  - nothing to fix: no paste, "No corrections needed", a Ctrl+A selection is released with Right arrow;
  - empty box: "No text found";
  - over 10,000 characters: "Text is too long";
  - clipboard is restored in every case;
  - a second `run()` while one is running does nothing;
  - `copy_original()` puts the pre-correction text on the clipboard and speaks "Original text copied".
- [ ] Implement, run tests.

### Task 4: Wire into the app

**Files:** Modify `main.py`, `instructions.txt`, `README.md`, `ProTyping Assistant.spec`.

- [ ] Alt+F8 runs `TextCorrection.run`; Shift+Alt+F8 runs `copy_original`. Ctrl+Z stays the normal undo.
- [ ] Remove `SuggestionDialog`, `get_extended_suggestions`, `common_words_list`, the `show_suggestions` signal and the `difflib` import. Keep `get_clipboard_text_safely` (Alt+F10 uses it). Replace the startup block that shows the dummy suggestion window with a direct call to show Settings.
- [ ] Build the phonetic index on a background thread at startup; Alt+F8 before it is ready speaks "Still loading".
- [ ] Update both languages in `instructions.txt`, the README, and add the two libraries to the spec file.
- [ ] Run all tests, start the app, then test by hand with NVDA in Notepad and a messaging app: selection, no selection, Ctrl+Z, Shift+Alt+F8 does not also trigger Alt+F8.
- [ ] Commit on a new branch `phase1-spelling`. Do not push.
