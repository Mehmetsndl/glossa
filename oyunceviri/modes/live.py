"""Oyun içi (canlı) çeviri: motora göre doğru yöntemi seçer.

    Unity   -> BepInEx + XUnity.AutoTranslator + Glossa toplu çeviri eklentisi
    Unreal  -> UE4SS + GlossaTR Lua modu (deneysel)
    Ren'Py  -> game/zz_glossa.rpy betiği

Hepsi Glossa'nın yerel sunucusundan (POST /toplu) ya da izlenen dosyalardan çeviri alır.
"""

from __future__ import annotations

from pathlib import Path

from ..detect import GameInfo


class LiveError(Exception):
    pass


def is_installed(info: GameInfo) -> bool:
    if info.engine == "unity":
        from . import unity_hook
        return unity_hook.is_installed(info.game_dir)
    if info.engine == "renpy":
        from . import renpy_hook
        return renpy_hook.is_installed(info)
    if info.engine == "unreal":
        from . import unreal_hook
        return unreal_hook.is_installed(info)
    return False


def install(info: GameInfo, cfg: dict, log=print) -> bool:
    """Kurar ya da ayarları günceller. Oyun açıksa yeniden başlatılması gerekiyorsa True."""
    try:
        if info.engine == "unity":
            from . import unity_hook
            unity_hook.install(info, cfg, log)
            return bool(unity_hook.RESTART_NEEDED.get(str(info.game_dir)))
        if info.engine == "renpy":
            from . import renpy_hook
            return renpy_hook.install(info, cfg, log)
        if info.engine == "unreal":
            from . import unreal_hook
            return unreal_hook.install(info, cfg, log)
    except Exception as e:  # noqa: BLE001 - her motorun kendi hata türü var
        raise LiveError(str(e)) from e
    raise LiveError("Oyun içi çeviri bu oyun motorunda yok. Dosya yamasını ya da ekran çevirisini kullan.")


def uninstall(info: GameInfo, log=print) -> bool:
    if info.engine == "unity":
        from . import unity_hook
        return unity_hook.uninstall(info.game_dir, log)
    if info.engine == "renpy":
        from . import renpy_hook
        return renpy_hook.uninstall(info, log)
    if info.engine == "unreal":
        from . import unreal_hook
        return unreal_hook.uninstall(info, log)
    return False


def watch_dir(info: GameInfo) -> Path | None:
    """Dosya üzerinden haberleşen yöntemler için izlenecek klasör (Unreal)."""
    if info.engine == "unreal":
        from . import unreal_hook
        return unreal_hook.mod_dir(info)
    return None


def describe(info: GameInfo) -> str:
    return {
        "unity": "Yazılar ekrana gelmeden önce Türkçeleşir: menüler dahil her şey.",
        "renpy": "Diyaloglar, seçenekler ve menüler oyunun içinde Türkçeleşir.",
        "unreal": "Arayüz yazıları oyunun içinde Türkçeleşir (deneysel). Dosya yamasının kaçırdığı menüleri tamamlar.",
    }.get(info.engine, "Unity, Unreal ve Ren'Py oyunlarında çalışır.")
