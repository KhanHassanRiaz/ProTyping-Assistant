import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import grammar


class FakeProcess:
    pid = 1

    def __init__(self, exit_code=None):
        self.exit_code = exit_code
        self.killed = False

    def poll(self):
        return -9 if self.killed else self.exit_code

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.started = []
        engine = mock.Mock(root="E:/engine", java_folder="E:/engine/jre/bin")
        self.server = grammar.GrammarServer(engine)
        self.patch(grammar, "_end_with_this_process", lambda pid: 1)
        self.patch(grammar.time, "sleep", lambda seconds: None)

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def popen(self, exit_code=None):
        def start(command, **options):
            self.started.append((command, options, FakeProcess(exit_code)))
            return self.started[-1][2]

        self.patch(grammar.subprocess, "Popen", start)

    def test_one_hidden_bundled_java_is_started_and_reused(self):
        self.popen()
        self.patch(grammar, "_request", lambda url, data=None: {"matches": []})
        self.server.start()
        self.server.start()
        ((command, options, _),) = self.started
        self.assertEqual(command[0], os.path.join("E:/engine/jre/bin", "java.exe"))
        self.assertTrue(options["creationflags"] & grammar.subprocess.CREATE_NO_WINDOW)

    def test_a_server_that_never_answers_is_killed_and_not_retried(self):
        self.popen()

        def silent(url, data=None):
            raise OSError

        self.patch(grammar, "_request", silent)
        self.patch(grammar, "START_TIMEOUT", 0)
        with self.assertRaises(grammar.ServerError):
            self.server.start()
        self.assertEqual([p.killed for _, _, p in self.started], [True])

    def test_close_does_not_wait_for_a_start_in_progress(self):
        self.popen()

        def quit_while_starting(url, data=None):
            self.server.close()
            raise OSError

        self.patch(grammar, "_request", quit_while_starting)
        with self.assertRaises(grammar.ServerError):
            self.server.start()
        self.assertTrue(self.started[0][2].killed)

    def test_local_requests_never_use_a_proxy(self):
        self.assertEqual([h for h in grammar._opener.handlers if type(h).__name__ == "ProxyHandler"], [])


if __name__ == "__main__":
    unittest.main()
