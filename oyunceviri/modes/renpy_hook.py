"""Ren'Py oyunlarında oyun içi çeviri.

Oyunun game/ klasörüne zz_glossa.rpy koyulur. Betik Ren'Py'ın config.replace_text ve
config.say_menu_text_filter kancalarıyla ekrana gelen her yazıyı (diyalog, seçenek, menü) yakalar,
bilinmeyenleri arka planda Glossa'nın yerel sunucusuna (POST /toplu) toplu sorar, gelen
çeviriyi game/glossa_ceviri.json dosyasına yazar ve ekranı yeniler. Bir kez çevrilen yazı sonra
Glossa kapalıyken de Türkçe görünür.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..detect import GameInfo

SCRIPT_NAME = "zz_glossa.rpy"
CACHE_NAME = "glossa_ceviri.json"
MANIFEST = "glossa_renpy.json"

# Ren'Py 7 (Python 2.7) ve 8 (Python 3) ile uyumlu olmalı: f-string yok, unicode dikkatli.
SCRIPT = r'''# Glossa oyun içi çeviri (otomatik oluşturuldu; silersen çeviri kapanır)
init 999 python:
    import base64 as _g_b64, json as _g_json, os as _g_os, threading as _g_thr, time as _g_time
    try:
        from urllib.request import urlopen as _g_urlopen, Request as _g_Request
    except ImportError:
        from urllib2 import urlopen as _g_urlopen, Request as _g_Request

    _g_url = "http://127.0.0.1:__PORT__/toplu"
    _g_file = _g_os.path.join(config.gamedir, "__CACHE__")
    _g_lock = _g_thr.Lock()
    _g_cache = {}
    _g_queue = []
    _g_seen = set()
    try:
        with open(_g_file, "rb") as _f:
            _g_cache = _g_json.loads(_f.read().decode("utf-8"))
    except Exception:
        _g_cache = {}
    _g_out = set(_g_cache.values())        # zaten Türkçe olan yazılar tekrar sorulmasın

    def _g_u(s):
        try:
            return s if isinstance(s, unicode) else s.decode("utf-8")   # Python 2
        except NameError:
            return s                                                    # Python 3

    def _g_lookup(s):
        if not s or len(s) < 2:
            return s
        s = _g_u(s)
        if s in _g_out:
            return s
        t = _g_cache.get(s)
        if t is not None:
            return t
        with _g_lock:
            if s not in _g_seen:
                _g_seen.add(s)
                _g_queue.append(s)
        return s

    def _g_save():
        try:
            tmp = _g_file + ".tmp"
            with open(tmp, "wb") as f:
                f.write(_g_json.dumps(_g_cache, ensure_ascii=False).encode("utf-8"))
            if _g_os.path.exists(_g_file):
                _g_os.remove(_g_file)
            _g_os.rename(tmp, _g_file)
        except Exception:
            pass

    def _g_worker():
        while True:
            _g_time.sleep(0.15)
            with _g_lock:
                batch, _g_queue[:] = _g_queue[:40], _g_queue[40:]
            if not batch:
                continue
            body = "from=en\nto=tr\n" + "".join(
                _g_b64.b64encode(t.encode("utf-8")).decode("ascii") + "\n" for t in batch)
            try:
                req = _g_Request(_g_url, data=body.encode("utf-8"), headers={"Content-Type": "text/plain"})
                lines = _g_urlopen(req, timeout=60).read().decode("utf-8").splitlines()
            except Exception:
                with _g_lock:                       # Glossa kapalı: sonra tekrar dene
                    _g_queue[:0] = batch
                _g_time.sleep(2)
                continue
            if len(lines) != len(batch):
                continue
            for src, line in zip(batch, lines):
                t = _g_b64.b64decode(line).decode("utf-8")
                _g_cache[src] = t
                _g_out.add(t)
            _g_save()
            try:
                renpy.invoke_in_main_thread(renpy.restart_interaction)
            except Exception:
                try:
                    renpy.restart_interaction()
                except Exception:
                    pass

    _g_t = _g_thr.Thread(target=_g_worker)
    _g_t.daemon = True
    _g_t.start()

    _g_old_replace = getattr(config, "replace_text", None)
    _g_old_filter = getattr(config, "say_menu_text_filter", None)

    def _g_replace(s):
        if _g_old_replace:
            s = _g_old_replace(s)
        return _g_lookup(s)

    def _g_filter(s):
        if _g_old_filter:
            s = _g_old_filter(s)
        return _g_lookup(s)

    config.replace_text = _g_replace
    config.say_menu_text_filter = _g_filter
'''


class RenpyHookError(Exception):
    pass


def _game_dir(info: GameInfo) -> Path:
    if not info.game_data or not Path(info.game_data).is_dir():
        raise RenpyHookError("Ren'Py oyununun game klasörü bulunamadı.")
    return Path(info.game_data)


def script_text(cfg: dict) -> str:
    return SCRIPT.replace("__PORT__", str(int(cfg["sunucu"]["port"]))).replace("__CACHE__", CACHE_NAME)


def is_installed(info: GameInfo) -> bool:
    return bool(info.game_data) and (Path(info.game_data) / SCRIPT_NAME).exists()


def install(info: GameInfo, cfg: dict, log=print) -> bool:
    """Betiği yazar. İçerik değiştiyse True döner (oyun açıksa bir kez yeniden başlatılmalı)."""
    gd = _game_dir(info)
    f = gd / SCRIPT_NAME
    new = script_text(cfg)
    changed = not f.exists() or f.read_text(encoding="utf-8", errors="replace") != new
    if changed:
        f.write_text(new, encoding="utf-8")
        (gd / MANIFEST).write_text(json.dumps({"dosyalar": [SCRIPT_NAME, SCRIPT_NAME + "c"]}), encoding="utf-8")
        log("Ren'Py çeviri betiği oyuna eklendi: game/" + SCRIPT_NAME)
    return changed


def uninstall(info: GameInfo, log=print) -> bool:
    gd = _game_dir(info)
    removed = 0
    for name in (SCRIPT_NAME, SCRIPT_NAME + "c", MANIFEST):
        p = gd / name
        if p.exists():
            p.unlink()
            removed += 1
    log("Ren'Py çeviri betiği kaldırıldı." if removed else "Bu oyunda Glossa betiği yoktu.")
    log(f"Yapılmış çeviriler {CACHE_NAME} dosyasında duruyor; istersen silebilirsin.")
    return bool(removed)
