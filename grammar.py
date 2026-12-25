"""Layer 2: grammar and spelling with a local LanguageTool server."""
import ctypes
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from ctypes import wintypes
from dataclasses import dataclass

import jellyfish

from engine import LANGUAGE_TOOL_VERSION
from spelling import ACRONYM_MAX_LENGTH, NOT_MISSPELLINGS, ROMAN_URDU, SHORTHAND, looks_roman_urdu

# These rewrite wording or swap plain characters for typographic ones.
SKIPPED_CATEGORIES = frozenset({"STYLE", "REDUNDANCY", "PLAIN_ENGLISH"})
SKIPPED_RULES = frozenset({"EN_QUOTES", "ELLIPSIS", "DASH_RULE", "ARROWS"})
MAX_RESPELL_DISTANCE = 2
MAX_PASSES = 3  # fixing one mistake can reveal another

START_TIMEOUT = 90  # a cold start on a slow PC
CHECK_TIMEOUT = 60
# Never send the user's text through a system proxy.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ServerError(Exception):
    pass


@dataclass
class Match:
    offset: int
    error_length: int
    replacements: list
    rule_id: str
    rule_issue_type: str
    category: str


def parse_matches(text, reply):
    """The server counts in UTF-16 units, where an emoji is two."""
    units = text.encode("utf-16-le")

    def position(offset):
        return len(units[:offset * 2].decode("utf-16-le", errors="ignore"))

    found = []
    for item in reply["matches"]:
        start = position(item["offset"])
        rule = item["rule"]
        found.append(Match(start, position(item["offset"] + item["length"]) - start,
                           [r["value"] for r in item["replacements"]], rule["id"],
                           rule.get("issueType", ""), rule["category"]["id"]))
    return found


def _request(url, data=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    with _opener.open(url, body, timeout=CHECK_TIMEOUT) as reply:
        return json.load(reply)


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _is_wanted(match, line, protected):
    if not match.replacements or match.rule_issue_type == "style":
        return False
    if match.category in SKIPPED_CATEGORIES or match.rule_id in SKIPPED_RULES:
        return False
    start, end = match.offset, match.offset + match.error_length
    wrong = line[start:end]
    words = set(re.findall(r"[^\W\d_]+", wrong.lower()))
    if words & (protected | SHORTHAND):
        return False
    # Inside an address, a number or something code-like.
    for chunk in re.finditer(r"\S+", line):
        if chunk.start() < end and start < chunk.end() and re.search(r"@|://|www\.|\d|_", chunk.group()):
            return False
    if match.rule_issue_type == "misspelling":
        # Names, acronyms and casual words are "unknown words" to a spell checker,
        # so it gets the same caution as the spelling layer.
        lower, right = wrong.lower(), match.replacements[0].lower()
        if lower in ROMAN_URDU or re.search(r"(.)\1\1", lower):
            return False
        if len(right) < len(lower) - 1 or jellyfish.damerau_levenshtein_distance(lower, right) > MAX_RESPELL_DISTANCE:
            return False
        if lower in NOT_MISSPELLINGS and "'" not in right:
            return False
        if wrong.isupper() and len(wrong) <= ACRONYM_MAX_LENGTH:
            return False
        if wrong[:1].isupper() and set(match.replacements[0].lower()) != set(wrong.lower()):
            return False
    return True


def _correct_line(line, check, protected):
    for _ in range(MAX_PASSES):
        fixed = _correct_once(line, check, protected)
        if fixed == line:
            break
        line = fixed
    return line


def _correct_once(line, check, protected):
    result, done = [], 0
    for match in sorted(check(line), key=lambda m: m.offset):
        if match.offset < done or not _is_wanted(match, line, protected):
            continue
        result += [line[done:match.offset], match.replacements[0]]
        done = match.offset + match.error_length
    return "".join(result) + line[done:]


def apply_corrections(text, check, protected):
    """check(line) returns LanguageTool matches. Line endings are never sent."""
    out = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if body.strip() and not looks_roman_urdu(body):
            line = _correct_line(body, check, protected) + line[len(body):]
        out.append(line)
    return "".join(out)


class _JobLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _end_with_this_process(pid):
    """Make Windows stop the Java server however this app ends, even if it is killed."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = _JobLimits()
    limits.LimitFlags = 0x2000  # kill on job close
    kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    process = kernel.OpenProcess(0x0101, False, pid)  # set quota, terminate
    kernel.AssignProcessToJobObject(job, process)
    kernel.CloseHandle(process)
    return job  # left open on purpose; Windows closes it when we exit


class GrammarServer:
    """Runs one hidden LanguageTool server, started on first use."""

    def __init__(self, engine_):
        self.engine = engine_
        self._process = None
        self._job = None
        self._url = None
        self._ready = False
        self._closed = False
        self._lock = threading.Lock()  # one start at a time; close() never takes it

    def is_running(self):
        return self._ready and self._process is not None and self._process.poll() is None

    def start(self):
        with self._lock:
            if self.is_running():
                return
            self._kill()
            port = _free_port()
            command = [os.path.join(self.engine.java_folder, "java.exe"), "-cp",
                       os.path.join(self.engine.root, "LanguageTool-" + LANGUAGE_TOOL_VERSION,
                                    "languagetool-server.jar"),
                       "org.languagetool.server.HTTPServer", "-p", str(port)]
            self._process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            self._job = _end_with_this_process(self._process.pid)
            self._url = f"http://127.0.0.1:{port}/v2/"
            deadline = time.monotonic() + START_TIMEOUT
            while True:
                try:
                    _request(self._url + "languages")
                    # The first check loads the English rules (about 10 seconds).
                    self.check("This is a warm up sentence.")
                    self._ready = True
                    return
                except OSError:
                    if self._closed or self._process.poll() is not None or time.monotonic() >= deadline:
                        self._kill()
                        raise ServerError("The grammar server did not start") from None
                    time.sleep(0.5)

    def check(self, text):
        return parse_matches(text, _request(self._url + "check", {"language": "en-US", "text": text}))

    def correct(self, text, protected):
        self.start()
        return apply_corrections(text, self.check, protected)

    def _kill(self):
        self._ready = False
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.kill()

    def close(self):
        self._closed = True
        self._kill()
