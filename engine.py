"""The offline grammar engine: LanguageTool plus its own Java, downloaded once."""
import hashlib
import os
import shutil
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass

LANGUAGE_TOOL_VERSION = "6.8"


@dataclass(frozen=True)
class Part:
    name: str
    url: str
    sha256: str
    size: int
    folder: str  # where it is installed, under the engine folder
    check: str   # a file that exists only when the install is complete


PARTS = (
    Part("Java",
         "https://cdn.azul.com/zulu/bin/zulu17.70.201-ca-jre17.0.21.1-win_x64.zip",
         "7ac4b62ed405c724dfd5731442f77a655d0bfc8dd3e92921702292280aa75f55",
         43_879_600, "jre", "bin/java.exe"),
    # The checksum is the one language_tool_python ships for this version.
    Part("LanguageTool",
         "https://github.com/jxmorris12/language_tool_python/releases/download/"
         f"LanguageTool-{LANGUAGE_TOOL_VERSION}/LanguageTool-{LANGUAGE_TOOL_VERSION}.zip",
         "6a7f6b67b779ae9505f7579f0c41453ea8d1bd72ae750bdc2c55ba974281467d",
         258_510_816, f"LanguageTool-{LANGUAGE_TOOL_VERSION}", "languagetool-server.jar"),
)

REQUIRED_FREE_BYTES = 1_200_000_000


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

    @property
    def java_folder(self):
        return os.path.join(self.root, "jre", "bin")

    def _installed(self, part):
        return os.path.isfile(os.path.join(self.root, part.folder, part.check))

    def is_ready(self):
        return all(self._installed(part) for part in self.parts)

    def delete(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def download(self, report):
        """Install whatever is missing. report(percent) is called as bytes arrive."""
        missing = [part for part in self.parts if not self._installed(part)]
        total = sum(part.size for part in missing)
        done = 0
        os.makedirs(self.root, exist_ok=True)
        for name in os.listdir(self.root):  # left behind if the app was closed mid-download
            if name.startswith("tmp"):
                shutil.rmtree(os.path.join(self.root, name), ignore_errors=True)
        if total > 1_000_000 and shutil.disk_usage(self.root).free < REQUIRED_FREE_BYTES:
            raise DownloadError("Not enough free disk space")
        for part in missing:
            # Everything is built in a temporary folder and moved into place at the
            # end, so a failed download never looks installed.
            with tempfile.TemporaryDirectory(dir=self.root) as temp:
                archive = os.path.join(temp, "download.zip")
                digest = hashlib.sha256()
                with self.open_url(part.url) as source, open(archive, "wb") as out:
                    while chunk := source.read(256 * 1024):
                        out.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        report(min(99, done * 100 // total))
                if digest.hexdigest() != part.sha256:
                    raise DownloadError(f"The {part.name} download is damaged")
                unpacked = os.path.join(temp, "unpacked")
                with zipfile.ZipFile(archive) as z:
                    z.extractall(unpacked)
                (top,) = os.listdir(unpacked)
                target = os.path.join(self.root, part.folder)
                shutil.rmtree(target, ignore_errors=True)
                os.replace(os.path.join(unpacked, top), target)
        report(100)
