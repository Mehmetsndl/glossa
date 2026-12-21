"""retoc (https://github.com/trumank/retoc) ile Unreal Engine 5 IoStore (.utoc/.ucas) mod paketi üretme.

UE5 oyunlarının çoğu, yanında .utoc/.ucas olmayan bir mod .pak dosyasını yüklemez. Dil dosyaları
(.locres) yine .pak içinde durur; retoc'un to-zen komutu bizim .pak'ımızı aynı içerikle
.pak + .utoc + .ucas üçlüsüne çevirir.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from ..config import TOOLS_DIR
from ..download import github_asset


class RetocError(Exception):
    pass


def find_retoc(log=print, allow_download: bool = True) -> Path:
    for name in ("retoc.exe", "retoc"):
        p = TOOLS_DIR / name
        if p.exists():
            return p
    found = shutil.which("retoc")
    if found:
        return Path(found)
    if not allow_download or sys.platform != "win32":
        raise RetocError("retoc bulunamadı.")
    z = github_asset("trumank/retoc", r"^retoc_cli-x86_64-pc-windows-msvc\.zip$", log=log)
    TOOLS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(z) as zf:
        for n in zf.namelist():
            if n.lower().endswith("retoc.exe"):
                with zf.open(n) as src, open(TOOLS_DIR / "retoc.exe", "wb") as out:
                    shutil.copyfileobj(src, out)
                return TOOLS_DIR / "retoc.exe"
    raise RetocError("İndirilen retoc arşivinde retoc.exe bulunamadı.")


_VER_A = re.compile(rb"\+\+UE([45])\+Release-(\d)\.(\d{1,2})")
_VER_W = re.compile(rb"\+\x00\+\x00U\x00E\x00([45])\x00\+\x00R\x00e\x00l\x00e\x00a\x00s\x00e\x00-\x00"
                    rb"(\d)\x00\.\x00(\d)\x00(\d)?\x00?")


def engine_version(exe: Path | None, limit: int = 400 * 1024 * 1024) -> str:
    """Oyunun exe'sindeki "++UE5+Release-5.4" izinden motor sürümünü bulur: "UE5_4". Bulamazsa ""."""
    if not exe or not Path(exe).is_file():
        return ""
    tail, read = b"", 0
    with open(exe, "rb") as f:
        while read < limit:
            chunk = f.read(8 * 1024 * 1024)
            if not chunk:
                break
            read += len(chunk)
            buf = tail + chunk
            m = _VER_A.search(buf)
            if m:
                return f"UE{m.group(1).decode()}_{int(m.group(3))}"
            m = _VER_W.search(buf)
            if m:
                return f"UE{m.group(1).decode()}_{int(m.group(3) + (m.group(4) or b''))}"
            tail = buf[-96:]
    return ""


def to_zen(retoc: Path, legacy_pak: Path, out_utoc: Path, version: str, aes_key: str = "", log=print) -> list[Path]:
    """legacy .pak -> out_utoc ile aynı adlı .pak + .utoc + .ucas. Oluşan dosyaları döndürür."""
    out_utoc.parent.mkdir(parents=True, exist_ok=True)
    args = [str(retoc)]
    if aes_key:
        args += ["--aes-key", aes_key]
    args += ["to-zen", str(legacy_pak), str(out_utoc), "--version", version]
    flags = 0x08000000 if sys.platform == "win32" else 0      # CREATE_NO_WINDOW
    r = subprocess.run(args, capture_output=True, text=True, creationflags=flags, timeout=600)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        raise RetocError("retoc: " + " | ".join(msg))
    made = [out_utoc.with_suffix(s) for s in (".pak", ".utoc", ".ucas")]
    missing = [p.name for p in made if not p.exists()]
    if missing:
        raise RetocError("retoc dosyaları üretmedi: " + ", ".join(missing))
    return made
