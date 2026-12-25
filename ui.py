"""The Alt+F8 menu and the one-time grammar download."""
import ctypes
import threading
from ctypes import wintypes

from PyQt5.QtCore import QObject, Qt, pyqtSignal
from PyQt5.QtWidgets import QDialog, QLabel, QListWidget, QMessageBox, QVBoxLayout

CHOICES = (("spelling", "Fix spelling only"), ("grammar", "Fix spelling and grammar"))


def bring_to_front(hwnd):
    user32 = ctypes.windll.user32
    handle = wintypes.HWND(int(hwnd))
    if hwnd and user32.IsWindow(handle):
        user32.SetForegroundWindow(handle)


class ChoiceDialog(QDialog):
    """Asks which correction to run, then gives focus back to the user's window."""

    def __init__(self, on_choice):
        super().__init__()
        self.on_choice = on_choice
        self.target = 0
        self.setWindowTitle("Correct text")
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.options = QListWidget()
        self.options.setAccessibleName("Correction type")
        self.options.addItems(label for _, label in CHOICES)
        self.options.itemActivated.connect(lambda item: self._choose(self.options.row(item)))
        self.options.installEventFilter(self)
        label = QLabel("Correction type")
        label.setBuddy(self.options)
        layout = QVBoxLayout(self)
        layout.addWidget(label)
        layout.addWidget(self.options)

    def open_for(self, target):
        """target is the window whose text will be corrected."""
        if not self.isVisible():
            self.target = target
        self.options.setCurrentRow(0)
        self.show()
        self.raise_()
        self.activateWindow()
        bring_to_front(self.winId() if self.target else 0)
        self.options.setFocus()

    def eventFilter(self, source, event):
        if event.type() == event.KeyPress and event.key() in (Qt.Key_1, Qt.Key_2):
            self._choose(event.key() - Qt.Key_1)
            return True
        return super().eventFilter(source, event)

    def _choose(self, row):
        if not self.isVisible():
            return
        self.hide()
        bring_to_front(self.target)
        self.on_choice(CHOICES[row][0])


class EngineSetup(QObject):
    """Asks for consent, downloads in the background and speaks the progress."""

    finished = pyqtSignal(str)  # "" on success, otherwise what went wrong

    def __init__(self, engine, speak, on_ready):
        super().__init__()
        self.engine = engine
        self.speak = speak
        self.on_ready = on_ready
        self.busy = False
        self.box = None
        self.finished.connect(self._finished)

    def offer(self):
        if self.box is not None and self.box.isVisible():
            self._say("Please answer the download question")
            bring_to_front(self.box.winId())
            return
        if self.busy:
            self._say("The grammar files are still downloading")
            return
        self._ask("Grammar correction needs a one-time download of about 300 megabytes "
                     "to work offline. It uses about 600 megabytes of disk space. Download now?",
                  QMessageBox.Yes | QMessageBox.No, QMessageBox.No, QMessageBox.Yes)

    def _ask(self, text, buttons, default, accept):
        """A question that leaves the rest of the app usable."""
        box = QMessageBox(QMessageBox.Question, "ProTyping Assistant", text, buttons)
        box.setWindowModality(Qt.NonModal)
        box.setWindowFlags(box.windowFlags() | Qt.WindowStaysOnTopHint)
        box.setDefaultButton(default)  # a stray Enter must not start a large download
        box.buttonClicked.connect(
            lambda button: self._start() if box.standardButton(button) == accept else None)
        self.box = box
        box.show()
        bring_to_front(box.winId())

    def _say(self, text):
        threading.Thread(target=self.speak, args=(text,), daemon=True).start()

    def _start(self):
        self.busy = True
        self._say("Downloading grammar files")
        threading.Thread(target=self._download, daemon=True).start()

    def _download(self):
        spoken = [0]

        def report(percent):
            if percent >= spoken[0] + 25 and percent < 100:
                spoken[0] = percent - percent % 25
                self.speak(f"{spoken[0]} percent")

        try:
            self.engine.download(report)
        except Exception as error:
            self.finished.emit(str(error) or type(error).__name__)
        else:
            self.finished.emit("")

    def _finished(self, problem):
        if not problem:
            self.busy = False
            self._say("Grammar correction is ready")
            self.on_ready()
            return
        self.busy = False
        self._say("The download failed. Press Alt F8 and choose grammar to try again")
        self._ask(f"The download failed: {problem}",
                  QMessageBox.Retry | QMessageBox.Cancel, QMessageBox.Cancel, QMessageBox.Retry)
