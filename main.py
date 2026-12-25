import sys
import time
import threading
import tempfile
import keyboard
import pyperclip
import os
import pyttsx3
import winreg
import ctypes
import shutil
from PyQt5.QtWidgets import QApplication, QDialog, QVBoxLayout, QCheckBox, QPushButton, QMessageBox
from PyQt5.QtCore import pyqtSignal, QObject, Qt, QTimer
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
import symspellpy
from symspellpy import SymSpell
from voice import VoiceSession, paste_via_clipboard
from sounds import beep
from correction import TextCorrection, NotReady
from engine import Engine
from grammar import GrammarServer
from ui import ChoiceDialog, EngineSetup
from spelling import SpellCorrector, add_user_word, protected_words

def get_resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def speak_text(text):
    try:
        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()
    except Exception:
        pass

def play_welcome_message():
    speak_text("Welcome to Pro Typing Assistant.")

threading.Thread(target=play_welcome_message, daemon=True).start()

# Initialize SymSpell
sym_spell = SymSpell(max_dictionary_edit_distance=2, prefix_length=7)

try:
    dictionary_path = os.path.join(os.path.dirname(symspellpy.__file__), "frequency_dictionary_en_82_765.txt")
    sym_spell.load_dictionary(dictionary_path, term_index=0, count_index=1)
except Exception:
    dictionary_path = get_resource_path(os.path.join("symspellpy", "frequency_dictionary_en_82_765.txt"))
    sym_spell.load_dictionary(dictionary_path, term_index=0, count_index=1)

custom_map = {}
custom_lines = []
voice_fixes_map = {}
spell_corrector = None
is_urdu = False
last_lang_toggle_time = 0
last_exit_time = 0
last_listen_time = 0
voice_session = None

def get_state_folder():
    preferred_root = os.environ.get("LOCALAPPDATA")
    fallback_root = os.path.join(os.path.expanduser("~"), "AppData", "Local")
    base_root = preferred_root or fallback_root
    for candidate in (
        os.path.join(base_root, "ProTyping Assistant"),
        os.path.join(os.path.expanduser("~"), "Documents", "ProTyping Assistant"),
        os.path.join(tempfile.gettempdir(), "ProTyping Assistant"),
    ):
        try:
            os.makedirs(candidate, exist_ok=True)
            return candidate
        except Exception:
            continue
    return os.path.join(tempfile.gettempdir(), "ProTyping Assistant")

documents_folder = get_state_folder()
legacy_documents_folder = os.path.join(os.path.expanduser("~"), "Documents", "ProTyping Assistant")

# Setup Custom Typing Dictionary
custom_dict_path = os.path.join(documents_folder, "custom_dictionary.txt")
if not os.path.exists(custom_dict_path):
    with open(custom_dict_path, "w", encoding="utf-8") as f:
        f.write("pqs: ProQuiz Simulator\n")

# Setup Voice Corrections Filter File
voice_corrections_path = os.path.join(documents_folder, "voice_corrections.txt")
if not os.path.exists(voice_corrections_path):
    with open(voice_corrections_path, "w", encoding="utf-8") as f:
        pass

instructions_dest_path = os.path.join(documents_folder, "instructions.txt")
if not os.path.exists(instructions_dest_path):
    bundled_instructions_path = get_resource_path("instructions.txt")
    if os.path.exists(bundled_instructions_path):
        try:
            shutil.copyfile(bundled_instructions_path, instructions_dest_path)
        except Exception:
            pass
    else:
        with open(instructions_dest_path, "w", encoding="utf-8") as f:
            f.write("")

def load_dictionaries():
    global custom_map, custom_lines, voice_fixes_map
    custom_map = {}
    custom_lines = []
    voice_fixes_map = {}
    
    # Load typing dict
    if os.path.exists(custom_dict_path):
        with open(custom_dict_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    key, val = line.split(":", 1)
                    key = key.strip().lower()
                    val = val.strip()
                    custom_map[key] = val
                    add_user_word(sym_spell, val.lower())
                elif line:
                    custom_lines.append(line)
                    add_user_word(sym_spell, line.lower())
                    
    # Load voice fixes
    if os.path.exists(voice_corrections_path):
        with open(voice_corrections_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if ":" in line:
                    bad_phrase, good_phrase = line.split(":", 1)
                    voice_fixes_map[bad_phrase.strip().lower()] = good_phrase.strip()

load_dictionaries()

def load_spell_corrector():
    global spell_corrector
    spell_corrector = SpellCorrector(sym_spell)

def correct_text(text):
    if spell_corrector is None:
        raise NotReady
    load_dictionaries()  # pick up words added since start-up
    return spell_corrector.correct(text, protected_words(custom_map, custom_lines))

text_correction = TextCorrection(correct_text, speak=speak_text, beep=beep)
grammar_engine = Engine(os.path.join(documents_folder, "engine"))
grammar_server = GrammarServer(grammar_engine)

def correct_grammar(text):
    speak_text("Checking")
    spelled = correct_text(text)
    return grammar_server.correct(spelled, protected_words(custom_map, custom_lines))

def start_grammar_server():
    try:
        grammar_server.start()
    except Exception:
        pass  # it is tried again, and reported, when the user asks for grammar

def start_grammar_server_in_background():
    if grammar_engine.is_ready():
        threading.Thread(target=start_grammar_server, daemon=True).start()

def is_listening():
    return voice_session is not None and not voice_session.stopped.is_set()

def start_listening():
    global voice_session
    voice_session = VoiceSession(
        "ur-PK" if is_urdu else "en-US",
        paste=paste_via_clipboard,
        speak=speak_text,
        beep=beep,
        get_fixes=lambda: voice_fixes_map,
    )
    threading.Thread(target=voice_session.run, daemon=True).start()

def toggle_listening():
    global last_listen_time
    if keyboard.is_pressed('down'):
        return
    current_time = time.time()
    if current_time - last_listen_time < 0.5:
        return
    last_listen_time = current_time

    if is_listening():
        voice_session.stop()
        beep(500, 200)
    else:
        start_listening()

def toggle_language():
    global is_urdu, last_lang_toggle_time
    if keyboard.is_pressed('left'):
        return
    current_time = time.time()
    if current_time - last_lang_toggle_time < 0.5:
        return
    last_lang_toggle_time = current_time

    was_listening = is_listening()
    if was_listening:
        voice_session.stop()

    is_urdu = not is_urdu

    # Speak before reopening the microphone, so the announcement is not typed.
    speak_text("Switched to Urdu" if is_urdu else "Switched to English")

    if was_listening:
        start_listening()

class SignalHelper(QObject):
    show_settings = pyqtSignal()
    show_choices = pyqtSignal(object)

def paste_text(text_to_paste):
    time.sleep(0.15)
    keyboard.release('alt')
    old_clip = pyperclip.paste()
    pyperclip.copy(text_to_paste)
    keyboard.send('ctrl+v')
    time.sleep(0.2)
    pyperclip.copy(old_clip)

def get_clipboard_text_safely():
    raw_word = ""
    for _ in range(15):
        time.sleep(0.05)
        raw_word = pyperclip.paste()
        if raw_word.strip():
            break
    return raw_word

def on_expand_shortcut():
    load_dictionaries()
    time.sleep(0.4)
    keyboard.release('alt')
    old_clipboard = pyperclip.paste()
    pyperclip.copy('')
    keyboard.send('ctrl+c')
    
    raw_word = get_clipboard_text_safely()
    
    if not raw_word.strip():
        beep(400, 300)
        pyperclip.copy(old_clipboard)
        return
        
    word_to_check = raw_word.strip().lower()
    if word_to_check in custom_map:
        keyboard.send('backspace')
        pyperclip.copy(old_clipboard)
        expanded_text = custom_map[word_to_check]
        leading_space = raw_word[:len(raw_word)-len(raw_word.lstrip())]
        trailing_space = raw_word[len(raw_word.rstrip()):]
        if not trailing_space:
            trailing_space = " "
        final_text = leading_space + expanded_text + trailing_space
        threading.Thread(target=paste_text, args=(final_text,), daemon=True).start()
    else:
        beep(400, 300)
        pyperclip.copy(old_clipboard)

def quit_program():
    global last_exit_time
    current_time = time.time()
    if current_time - last_exit_time < 0.5:
        return
    last_exit_time = current_time
    speak_text("exit")
    grammar_server.close()
    time.sleep(0.5)
    os._exit(0)

def set_autostart(enable):
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    app_name = "ProTypingAssistant"
    if getattr(sys, 'frozen', False):
        app_path = f'"{sys.executable}"'
    else:
        app_path = f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}"'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, app_path)
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
    except Exception:
        pass

def check_autostart():
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    app_name = "ProTypingAssistant"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, app_name)
        winreg.CloseKey(key)
        return True
    except FileNotFoundError:
        return False
    except Exception:
        return False

class SettingsDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Settings - ProTyping Assistant")
        self.setAccessibleName("ProTyping Assistant Settings")
        self.resize(400, 200)
        layout = QVBoxLayout()
        
        self.autostart_switch = QCheckBox("Start with Windows Sign-in")
        self.autostart_switch.setAccessibleName("Start with Windows Sign-in")
        self.autostart_switch.setChecked(check_autostart())
        
        self.how_to_use_button = QPushButton("How to use me")
        self.how_to_use_button.setAccessibleName("How to use me")
        self.how_to_use_button.clicked.connect(self.open_instructions)
        
        self.ok_button = QPushButton("OK")
        self.ok_button.setAccessibleName("OK")
        self.ok_button.clicked.connect(self.apply_settings)
        
        layout.addWidget(self.autostart_switch)
        layout.addWidget(self.how_to_use_button)
        layout.addWidget(self.ok_button)
        self.setLayout(layout)

    def open_instructions(self):
        try:
            os.startfile(instructions_dest_path)
        except Exception:
            pass

    def apply_settings(self):
        set_autostart(self.autostart_switch.isChecked())
        self.hide()

def show_correction_menu():
    # Read the window now: once the menu opens it is no longer the active one.
    target = ctypes.windll.user32.GetForegroundWindow()
    keyboard.release('alt')
    signal_helper.show_choices.emit(target)

def on_settings_hotkey():
    signal_helper.show_settings.emit()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    pid_file = os.path.join(documents_folder, "app.pid")
    if os.path.exists(pid_file):
        try:
            with open(pid_file, "r") as f:
                old_pid = int(f.read().strip())
            if old_pid != os.getpid():
                try:
                    os.kill(old_pid, 9)
                except Exception:
                    os.system(f"taskkill /F /PID {old_pid} > nul 2>&1")
                time.sleep(0.5)
        except Exception:
            pass
            
    try:
        with open(pid_file, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass

    signal_helper = SignalHelper()
    settings_dialog = SettingsDialog()
    engine_setup = EngineSetup(grammar_engine, speak_text, start_grammar_server_in_background)

    def on_choice(choice):
        if choice == "grammar" and not grammar_engine.is_ready():
            engine_setup.offer()
            return
        correct = correct_grammar if choice == "grammar" else correct_text
        threading.Thread(target=text_correction.run, args=(correct,), daemon=True).start()

    choice_dialog = ChoiceDialog(on_choice)
    signal_helper.show_choices.connect(choice_dialog.open_for)

    def offer_download_on_first_run():
        asked = os.path.join(documents_folder, "grammar_download_offered")
        if grammar_engine.is_ready() or os.path.exists(asked):
            return
        if settings_dialog.isVisible():  # do not take focus from the Settings window
            QTimer.singleShot(1000, offer_download_on_first_run)
            return
        with open(asked, "w", encoding="utf-8"):
            pass
        engine_setup.offer()
    
    def handle_show_settings():
        settings_dialog.autostart_switch.setChecked(check_autostart())
        settings_dialog.setWindowState(Qt.WindowActive)
        settings_dialog.show()
        settings_dialog.raise_()
        settings_dialog.activateWindow()
        settings_dialog.autostart_switch.setFocus()
        
    signal_helper.show_settings.connect(handle_show_settings)
    
    QTimer.singleShot(500, handle_show_settings)
    QTimer.singleShot(3000, offer_download_on_first_run)
    start_grammar_server_in_background()
    threading.Thread(target=load_spell_corrector, daemon=True).start()

    # Note: Wrap main hotkeys in threads to strictly prevent Windows input freezing
    keyboard.add_hotkey('alt+f7', lambda: threading.Thread(target=on_settings_hotkey, daemon=True).start())
    keyboard.add_hotkey('alt+f8', show_correction_menu)
    keyboard.add_hotkey('shift+alt+f8', lambda: threading.Thread(target=text_correction.copy_original, daemon=True).start())
    keyboard.add_hotkey('alt+f9', lambda: threading.Thread(target=toggle_listening, daemon=True).start())
    keyboard.add_hotkey('alt+f10', lambda: threading.Thread(target=on_expand_shortcut, daemon=True).start())
    keyboard.add_hotkey('alt+f11', lambda: threading.Thread(target=toggle_language, daemon=True).start())
    keyboard.add_hotkey('alt+f12', lambda: threading.Thread(target=quit_program, daemon=True).start())

    sys.exit(app.exec_())