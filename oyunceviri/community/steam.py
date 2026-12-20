"""Steam bilgisi: oyun klasöründen uygulama numarası (appid) ve kapak görselleri."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import requests

from ..config import PROFILES_DIR

CDN = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/{name}"
KINDS = {"kapak": "library_600x900.jpg", "afis": "library_hero.jpg", "baslik": "header.jpg"}


def find_appid(game_dir: Path) -> str:
    """...\\steamapps\\common\\<Oyun> klasöründen appmanifest_<appid>.acf dosyasını bulur."""
    p = Path(game_dir)
    for parent in [p, *p.parents]:
        if parent.name.lower() == "common" and parent.parent.name.lower() == "steamapps":
            steamapps = parent.parent
            rel = p.relative_to(parent).parts
            installdir = rel[0] if rel else ""
            for acf in steamapps.glob("appmanifest_*.acf"):
                try:
                    text = acf.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                m = re.search(r'"installdir"\s+"([^"]+)"', text)
                if m and m.group(1).lower() == installdir.lower():
                    a = re.search(r'"appid"\s+"(\d+)"', text)
                    return a.group(1) if a else acf.stem.split("_", 1)[1]
            break
    return ""


def cover_path(appid: str, kind: str = "kapak") -> Path:
    return PROFILES_DIR / "_gorseller" / f"{appid}_{kind}.jpg"


_lock = threading.Lock()


def fetch(appid: str, kind: str = "kapak") -> Path | None:
    """Görseli indirir (bir kez); yoksa None. Arka planda çağrılmalı."""
    if not appid:
        return None
    out = cover_path(appid, kind)
    if out.exists() and out.stat().st_size > 0:
        return out
    miss = out.with_suffix(".yok")
    if miss.exists():
        return None
    names = [KINDS[kind]] + ([KINDS["baslik"]] if kind != "baslik" else [])
    for name in names:
        try:
            r = requests.get(CDN.format(appid=appid, name=name), timeout=15)
        except requests.RequestException:
            return None
        if r.ok and r.content[:3] == b"\xff\xd8\xff":
            with _lock:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(r.content)
            return out
    out.parent.mkdir(parents=True, exist_ok=True)
    miss.write_text("")
    return None


STORE_SEARCH = "https://store.steampowered.com/api/storesearch/"


def search(name: str, limit: int = 8, session=None) -> list[dict]:
    """Oyun adını Steam mağazasında arar: [{"appid": "...", "name": "..."}]. İnternet yoksa []."""
    name = re.sub(r"[™®©]", "", name or "").strip()
    if len(name) < 2:
        return []
    s = session or requests
    try:
        r = s.get(STORE_SEARCH, params={"term": name, "l": "turkish", "cc": "TR"}, timeout=12)
        items = r.json().get("items", []) if r.ok else []
    except (requests.RequestException, ValueError):
        return []
    out = [{"appid": str(i["id"]), "name": i.get("name", "")} for i in items if i.get("type", "app") == "app"]
    want = re.sub(r"[^a-z0-9]", "", name.lower())
    out.sort(key=lambda x: re.sub(r"[^a-z0-9]", "", x["name"].lower()) != want)   # tam eşleşme başa
    return out[:limit]
