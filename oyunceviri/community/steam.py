"""Steam bilgisi: oyun klasöründen uygulama numarası (appid) ve kapak görselleri."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import requests

from ..config import PROFILES_DIR

CDN = "https://cdn.cloudflare.steamstatic.com/steam/apps/{appid}/{name}"
KINDS = {"kapak": "library_600x900.jpg", "afis": "library_hero.jpg", "baslik": "header.jpg"}


def find_appid(game_dir: Path, lookup: bool = True) -> str:
    """Oyunun Steam numarası. Steam oyunlarında yerel kayıttan; Epic/GOG/diğer oyunlarda oyunun
    adıyla Steam'de arar (arka planda, bir kez; sonuç saklanır). Bulunamazsa ""."""
    appid = _steam_manifest_appid(game_dir)
    if appid:
        return appid
    key = str(Path(game_dir)).lower()
    cache = _match_cache()
    if key in cache:
        return cache[key]
    if lookup:
        _lookup_later(Path(game_dir))
    return ""


def _steam_manifest_appid(game_dir: Path) -> str:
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



# ------------------------------------------------------------------ Steam dışı oyunlar (Epic, GOG, ...)

_MATCH_FILE = "eslesme.json"
_match_lock = threading.Lock()
_match: dict[str, str] | None = None
_looking: set[str] = set()
listeners: list = []          # bulununca çağrılır: fn(game_dir: Path, appid: str)


def _match_cache() -> dict[str, str]:
    global _match
    if _match is None:
        import json
        try:
            _match = json.loads((PROFILES_DIR / "_gorseller" / _MATCH_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _match = {}
    return _match


def _save_match(key: str, appid: str) -> None:
    import json
    with _match_lock:
        m = _match_cache()
        m[key] = appid
        f = PROFILES_DIR / "_gorseller" / _MATCH_FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def epic_manifests() -> list[dict]:
    """Epic Games Launcher'ın kurulu oyun kayıtları (DisplayName, InstallLocation, ...)."""
    import json
    import os
    base = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
    out = []
    if base.is_dir():
        for f in base.glob("*.item"):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8", errors="replace")))
            except (OSError, ValueError):
                pass
    return out


def display_name(game_dir: Path, manifests: list[dict] | None = None) -> str:
    """Oyunun gerçek adı: Epic kaydı > GOG bilgi dosyası > klasör adı (BoşluksuzAd -> Boşluksuz Ad)."""
    import json
    gd = str(Path(game_dir)).rstrip("\\/").lower()
    for m in (manifests if manifests is not None else epic_manifests()):
        loc = str(m.get("InstallLocation", "")).rstrip("\\/").lower()
        if loc and loc == gd and m.get("DisplayName"):
            return str(m["DisplayName"])
    for info in Path(game_dir).glob("goggame-*.info"):
        try:
            name = json.loads(info.read_text(encoding="utf-8", errors="replace")).get("name")
            if name:
                return str(name)
        except (OSError, ValueError):
            pass
    name = Path(game_dir).name
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)          # HellLetLoose -> Hell Let Loose
    return re.sub(r"[_\-.]+", " ", name).strip()


def _norm(s: str) -> str:
    s = re.sub(r"[™®©]", "", s.lower())
    s = re.sub(r"\b(the|edition|definitive|remastered|goty|game of the year|deluxe|complete)\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


def best_match(name: str, items: list[dict]) -> str:
    """Steam araması sonuçlarından adı gerçekten tutanı seçer; emin değilse ""."""
    import difflib
    want = _norm(name)
    if len(want) < 3:
        return ""
    best, score = "", 0.0
    for it in items:
        got = _norm(it.get("name", ""))
        if not got:
            continue
        sc = 1.0 if got == want else difflib.SequenceMatcher(None, want, got).ratio()
        if sc > score:
            best, score = it["appid"], sc
    return best if score >= 0.9 else ""


def _lookup_later(game_dir: Path) -> None:
    key = str(game_dir).lower()
    with _match_lock:
        if key in _looking:
            return
        _looking.add(key)

    def work():
        appid = ""
        try:
            appid = best_match(display_name(game_dir), search(display_name(game_dir)))
        except Exception:  # noqa: BLE001
            pass
        _save_match(key, appid)
        with _match_lock:
            _looking.discard(key)
        if appid:
            for fn in list(listeners):
                try:
                    fn(game_dir, appid)
                except Exception:  # noqa: BLE001
                    pass
    threading.Thread(target=work, daemon=True).start()
