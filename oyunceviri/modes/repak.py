"""repak (https://github.com/trumank/repak) ile Unreal .pak dosyalarını okuma/paketleme."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from ..config import TOOLS_DIR
from ..download import github_asset

DEFAULT_PREFIX = "../../../"


class RepakError(Exception):
    pass


def find_repak(log=print, allow_download: bool = True) -> Path:
    for name in ("repak.exe", "repak"):
        p = TOOLS_DIR / name
        if p.exists():
            return p
    found = shutil.which("repak")
    if found:
        return Path(found)
    if not allow_download:
        raise RepakError("repak bulunamadı.")
    if sys.platform != "win32":
        raise RepakError("repak bulunamadı. 'cargo install --git https://github.com/trumank/repak repak_cli' ile kurabilirsin.")
    z = github_asset("trumank/repak", r"^repak_cli-x86_64-pc-windows-msvc\.zip$", log=log)
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            if n.lower().endswith("repak.exe"):
                with zf.open(n) as src, open(TOOLS_DIR / "repak.exe", "wb") as out:
                    shutil.copyfileobj(src, out)
                return TOOLS_DIR / "repak.exe"
    raise RepakError("İndirilen repak arşivinde repak.exe bulunamadı.")


class Repak:
    def __init__(self, exe: Path, aes_key: str = ""):
        self.exe = Path(exe)
        self.aes_key = aes_key.strip()

    def _run(self, args: list[str], binary: bool = False) -> bytes | str:
        cmd = [str(self.exe)]
        if self.aes_key:
            cmd += ["--aes-key", self.aes_key]
        cmd += args
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        r = subprocess.run(cmd, capture_output=True, creationflags=flags)
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace").strip() or r.stdout.decode("utf-8", "replace").strip()
            low = err.lower()
            if "aes" in low or "encrypt" in low or "decrypt" in low:
                raise RepakError(
                    "Pak dosyası şifreli. Bu oyunun AES anahtarını bulup ayarlar.toml içindeki\n"
                    "[yama] aes_anahtari alanına yazman gerekiyor. Bulamazsan OCR modunu kullan.\n"
                    f"  ({err[:200]})")
            raise RepakError(f"repak hatası: {err[:400]}")
        return r.stdout if binary else r.stdout.decode("utf-8", "replace")

    def info(self, pak: Path) -> dict:
        out = self._run(["info", str(pak)])
        info = {}
        for line in out.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip().lower()] = v.strip()
        m = re.match(r"(V\d+[AB]?)", info.get("version", ""))
        info["version_name"] = m.group(1) if m else "V11"
        return info

    @staticmethod
    def strip_prefix_for(mount_point: str) -> str:
        return DEFAULT_PREFIX if mount_point.startswith(DEFAULT_PREFIX) else mount_point

    def list(self, pak: Path, strip_prefix: str = DEFAULT_PREFIX) -> list[str]:
        out = self._run(["list", "--strip-prefix", strip_prefix, str(pak)])
        return [ln.strip() for ln in out.splitlines() if ln.strip()]

    def get(self, pak: Path, path: str, strip_prefix: str = DEFAULT_PREFIX) -> bytes:
        return self._run(["get", "--strip-prefix", strip_prefix, str(pak), path], binary=True)

    def pack(self, src_dir: Path, out_pak: Path, version: str, mount_point: str = DEFAULT_PREFIX) -> None:
        out_pak.parent.mkdir(parents=True, exist_ok=True)
        tried = []
        for v in dict.fromkeys([version, "V11", "V8B"]):
            try:
                self._run(["pack", "--version", v, "--mount-point", mount_point, "--quiet",
                           str(src_dir), str(out_pak)])
                return
            except RepakError as e:
                tried.append(f"{v}: {e}")
        raise RepakError("Pak oluşturulamadı:\n  " + "\n  ".join(tried))
