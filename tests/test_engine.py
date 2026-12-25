import hashlib
import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine


def make_zip(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


JAVA = make_zip({"zulu-jre/bin/java.exe": "java"})
TOOL = make_zip({"LanguageTool-6.8/languagetool-server.jar": "jar"})


def part(name, data, folder, check, sha=None):
    return engine.Part(name, f"https://example.test/{name}", sha or hashlib.sha256(data).hexdigest(),
                       len(data), folder, check)


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "engine")
        self.data = {"java": JAVA, "tool": TOOL}
        self.fetched = []

    def make(self, tool_sha=None):
        parts = [part("java", JAVA, "jre", "bin/java.exe"),
                 part("tool", TOOL, "LanguageTool-6.8", "languagetool-server.jar", tool_sha)]

        def open_url(url):
            name = url.rsplit("/", 1)[1]
            self.fetched.append(name)
            return io.BytesIO(self.data[name])

        return engine.Engine(self.root, parts=parts, open_url=open_url)

    def test_download_installs_both_parts_and_reports_progress(self):
        target = self.make()
        self.assertFalse(target.is_ready())
        seen = []
        target.download(seen.append)
        self.assertTrue(target.is_ready())
        self.assertTrue(os.path.isfile(os.path.join(self.root, "jre", "bin", "java.exe")))
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 100)
        self.assertEqual(sorted(os.listdir(self.root)), ["LanguageTool-6.8", "jre"])

    def test_wrong_checksum_installs_nothing_for_that_part(self):
        target = self.make(tool_sha="0" * 64)
        with self.assertRaises(engine.DownloadError):
            target.download(lambda percent: None)
        self.assertFalse(target.is_ready())
        self.assertEqual(os.listdir(self.root), ["jre"])

    def test_retry_only_fetches_what_is_missing(self):
        with self.assertRaises(engine.DownloadError):
            self.make(tool_sha="0" * 64).download(lambda percent: None)
        self.fetched.clear()
        self.make().download(lambda percent: None)
        self.assertEqual(self.fetched, ["tool"])

    def test_leftovers_of_an_interrupted_download_are_removed(self):
        os.makedirs(os.path.join(self.root, "tmp-old"))
        self.make().download(lambda percent: None)
        self.assertNotIn("tmp-old", os.listdir(self.root))

    def test_delete_removes_everything(self):
        target = self.make()
        target.download(lambda percent: None)
        target.delete()
        self.assertFalse(target.is_ready())
        self.assertFalse(os.path.exists(self.root))


if __name__ == "__main__":
    unittest.main()
