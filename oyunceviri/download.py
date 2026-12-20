"""GitHub sürümlerinden dosya indirme (BepInEx, XUnity.AutoTranslator, repak).

İnternet yoksa veya GitHub engelliyse, gereken .zip dosyasını elle indirip
'indirilenler' klasörüne koyman yeterli; program önce oraya bakar.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

import requests

from .config import DOWNLOADS_DIR

UA = {"User-Agent": "Glossa (+https://github.com/Mehmetsndl/glossa)", "Accept": "application/vnd.github+json"}


class DownloadError(Exception):
    pass


def _local_match(pattern: re.Pattern) -> Path | None:
    if not DOWNLOADS_DIR.is_dir():
        return None
    found = [p for p in DOWNLOADS_DIR.iterdir() if p.is_file() and pattern.match(p.name)]
    if not found:
        return None
    return sorted(found, key=lambda p: p.stat().st_mtime)[-1]


def _download(url: str, dest: Path, log=print) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    log(f"İndiriliyor: {url}")
    try:
        with requests.get(url, headers={"User-Agent": UA["User-Agent"]}, stream=True, timeout=60) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            got = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
                    got += len(chunk)
            if total and got != total:
                raise DownloadError(f"İndirme yarım kaldı ({got}/{total} bayt).")
    except requests.RequestException as e:
        tmp.unlink(missing_ok=True)
        raise DownloadError(f"İndirilemedi: {url}\n  {e}") from e
    tmp.replace(dest)
    log(f"  -> {dest.name} ({dest.stat().st_size // 1024} KB)")
    return dest


def github_asset(repo: str, pattern: str, *, prerelease: bool = True, override_url: str = "",
                 log=print) -> Path:
    """repo'nun sürümlerinden adı pattern'e uyan ilk dosyayı indirir (önbellekli)."""
    rx = re.compile(pattern, re.I)
    if override_url:
        name = unquote(PurePosixPath(urlparse(override_url).path).name) or "indirilen.zip"
        dest = DOWNLOADS_DIR / name
        return dest if dest.exists() else _download(override_url, dest, log)
    local = _local_match(rx)
    if local:
        log(f"Hazır dosya kullanılıyor: {local.name}")
        return local
    api = f"https://api.github.com/repos/{repo}/releases?per_page=30"
    try:
        r = requests.get(api, headers=UA, timeout=30)
        r.raise_for_status()
        releases = r.json()
    except (requests.RequestException, ValueError) as e:
        raise DownloadError(
            f"GitHub'a ulaşılamadı ({e}).\n"
            f"Dosyayı https://github.com/{repo}/releases adresinden elle indirip\n"
            f"'{DOWNLOADS_DIR}' klasörüne koyabilirsin."
        ) from e
    for rel in releases:
        if rel.get("draft") or (rel.get("prerelease") and not prerelease):
            continue
        for asset in rel.get("assets", []):
            if rx.match(asset.get("name", "")):
                return _download(asset["browser_download_url"], DOWNLOADS_DIR / asset["name"], log)
    raise DownloadError(
        f"{repo} sürümlerinde uygun dosya bulunamadı (desen: {pattern}).\n"
        f"Elle indirip '{DOWNLOADS_DIR}' klasörüne koyabilirsin."
    )


def safe_extract(zip_path: Path, target: Path, backup_dir: Path | None = None) -> tuple[list[str], list[str]]:
    """Zip'i hedefe açar. (oluşturulan dosyalar, yedeklenen dosyalar) göreli yollarla döner.

    - Zip içinde tek bir üst klasör varsa ve içinde BepInEx/ varsa o klasör atlanır.
    - Zip-slip (../) yolları reddedilir.
    - Var olan bir dosyanın üzerine yazılacaksa önce yedeklenir.
    """
    created: list[str] = []
    backed_up: list[str] = []
    target = target.resolve()
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        prefix = ""
        tops = {n.split("/", 1)[0] for n in z.namelist()}
        if len(tops) == 1:
            top = next(iter(tops))
            if any(n.lower().startswith(f"{top.lower()}/bepinex/") for n in names):
                prefix = top + "/"
        for n in names:
            rel = n[len(prefix):] if prefix and n.startswith(prefix) else n
            if not rel:
                continue
            dest = (target / rel).resolve()
            if target not in dest.parents:
                raise DownloadError(f"Zip içinde güvensiz yol: {n}")
            if dest.exists():
                if backup_dir is not None:
                    b = backup_dir / rel
                    b.parent.mkdir(parents=True, exist_ok=True)
                    if not b.exists():
                        shutil.copy2(dest, b)
                        backed_up.append(rel)
            else:
                created.append(rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    return created, backed_up
