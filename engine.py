"""The offline grammar model, downloaded once."""
import hashlib
import os
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    name: str  # the file name, in the model folder
    url: str
    sha256: str
    size: int


# An 8-bit ONNX export of Unbabel/gec-t5_small (Apache-2.0), pinned to one revision.
_BASE = "https://huggingface.co/Alfre9s/ourfamilybook-grammar/resolve/fe8bf126105818519c1c0d82a127202a893f17d3/"
PARTS = (
    Part("encoder_model_quantized.onnx", _BASE + "onnx/encoder_model_quantized.onnx",
         "e0471134a5056029aa0e70f7d79163bffdf8727d9fc0b5c3f2ff2d52ddd13f60", 35_518_131),
    Part("decoder_model_merged_quantized.onnx", _BASE + "onnx/decoder_model_merged_quantized.onnx",
         "a95be6b45241b8f974310bd82a4c0a381a6db4e6e724feb7bf037307b9342be2", 58_611_377),
    Part("tokenizer.json", _BASE + "tokenizer.json",
         "5a1e6d0393c72d2c17483eddef327a7090c9a51989f8f2ebc52d5322dcbcacac", 2_422_434),
)

REQUIRED_FREE_BYTES = 300_000_000


class DownloadError(Exception):
    pass


def _open_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "setup-downloader"})
    return urllib.request.urlopen(request, timeout=60)


class Engine:
    def __init__(self, root, parts=PARTS, open_url=_open_url):
        self.root = root
        self.parts = parts
        self.open_url = open_url

    def path(self, name):
        return os.path.join(self.root, "model", name)

    def is_ready(self):
        return all(os.path.isfile(self.path(part.name)) for part in self.parts)

    def delete(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def download(self, report):
        """Fetch whatever is missing. report(percent) is called as bytes arrive."""
        missing = [part for part in self.parts if not os.path.isfile(self.path(part.name))]
        total = sum(part.size for part in missing)
        done = 0
        os.makedirs(os.path.join(self.root, "model"), exist_ok=True)
        for name in os.listdir(self.root):  # left behind if the app was closed mid-download
            if name.startswith("tmp"):
                shutil.rmtree(os.path.join(self.root, name), ignore_errors=True)
        if total > 1_000_000 and shutil.disk_usage(self.root).free < REQUIRED_FREE_BYTES:
            raise DownloadError("Not enough free disk space")
        for part in missing:
            # A file is moved into place only when complete and verified.
            with tempfile.TemporaryDirectory(dir=self.root) as temp:
                unfinished = os.path.join(temp, part.name)
                digest = hashlib.sha256()
                with self.open_url(part.url) as source, open(unfinished, "wb") as out:
                    while chunk := source.read(256 * 1024):
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        report(min(99, done * 100 // total))
                if digest.hexdigest() != part.sha256:
                    raise DownloadError(f"The {part.name} download is damaged")
                os.replace(unfinished, self.path(part.name))
        report(100)
