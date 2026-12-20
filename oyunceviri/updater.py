"""GitHub Releases üzerinden sürüm takibi ve kendini güncelleme.

Yeni sürüm yayınlamak: oyunceviri/__init__.py içindeki __version__'ı artır, commit'le,
`git tag v0.3.1 && git push --tags`. GitHub Actions Glossa-Setup-0.3.1.exe'yi derleyip
sürüm olarak yayınlar; kurulu programlar bir sonraki açılışta haber verir.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import requests

from . import __version__
from .about import APP_REPO

API = "https://api.github.com"
SETUP_RE = re.compile(r"^Glossa[-_ ]Setup[-_ ]v?[\d.]+.*\.exe$", re.I)
SILENT_ARGS = ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS"]


class UpdateError(Exception):
    pass


@dataclass
class Release:
    version: str
    tag: str
    notes: str
    page: str
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0
    sha256: str = ""


def parse_version(v: str) -> tuple:
    """'v0.3.10' -> (0, 3, 10). Ön sürüm eki ('-beta.2') sayılardan sonra küçük kalır."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)(.*)$", v or "")
    if not m:
        return (0,)
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums = nums + (0,) * (3 - len(nums)) if len(nums) < 3 else nums
    suffix = m.group(2).strip("-+. ")
    return nums + ((0, suffix) if suffix else (1, ""))


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": f"Glossa/{__version__}", "Accept": "application/vnd.github+json"})
    return s


def latest(repo: str = APP_REPO, timeout: float = 10, session: requests.Session | None = None) -> Release:
    s = session or _session()
    try:
        r = s.get(f"{API}/repos/{repo}/releases/latest", timeout=timeout)
    except requests.RequestException as e:
        raise UpdateError(f"Güncelleme sunucusuna ulaşılamadı: {e}") from e
    if r.status_code == 404:
        raise UpdateError("Henüz yayınlanmış bir sürüm yok.")
    if r.status_code == 403:
        raise UpdateError("GitHub şu an çok fazla istek aldığı için yanıt vermedi; biraz sonra tekrar dene.")
    if not r.ok:
        raise UpdateError(f"Güncelleme bilgisi alınamadı (HTTP {r.status_code}).")
    d = r.json()
    tag = d.get("tag_name", "")
    rel = Release(version=tag.lstrip("vV"), tag=tag, notes=(d.get("body") or "").strip(),
                  page=d.get("html_url") or f"https://github.com/{repo}/releases")
    sums = None
    for a in d.get("assets", []):
        name = a.get("name", "")
        if SETUP_RE.match(name) and not rel.asset_url:
            rel.asset_name, rel.asset_url, rel.asset_size = name, a.get("browser_download_url", ""), a.get("size", 0)
            dg = a.get("digest") or ""
            if dg.startswith("sha256:"):
                rel.sha256 = dg[7:].lower()
        elif name.lower().endswith((".sha256", "sha256sums.txt")):
            sums = a.get("browser_download_url")
    if rel.asset_url and not rel.sha256 and sums:
        try:
            txt = s.get(sums, timeout=timeout).text
            for line in txt.splitlines():
                parts = line.split()
                if parts and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]) and (
                        len(parts) == 1 or parts[-1].lstrip("*") == rel.asset_name):
                    rel.sha256 = parts[0].lower()
                    break
        except requests.RequestException:
            pass
    return rel


def check(repo: str = APP_REPO, current: str = __version__, skip: str = "") -> Release | None:
    """Yeni sürüm varsa döndürür, yoksa None. Ağ hatalarında UpdateError fırlatır."""
    rel = latest(repo)
    if not rel.version or not is_newer(rel.version, current):
        return None
    if skip and rel.version == skip.lstrip("vV"):
        return None
    return rel


def download(rel: Release, dest_dir: Path | None = None, progress=None, cancelled=lambda: False,
             session: requests.Session | None = None) -> Path:
    if not rel.asset_url:
        raise UpdateError("Bu sürümde kurulum dosyası bulunamadı.")
    dest_dir = Path(dest_dir or Path(tempfile.gettempdir()) / "GlossaGuncelleme")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / rel.asset_name
    tmp = dest.with_suffix(".part")
    h = hashlib.sha256()
    got = 0
    s = session or _session()
    try:
        with s.get(rel.asset_url, stream=True, timeout=60, headers={"Accept": "application/octet-stream"}) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or rel.asset_size or 0)
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    if cancelled():
                        raise UpdateError("İndirme durduruldu.")
                    f.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if progress:
                        progress(got, total)
    except requests.RequestException as e:
        tmp.unlink(missing_ok=True)
        raise UpdateError(f"Güncelleme indirilemedi: {e}") from e
    except UpdateError:
        tmp.unlink(missing_ok=True)
        raise
    if rel.asset_size and got != rel.asset_size:
        tmp.unlink(missing_ok=True)
        raise UpdateError(f"İndirme yarım kaldı ({got}/{rel.asset_size} bayt). Tekrar dene.")
    if rel.sha256 and h.hexdigest() != rel.sha256:
        tmp.unlink(missing_ok=True)
        raise UpdateError("İndirilen dosya doğrulanamadı (SHA-256 tutmuyor). Güvenlik için kurulmadı.")
    tmp.replace(dest)
    return dest


def can_self_install() -> bool:
    """Kurulu Glossa.exe ise kendini güncelleyebilir; kaynak koddan çalışırken sürüm sayfası açılır."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def launch_installer(path: Path) -> None:
    """Kurulumu sessizce başlatır. Kurulum bitince Glossa'yı yeniden açar; çağıran hemen kapanmalı."""
    if sys.platform != "win32":
        raise UpdateError("Otomatik kurulum yalnızca Windows'ta çalışır.")
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    log = Path(tempfile.gettempdir()) / "GlossaGuncelleme" / "kurulum.log"
    subprocess.Popen([str(path), *SILENT_ARGS, f"/LOG={log}"], creationflags=flags, close_fds=True,
                     cwd=os.path.dirname(path))


def cleanup_old(keep: str = "") -> None:
    d = Path(tempfile.gettempdir()) / "GlossaGuncelleme"
    if d.is_dir():
        for p in d.glob("*.exe"):
            if p.name != keep:
                try:
                    p.unlink()
                except OSError:
                    pass
