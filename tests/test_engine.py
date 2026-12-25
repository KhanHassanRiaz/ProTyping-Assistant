import hashlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine

DATA = {"encoder.onnx": b"encoder", "tokenizer.json": b"tokens"}


def part(name, sha=None):
    data = DATA[name]
    return engine.Part(name, f"https://example.test/{name}", sha or hashlib.sha256(data).hexdigest(), len(data))


class EngineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "engine")
        self.fetched = []

    def make(self, tokenizer_sha=None):
        def open_url(url):
            name = url.rsplit("/", 1)[1]
            self.fetched.append(name)
            return io.BytesIO(DATA[name])

        parts = [part("encoder.onnx"), part("tokenizer.json", tokenizer_sha)]
        return engine.Engine(self.root, parts=parts, open_url=open_url)

    def installed(self):
        return sorted(os.listdir(os.path.join(self.root, "model")))

    def test_download_installs_every_file_and_reports_progress(self):
        target = self.make()
        self.assertFalse(target.is_ready())
        seen = []
        target.download(seen.append)
        self.assertTrue(target.is_ready())
        self.assertEqual(self.installed(), ["encoder.onnx", "tokenizer.json"])
        self.assertEqual(os.listdir(self.root), ["model"])
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 100)

    def test_a_damaged_file_is_not_installed(self):
        target = self.make(tokenizer_sha="0" * 64)
        with self.assertRaises(engine.DownloadError):
            target.download(lambda percent: None)
        self.assertFalse(target.is_ready())
        self.assertEqual(self.installed(), ["encoder.onnx"])

    def test_retry_only_fetches_what_is_missing(self):
        with self.assertRaises(engine.DownloadError):
            self.make(tokenizer_sha="0" * 64).download(lambda percent: None)
        self.fetched.clear()
        self.make().download(lambda percent: None)
        self.assertEqual(self.fetched, ["tokenizer.json"])

    def test_leftovers_of_an_interrupted_download_are_removed(self):
        os.makedirs(os.path.join(self.root, "tmp-old"))
        self.make().download(lambda percent: None)
        self.assertNotIn("tmp-old", os.listdir(self.root))

    def test_delete_removes_everything(self):
        target = self.make()
        target.download(lambda percent: None)
        target.delete()
        self.assertFalse(os.path.exists(self.root))


if __name__ == "__main__":
    unittest.main()
