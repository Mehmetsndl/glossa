"""Glossa komut satırı ve sihirbaz.

    python -m oyunceviri                    pencereli arayüz (önerilen)
    python -m oyunceviri konsol             konsol sihirbazı
    python -m oyunceviri tani  <klasör>     oyunu incele, hangi modun çalışacağını söyle
    python -m oyunceviri hook  <klasör>     Unity oyununa oyun içi çeviri kur + sunucuyu başlat
    python -m oyunceviri hook-kaldir <klasör>
    python -m oyunceviri sunucu --oyun AD   sadece çeviri sunucusunu başlat
    python -m oyunceviri yama  <klasör>     dosya yaması: çıkar + çevir + uygula
    python -m oyunceviri yama-geri-al <klasör>
    python -m oyunceviri ocr [--oyun AD]    ekran çevirisi
    python -m oyunceviri dene "metin"       çeviri motorunu dene
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import (APP_DIR, CONFIG_PATH, RES_DIR, ConfigError, load_config, profile_dir, recent_games,
                     remember_game, set_config_value)
from .detect import GameInfo, detect

MODE_NAMES = {
    "hook": "Oyun içi çeviri (en iyisi: gecikme yok, menüler dahil)",
    "dosya": "Dosya yaması (oyunun dil dosyalarını Türkçeye çevirir)",
    "ocr": "Ekran çevirisi / OCR (her oyunda çalışır, oyuna dokunmaz)",
}


def log(msg: str = "") -> None:
    print(msg, flush=True)


def ask(prompt: str, default: str = "") -> str:
    try:
        v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        v = ""
    return v or default


def yes(prompt: str, default: bool = True) -> bool:
    d = "E/h" if default else "e/H"
    v = ask(f"{prompt} ({d})").lower()
    if not v:
        return default
    return v[0] in ("e", "y")


def ensure_config() -> None:
    if not CONFIG_PATH.exists():
        example = RES_DIR / "ayarlar.ornek.toml"
        if example.exists():
            shutil.copy(example, CONFIG_PATH)
            log(f"Ayar dosyası oluşturuldu: {CONFIG_PATH}")


def make_translator(cfg: dict, game_name: str):
    from .translate import Translator
    return Translator(cfg, profile_dir(game_name))


# ------------------------------------------------------------------ çeviri motoru kurulumu

def setup_engine(cfg: dict) -> dict:
    motor = cfg["ceviri"]["motor"]
    if motor == "test":
        log("Uyarı: çeviri motoru 'test' - gerçek çeviri yapılmaz, metnin başına [TR] eklenir.")
        return cfg
    if cfg[motor].get("api_key") or (motor == "openai" and "localhost" in cfg["openai"].get("base_url", "")):
        return cfg
    log("\nÇeviri için bir yapay zeka API anahtarı gerekiyor.")
    if motor == "openai":
        log("Varsayılan: Google Gemini (ücretsiz kullanım hakkı var).")
        log("  1. https://aistudio.google.com/apikey adresine gir, 'Create API key' de.")
        log("  2. Anahtarı kopyalayıp buraya yapıştır.")
        log("OpenAI, OpenRouter ya da bilgisayarında çalışan Ollama da kullanabilirsin (ayarlar.toml).")
    else:
        log("DeepL anahtarını https://www.deepl.com/your-account/keys adresinden alabilirsin.")
    key = ask("API anahtarı (boş bırakırsan deneme modunda çalışır)")
    if key:
        set_config_value(motor, "api_key", key)
        cfg[motor]["api_key"] = key
        log("Anahtar ayarlar.toml dosyasına kaydedildi.")
    else:
        cfg["ceviri"]["motor"] = "test"
        log("Deneme modu: gerçek çeviri yapılmayacak.")
    return cfg


def _try_engine(cfg: dict) -> list[str]:
    """İki örnek satırı çevirir. Hata olursa TranslationError fırlatır."""
    import tempfile

    from .translate import make_backend
    from .translate.translator import Translator
    # Windows açık sqlite dosyasını silmeye izin vermez: önce kapat, silinemezse önemseme
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        t = Translator(cfg, Path(td), make_backend(cfg))
        try:
            return t.translate_many(["New Game", "Press {0} to continue"], strict=True)
        finally:
            t.close()


def _choose_model(cfg: dict, err) -> str:
    """Model bulunamadığında yeni model seçtirir. Seçilen adı (ya da '') döndürür."""
    from .translate import list_models
    suggested = getattr(err, "suggested", "")
    if suggested and yes(f"Sağlayıcı bunun yerine '{suggested}' modelini öneriyor. Bu modele geçilsin mi?"):
        return suggested
    models = list_models(cfg)
    if not models:
        return ask("Kullanılacak model adını yaz (boş = vazgeç)")
    # çeviri için hızlı/ucuz modelleri öne al
    pref = [m for m in models if re.search(r"flash|mini|lite|haiku|small", m, re.I)
            and not re.search(r"image|tts|audio|embed|vision|live|native|thinking-exp", m, re.I)]
    shown = (pref or models)[:15]
    log("Bu anahtarla kullanılabilen modellerden bazıları:")
    for i, m in enumerate(shown, 1):
        log(f"  {i}. {m}")
    v = ask("Numara ya da model adı (boş = vazgeç)")
    if v.isdigit() and 1 <= int(v) <= len(shown):
        return shown[int(v) - 1]
    return v


def test_engine(cfg: dict) -> bool:
    from .translate import ModelNotFound, TranslationError
    for _ in range(3):
        try:
            out = _try_engine(cfg)
            log(f"Çeviri motoru çalışıyor:  New Game -> {out[0]}  |  Press {{0}} to continue -> {out[1]}")
            return True
        except ModelNotFound as e:
            log(f"\nModel sorunu: {e}")
            if cfg["ceviri"]["motor"] != "openai":
                return False
            new_model = _choose_model(cfg, e)
            if not new_model:
                return False
            cfg["openai"]["model"] = new_model
            set_config_value("openai", "model", new_model)
            log(f"ayarlar.toml güncellendi: model = \"{new_model}\". Tekrar deneniyor...")
        except TranslationError as e:
            log(f"\nÇeviri motoru çalışmadı: {e}")
            if "anahtar" in str(e).lower():
                log("API anahtarını ayarlar.toml içinde kontrol et ya da satırı boşaltıp programı tekrar aç.")
            return False
    return False


# ------------------------------------------------------------------ modlar

def run_hook(info: GameInfo, cfg: dict) -> bool:
    from .modes import unity_hook
    from .modes.server import run_server
    try:
        unity_hook.install(info, cfg, log)
    except unity_hook.HookError as e:
        log(f"Oyun içi çeviri kurulamadı: {e}")
        return False
    tr = make_translator(cfg, info.name)
    log("\n=== Şimdi oyunu normal şekilde başlat. Bu pencere açık kalsın. ===")
    log("Yeni metinler ilk görüldüğünde 1-2 sn içinde Türkçeleşir, sonra önbellekten anında gelir.")
    log("Oyun içinde ALT+0 ile XUnity menüsü, ALT+T ile orijinal/çeviri arasında geçiş.")
    log("Durdurmak için Ctrl+C.\n")
    run_server(tr, int(cfg["sunucu"]["port"]), log)
    return True


def run_patch(info: GameInfo, cfg: dict, auto_yes: bool = False, workers: int = 0) -> bool:
    from .modes import file_patch
    from .modes.repak import RepakError
    from .translate import TranslationError
    prof = profile_dir(info.name)
    try:
        n = file_patch.extract(info, cfg, prof, log)
        rows = file_patch.read_table(prof / file_patch.TABLE_NAME)
        todo = [r for r in rows if not r.get("ceviri")]
        chars = sum(len(r["orijinal"]) for r in todo)
        if todo:
            nice = f"{chars:,}".replace(",", ".")
            log(f"\nÇevrilecek: {len(todo)} satır, yaklaşık {nice} karakter.")
            if not auto_yes and not yes("Çeviriye başlansın mı?"):
                log(f"Tamam. Tabloyu düzenleyip sonra tekrar çalıştırabilirsin: {prof / file_patch.TABLE_NAME}")
                return True
            tr = make_translator(cfg, info.name)
            file_patch.translate_table(tr, prof, log, workers=workers or int(cfg["ceviri"].get("toplu_es_zamanli", 8)))
            tr.close()
        log(f"\nÇeviri tablosu: {prof / file_patch.TABLE_NAME}")
        log("İstersen Excel'de açıp 'ceviri' sütununu düzeltebilirsin; sonra bu komutu tekrar çalıştır.")
        if auto_yes or yes("Çeviriler oyuna uygulansın mı?"):
            file_patch.apply(info, cfg, prof, log)
        return n > 0
    except (file_patch.PatchError, RepakError, TranslationError) as e:
        log(f"Dosya yaması yapılamadı: {e}")
        return False


def run_ocr(cfg: dict, game_name: str) -> bool:
    """Ekran çevirisini penceresiz çalıştırır (komut satırından)."""
    try:
        from PySide6.QtWidgets import QApplication

        from .gui.overlay import OcrController
    except ImportError as e:
        log(f"Ekran çevirisi için gereken paketler eksik ({e}). kur.bat dosyasını tekrar çalıştır.")
        return False
    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    ctl = OcrController(cfg, lambda name: make_translator(cfg, name), game_name, profile_dir(game_name))
    ctl.log.connect(log)
    ctl.running_changed.connect(lambda on: None if on else app.quit())
    ctl.start()
    log("Ekran çevirisi açık. F8: bölge ekle, F10: ekranı çevir, F9: duraklat, Ctrl+F12: kapat.")
    app.exec()
    return True


def run_with_fallback(info: GameInfo, cfg: dict, first: str, modes: dict[str, str] | None = None) -> None:
    """Seçilen yöntemi dener; olmazsa kullanılabilir diğer yöntemlere (en son OCR) geçer."""
    modes = modes or info.available_modes()
    order = [first] + [m for m in ("hook", "dosya", "ocr") if m != first and not modes[m]]
    for i, mode in enumerate(order):
        if i > 0 and not yes(f"\n{MODE_NAMES[mode]} denensin mi?"):
            return
        log(f"\n>>> {MODE_NAMES[mode]}")
        ok = {"hook": lambda: run_hook(info, cfg),
              "dosya": lambda: run_patch(info, cfg),
              "ocr": lambda: run_ocr(cfg, info.name)}[mode]()
        if ok:
            return


# ------------------------------------------------------------------ sihirbaz

def pick_folder() -> Path | None:
    recents = recent_games()
    log("\nOyun klasörünü seç:")
    for i, p in enumerate(recents, 1):
        log(f"  {i}. {p}")
    log("  K. Klasör seçme penceresini aç")
    log("  Y. Yolu elle yaz")
    log("  O. Oyun seçmeden sadece ekran çevirisi (OCR)")
    v = ask("Seçim", "1" if recents else "K").strip().lower()
    if v.isdigit() and 1 <= int(v) <= len(recents):
        return recents[int(v) - 1]
    if v == "o":
        return None
    if v == "y":
        p = ask("Oyun klasörü").strip('"')
        return Path(p) if p else pick_folder()
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        d = filedialog.askdirectory(title="Oyunun kurulu olduğu klasörü seç")
        root.destroy()
        return Path(d) if d else pick_folder()
    except Exception:  # noqa: BLE001
        p = ask("Oyun klasörü").strip('"')
        return Path(p) if p else None


def wizard() -> None:
    log(f"Glossa {__version__} - oyunları Türkçeye çevir\n")
    ensure_config()
    cfg = setup_engine(load_config())
    if not test_engine(cfg):
        if not yes("Yine de devam edilsin mi?", False):
            return
    folder = pick_folder()
    if folder is None:
        run_ocr(cfg, "genel")
        return
    try:
        info = detect(folder)
    except FileNotFoundError as e:
        log(str(e))
        return
    remember_game(info.root)
    log("\n" + info.summary())

    online = (not info.anticheat) and yes("\nBu oyunu çevrimiçi / çok oyunculu oynuyor musun?", False)
    modes = info.available_modes()
    if online:
        modes["hook"] = modes["hook"] or "çevrimiçi oyun - güvenlik için kapalı"
        modes["dosya"] = modes["dosya"] or "çevrimiçi oyun - güvenlik için kapalı"
    rec = next((m for m in ("hook", "dosya", "ocr") if not modes[m]), "ocr")

    log("\nYöntem seç:")
    keys = {"1": "hook", "2": "dosya", "3": "ocr"}
    for k, m in keys.items():
        state = "ÖNERİLEN" if m == rec else ("kullanılamaz: " + modes[m] if modes[m] else "kullanılabilir")
        log(f"  {k}. {MODE_NAMES[m]}  [{state}]")
    from .modes.file_patch import is_applied
    installed = info.has_our_install or is_applied(profile_dir(info.name))
    if installed:
        log("  4. Daha önce yapılan kurulumu/yamayı kaldır")
    log("  0. Çıkış")
    v = ask("Seçim", {v: k for k, v in keys.items()}[rec])
    if v == "0":
        return
    if v == "4" and installed:
        uninstall_all(info)
        return
    mode = keys.get(v, rec)
    if modes[mode]:
        log(f"Bu yöntem kullanılamaz: {modes[mode]}")
        mode = rec
    run_with_fallback(info, cfg, mode, modes)


def uninstall_all(info: GameInfo) -> None:
    from .modes import file_patch, unity_hook
    unity_hook.uninstall(info.game_dir, log)
    file_patch.restore(info, profile_dir(info.name), log)


# ------------------------------------------------------------------ komut satırı

def self_check() -> int:
    """Kurulum derlemesinde gereken her modülün pakete girdiğini doğrular."""
    import importlib
    need = ["PySide6.QtWidgets", "requests", "numpy", "PIL.Image", "mss", "pynput.keyboard", "lz4.frame", "lz4.block",
            "oyunceviri.gui.app", "oyunceviri.modes.ocr.engines"]
    if sys.platform == "win32":
        need += ["winrt.windows.media.ocr", "winrt.windows.graphics.imaging", "winrt.windows.storage.streams",
                 "winrt.windows.globalization", "rapidocr_onnxruntime"]
    bad = 0
    for m in need:
        try:
            importlib.import_module(m)
            log(f"tamam  {m}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            log(f"EKSİK  {m}: {type(e).__name__}: {e}")
    log(f"Glossa {__version__}, veri klasörü: {APP_DIR}, örnek ayar: {(RES_DIR / 'ayarlar.ornek.toml').is_file()}")
    if not (RES_DIR / "ayarlar.ornek.toml").is_file():
        bad += 1
    if getattr(sys, "frozen", False):
        from .modes.unity_hook import plugin_source
        src = plugin_source()
        log(f"{'tamam ' if src else 'EKSİK '} toplu çeviri eklentisi: {src or 'yok'}")
        bad += 0 if src else 1
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    try:
        _main(argv)
    except KeyboardInterrupt:
        log("\nÇıkıldı.")
    except SystemExit:
        raise
    except ConfigError as e:
        log(f"\n[HATA] {e}")
        sys.exit(1)          # baslat.bat hata olunca pencereyi açık tutar
    except Exception as e:  # noqa: BLE001 - kullanıcıya her hatayı göster, pencere kapanmasın
        from .translate.backends import TranslationError
        if isinstance(e, TranslationError):
            log(f"\n[HATA] Çeviri motoru: {e}")
            sys.exit(1)
        import traceback
        detail = traceback.format_exc()
        try:
            (APP_DIR / "hata_kaydi.txt").write_text(detail, encoding="utf-8")
            where = f"Ayrıntılar: {APP_DIR / 'hata_kaydi.txt'}"
        except OSError:
            where = detail
        log(f"\n[HATA] Beklenmeyen bir sorun oluştu: {type(e).__name__}: {e}\n{where}")
        sys.exit(1)


def _wait(interactive: bool = True) -> None:
    if sys.platform == "win32" and interactive and sys.stdin and sys.stdin.isatty():
        ask("\nKapatmak için Enter'a bas")


def _main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="oyunceviri", description="Oyunları Türkçeye çevir")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("konsol", help="eski konsol sihirbazı")
    s = sub.add_parser("tani", help="oyunu incele")
    s.add_argument("klasor")
    s = sub.add_parser("hook", help="Unity oyununa oyun içi çeviri kur ve sunucuyu başlat")
    s.add_argument("klasor")
    s = sub.add_parser("hook-kaldir", help="oyun içi çeviriyi kaldır")
    s.add_argument("klasor")
    s = sub.add_parser("sunucu", help="sadece çeviri sunucusunu başlat")
    s.add_argument("--oyun", required=True, help="oyun/profil adı")
    s = sub.add_parser("yama", help="dosya yaması: çıkar, çevir, uygula")
    s.add_argument("klasor")
    s.add_argument("--evet", action="store_true", help="soru sormadan devam et")
    s.add_argument("--es-zamanli", type=int, default=0, help="aynı anda kaç çeviri isteği (varsayılan: ayarlar)")
    s = sub.add_parser("yama-geri-al", help="dosya yamasını kaldır")
    s.add_argument("klasor")
    s = sub.add_parser("ocr", help="ekran çevirisi")
    s.add_argument("--oyun", default="genel", help="profil adı (sözlük/önbellek için)")
    sub.add_parser("kontrol", help="paketlenmiş programın bileşenlerini denetle")
    s = sub.add_parser("dene", help="çeviri motorunu dene")
    s.add_argument("metin", nargs="+")
    a = p.parse_args(argv)

    if a.cmd is None:
        try:
            from .gui.app import run_gui
        except ImportError as e:
            log(f"Pencereli arayüz açılamadı ({e}); konsol sihirbazı kullanılıyor.\n"
                "Arayüz için kur.bat dosyasını tekrar çalıştır.")
            a.cmd = "konsol"
        else:
            run_gui()
            return
    if a.cmd == "kontrol":
        sys.exit(self_check())
    if a.cmd == "konsol":
        try:
            wizard()
        except KeyboardInterrupt:
            log("\nÇıkıldı.")
        _wait(True)
        return

    ensure_config()
    cfg = load_config()
    if a.cmd == "tani":
        info = detect(a.klasor)
        log(info.summary())
        modes = info.available_modes()
        for m, why in modes.items():
            log(f"  {m:6} : {'kullanılabilir' if not why else why}")
        log(f"Önerilen: {info.recommended_mode()}")
    elif a.cmd == "hook":
        info = detect(a.klasor)
        remember_game(info.root)
        if not run_hook(info, cfg):
            sys.exit(1)
    elif a.cmd == "hook-kaldir":
        from .modes import unity_hook
        unity_hook.uninstall(detect(a.klasor).game_dir, log)
    elif a.cmd == "sunucu":
        from .modes.server import run_server
        run_server(make_translator(cfg, a.oyun), int(cfg["sunucu"]["port"]), log)
    elif a.cmd == "yama":
        info = detect(a.klasor)
        remember_game(info.root)
        if not run_patch(info, cfg, a.evet, a.es_zamanli):
            sys.exit(1)
    elif a.cmd == "yama-geri-al":
        from .modes import file_patch
        info = detect(a.klasor)
        file_patch.restore(info, profile_dir(info.name), log)
    elif a.cmd == "ocr":
        if not run_ocr(cfg, a.oyun):
            sys.exit(1)
    elif a.cmd == "dene":
        tr = make_translator(cfg, "deneme")
        log(tr.translate(" ".join(a.metin), strict=True))


if __name__ == "__main__":
    main()
