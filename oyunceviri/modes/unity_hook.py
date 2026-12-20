"""Mod 1 - Oyun içi çeviri (Unity).

BepInEx (mod yükleyici) + XUnity.AutoTranslator (metin yakalayıcı) kurulur ve XUnity
çeviri için bizim yerel sunucumuza (modes/server.py) yönlendirilir. Oyun ekrana bir
yazı basmadan hemen önce yazı Türkçesiyle değiştirilir: gecikme yok, OCR hatası yok.

Anti-cheat olan oyunlarda bu mod KESİNLİKLE çalıştırılmaz.
Kaldırınca yalnızca bizim eklediğimiz dosyalar silinir, üzerine yazılanlar geri yüklenir.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from ..detect import GameInfo
from ..download import DownloadError, github_asset, safe_extract

MANIFEST = "oyunceviri_kurulum.json"
BACKUP_DIR = "_oyunceviri_yedek"


class HookError(Exception):
    pass


# ---------------------------------------------------------------- ini düzenleyici

def update_ini(path: Path, values: dict[str, dict[str, str]]) -> None:
    """INI dosyasında verilen anahtarları günceller; diğer her şeyi olduğu gibi bırakır."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    for section, kv in values.items():
        start = end = None
        for i, line in enumerate(lines):
            s = line.strip()
            if s.startswith("[") and s.endswith("]"):
                if start is not None and end is None:
                    end = i
                if s[1:-1].strip().lower() == section.lower():
                    start, end = i, None
        if start is None:
            if lines and lines[-1].strip():
                lines.append("")
            lines.append(f"[{section}]")
            start, end = len(lines) - 1, None
        if end is None:
            end = len(lines)
        for key, val in kv.items():
            rx = re.compile(rf"^\s*{re.escape(key)}\s*=", re.I)
            for i in range(start + 1, end):
                if rx.match(lines[i]):
                    lines[i] = f"{key}={val}"
                    break
            else:
                # bölüm sonundaki boş satırlardan önce ekle
                ins = end
                while ins - 1 > start and not lines[ins - 1].strip():
                    ins -= 1
                lines.insert(ins, f"{key}={val}")
                end += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def xunity_settings(cfg: dict) -> dict[str, dict[str, str]]:
    c, u = cfg["ceviri"], cfg["unity"]
    port = int(cfg["sunucu"]["port"])
    behaviour = {"MaxCharactersPerTranslation": "1000"}
    if u.get("ugui_font"):
        behaviour["OverrideFont"] = u["ugui_font"]
    if u.get("yedek_font"):
        behaviour["FallbackFontTextMeshPro"] = u["yedek_font"]
    return {
        # Glossa eklentisi metinleri toplu yollar; yüklenemezse XUnity'nin hazır ucu tek tek sorar
        "Service": {"Endpoint": "GlossaTranslate" if u.get("toplu", True) else "CustomTranslate",
                    "FallbackEndpoint": "CustomTranslate"},
        "General": {"Language": c.get("hedef_dil", "tr"), "FromLanguage": c.get("kaynak_dil", "en")},
        "Custom": {
            "Url": f"http://127.0.0.1:{port}/translate",
            "EnableShortDelay": "True",
            "DisableSpamChecks": "True",
        },
        "Glossa": {
            "Url": f"http://127.0.0.1:{port}/toplu",
            "MaxTranslationsPerRequest": str(int(u.get("toplu_boyut", 40))),
            "MaxConcurrency": "1",
            "BatchDelay": "0.15",
        },
        "Behaviour": behaviour,
    }


# ---------------------------------------------------------------- kurulum

def is_installed(game_dir: Path) -> bool:
    return (game_dir / MANIFEST).exists()


def install(info: GameInfo, cfg: dict, log=print) -> Path:
    if info.anticheat:
        raise HookError("Bu oyunun anti-cheat'i eklenti yüklenmesine izin vermiyor. Dosya yamasını ya da ekran çevirisini kullan.")
    if info.engine != "unity":
        raise HookError("Oyun içi çeviri şimdilik yalnızca Unity oyunlarında çalışıyor.")
    if info.has_melonloader:
        raise HookError("Oyunda MelonLoader kurulu; BepInEx ile çakışır. OCR modunu kullan.")
    if not info.unity_backend:
        raise HookError("Unity türü (Mono/IL2CPP) anlaşılamadı.")
    game_dir = info.game_dir
    if is_installed(game_dir):
        log("Daha önce kurulmuş, sadece ayarlar güncelleniyor.")
        configure(game_dir, cfg)
        return game_dir

    arch = info.arch if info.arch in ("x64", "x86") else "x64"
    il2cpp = info.unity_backend == "il2cpp"
    u = cfg["unity"]
    manifest = {"surum": 1, "tarih": time.strftime("%Y-%m-%d %H:%M"), "bepinex_bizden": False,
                "unity": info.unity_backend, "dosyalar": [], "yedekler": []}
    backup = game_dir / BACKUP_DIR

    try:
        if info.has_bepinex:
            need = 6 if il2cpp else 5
            if info.bepinex_major and info.bepinex_major != need:
                raise HookError(f"Oyunda BepInEx {info.bepinex_major} kurulu ama bu oyun için BepInEx {need} gerekiyor.")
            log("BepInEx zaten kurulu, sadece XUnity.AutoTranslator eklenecek.")
        else:
            if il2cpp:
                zip_path = github_asset("BepInEx/BepInEx", rf"^BepInEx-Unity\.IL2CPP-win-{arch}-6\..*\.zip$",
                                        override_url=u.get("bepinex_il2cpp_url", ""), log=log)
            else:
                zip_path = github_asset("BepInEx/BepInEx", rf"^BepInEx_win_{arch}_5\.[\d.]+\.zip$",
                                        prerelease=False, override_url=u.get("bepinex_url", ""), log=log)
            created, backed = safe_extract(zip_path, game_dir, backup)
            manifest["dosyalar"] += created
            manifest["yedekler"] += backed
            manifest["bepinex_bizden"] = True
            log(f"BepInEx kuruldu ({len(created)} dosya).")

        if il2cpp:
            xz = github_asset("bbepis/XUnity.AutoTranslator", r"^XUnity\.AutoTranslator-BepInEx-IL2CPP-[\d.]+\.zip$",
                              override_url=u.get("xunity_il2cpp_url", ""), log=log)
        else:
            xz = github_asset("bbepis/XUnity.AutoTranslator", r"^XUnity\.AutoTranslator-BepInEx-[\d.]+\.zip$",
                              override_url=u.get("xunity_url", ""), log=log)
        created, backed = safe_extract(xz, game_dir, backup)
        manifest["dosyalar"] += created
        manifest["yedekler"] += backed
        log(f"XUnity.AutoTranslator kuruldu ({len(created)} dosya).")
    except DownloadError as e:
        _write_manifest(game_dir, manifest)
        uninstall(game_dir, log=lambda *_: None)
        raise HookError(str(e)) from e
    except Exception:
        _write_manifest(game_dir, manifest)
        uninstall(game_dir, log=lambda *_: None)
        raise

    ini = game_dir / "BepInEx" / "config" / "AutoTranslatorConfig.ini"
    manifest["ayar_bizden"] = not ini.exists()
    _write_manifest(game_dir, manifest)
    configure(game_dir, cfg)
    log("Ayarlar yazıldı: BepInEx/config/AutoTranslatorConfig.ini")
    if il2cpp:
        log("Not: IL2CPP oyunlarda BepInEx ilk açılışta hazırlık yapar, oyun 1-3 dakika geç açılabilir.")
    return game_dir


PLUGIN_NAME = "GlossaTranslate.dll"


def plugin_source() -> Path | None:
    """Programla gelen toplu çeviri eklentisi (kurulum dosyasında var; kaynak koddan çalışırken olmayabilir)."""
    from ..config import RES_DIR
    for p in (RES_DIR / "xunity" / PLUGIN_NAME, RES_DIR / "packaging" / "xunity" / "bin" / PLUGIN_NAME):
        if p.is_file():
            return p
    return None


def deploy_plugin(game_dir: Path) -> Path | None:
    """Eklentiyi XUnity'nin Translators klasörüne (CustomTranslate.dll'nin yanına) koyar."""
    src = plugin_source()
    if src is None:
        return None
    found = sorted((game_dir / "BepInEx").rglob("CustomTranslate.dll"))
    if not found:
        return None
    dest = found[0].parent / PLUGIN_NAME
    if not dest.exists() or dest.read_bytes() != src.read_bytes():
        shutil.copy2(src, dest)
    mpath = game_dir / MANIFEST
    if mpath.exists():                      # kaldırırken silinsin
        m = json.loads(mpath.read_text(encoding="utf-8"))
        rel = dest.relative_to(game_dir).as_posix()
        if rel not in m.get("dosyalar", []):
            m.setdefault("dosyalar", []).append(rel)
            _write_manifest(game_dir, m)
    return dest


# Son yapılandırmada oyunun yeniden açılmasını gerektiren bir değişiklik oldu mu (oyun klasörü -> bool)
RESTART_NEEDED: dict[str, bool] = {}


def configure(game_dir: Path, cfg: dict) -> bool:
    """Ayarları ve eklentiyi yazar. XUnity ayarları sadece oyun açılırken okuduğu için bir şey
    değiştiyse True döner (oyun açıksa bir kez yeniden başlatılmalı)."""
    settings = xunity_settings(cfg)
    found = sorted((game_dir / "BepInEx").rglob(PLUGIN_NAME)) if (game_dir / "BepInEx").is_dir() else []
    before_dll = found[0].read_bytes() if found else b""
    if deploy_plugin(game_dir) is None:     # eklenti yoksa tek tek soran hazır uca dön
        settings["Service"]["Endpoint"] = "CustomTranslate"
    found = sorted((game_dir / "BepInEx").rglob(PLUGIN_NAME)) if (game_dir / "BepInEx").is_dir() else []
    after_dll = found[0].read_bytes() if found else b""
    ini = game_dir / "BepInEx" / "config" / "AutoTranslatorConfig.ini"
    before = ini.read_text(encoding="utf-8", errors="replace") if ini.exists() else ""
    update_ini(ini, settings)
    changed = before != ini.read_text(encoding="utf-8", errors="replace") or before_dll != after_dll
    RESTART_NEEDED[str(game_dir)] = changed
    return changed


def _write_manifest(game_dir: Path, manifest: dict) -> None:
    (game_dir / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- kaldırma

_OUR_PLUGINS = ("xunity",)


def uninstall(game_dir: Path, log=print) -> bool:
    mpath = game_dir / MANIFEST
    if not mpath.exists():
        log("Bu oyunda Glossa kurulumu bulunamadı.")
        return False
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    removed = 0
    for rel in manifest.get("dosyalar", []):
        p = game_dir / rel
        if p.is_file():
            p.unlink()
            removed += 1
    backup = game_dir / BACKUP_DIR
    for rel in manifest.get("yedekler", []):
        b = backup / rel
        if b.exists():
            (game_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(b, game_dir / rel)
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)

    bep = game_dir / "BepInEx"
    if manifest.get("bepinex_bizden") and bep.is_dir():
        plugins = bep / "plugins"
        others = [p.name for p in plugins.iterdir()] if plugins.is_dir() else []
        others = [n for n in others if not n.lower().startswith(_OUR_PLUGINS)]
        if others:
            log("BepInEx klasöründe başka modlar var, BepInEx klasörü silinmedi: " + ", ".join(others[:5]))
        else:
            shutil.rmtree(bep, ignore_errors=True)
    elif bep.is_dir() and manifest.get("ayar_bizden"):
        # BepInEx bizden değilse yalnızca bizim oluşturduğumuz XUnity ayarını sil
        (bep / "config" / "AutoTranslatorConfig.ini").unlink(missing_ok=True)
    _remove_empty_dirs(game_dir, manifest.get("dosyalar", []))
    mpath.unlink()
    log(f"Kaldırıldı ({removed} dosya silindi). Oyun orijinal haline döndü.")
    return True


def _remove_empty_dirs(game_dir: Path, rels: list[str]) -> None:
    dirs = sorted({(game_dir / r).parent for r in rels}, key=lambda p: -len(p.parts))
    for d in dirs:
        while d != game_dir and game_dir in d.parents:
            try:
                d.rmdir()
            except OSError:
                break
            d = d.parent
