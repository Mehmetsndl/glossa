"""Ayar dosyası (ayarlar.toml) ve oyun profilleri."""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    raise SystemExit("Glossa için Python 3.11 veya daha yenisi gerekiyor.")

# Kurulu sürüm (Glossa.exe) mü, kaynak koddan mı çalışıyoruz?
FROZEN = bool(getattr(sys, "frozen", False))
# Programla gelen, sadece okunan dosyalar (örnek ayar, kılavuz)
RES_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _data_dir() -> Path:
    if os.environ.get("OYUNCEVIRI_DIZIN"):
        return Path(os.environ["OYUNCEVIRI_DIZIN"])
    if FROZEN:   # Program Files'a yazılamaz; kullanıcı verisi %APPDATA%\Glossa'da durur
        return Path(os.environ.get("APPDATA") or Path.home()) / "Glossa"
    return RES_DIR


# Kullanıcı verisi (ayarlar.toml, profiller/, araclar/) burada durur
APP_DIR = _data_dir()
try:
    APP_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
CONFIG_PATH = APP_DIR / "ayarlar.toml"
PROFILES_DIR = APP_DIR / "profiller"
TOOLS_DIR = APP_DIR / "araclar"
DOWNLOADS_DIR = APP_DIR / "indirilenler"

DEFAULTS: dict = {
    "ceviri": {
        "motor": "openai",          # openai | deepl | test
        "kaynak_dil": "en",
        "hedef_dil": "tr",
        "hitap": "sen",             # oyuncuya hitap: sen | siz
        "paket_boyutu": 40,         # bir istekte en fazla kaç satır
        "paket_karakter": 3500,     # bir istekte en fazla kaç karakter
        "toplu_paket_boyutu": 120,  # dosya yaması / önceden çeviri: bir istekte kaç satır
        "toplu_paket_karakter": 9000,
        "toplu_es_zamanli": 8,      # dosya yaması: aynı anda kaç istek
        "toplu_dusunme": "none",    # toplu çeviride modelin düşünme adımı (none = kapalı)
    },
    "openai": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "api_key": "",
        "model": "gemini-flash-latest",
        "reasoning_effort": "low",
        "temperature": None,
        "json_modu": False,
        "zaman_asimi": 90,
    },
    "deepl": {
        "api_key": "",
        "formalite": "prefer_less",
    },
    "sunucu": {
        "port": 5005,
    },
    "unity": {
        "bepinex_url": "",
        "bepinex_il2cpp_url": "",
        "xunity_url": "",
        "xunity_il2cpp_url": "",
        "yedek_font": "",           # TextMeshPro için yedek font (ör. "arial")
        "ugui_font": "",            # UGUI için font (ör. "Arial")
    },
    "yama": {
        "aes_anahtari": "",          # şifreli Unreal pak dosyaları için
        "turkce_harf_yoksa": "koru",  # koru | donustur (ğ->g, ş->s, ı->i, İ->I)
    },
    "guncelleme": {
        "otomatik": True,           # açılışta yeni sürümü denetle
        "atla": "",                 # "Bu sürümü atla" denen sürüm
    },
    "topluluk": {
        "depo": "",                 # boş = Glossa kütüphanesi (Mehmetsndl/glossa-library)
        "dal": "main",
        "takma_ad": "",             # paylaştığın paketlerde görünen ad
        "github_anahtari": "",      # sadece yayınlamak için (indirmek için gerekmez)
    },
    "ocr": {
        "motor": "otomatik",        # otomatik | windows | rapidocr
        "monitor": 1,
        "yenileme_ms": 200,
        "konum": "ustune",          # ustune | ust | alt
        "yazi_tipi": "Segoe UI",
        "yazi_boyutu": 22,
        "menu_sure_sn": 20,
        "ekran_hafiza": True,
        "ekran_kontrol_ms": 300,
        "baglam_satir": 4,
        "kisayol_panel": "<f7>",
        "kisayol_bolge": "<f8>",
        "kisayol_altyazi": "<f9>",
        "kisayol_menu": "<f10>",
        "kisayol_cikis": "<ctrl>+<f12>",
    },
}


def _merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class ConfigError(Exception):
    pass


_BARE = re.compile(r"^(\s*[A-Za-z0-9_\-]+\s*=\s*)(.*?)\s*$")


def repair_toml(text: str) -> str | None:
    """Elle düzenlenen ayar dosyasındaki sık hataları düzeltir:
      api_key = AIzaSy...          -> api_key = "AIzaSy..."      (tırnak unutulmuş)
      model = gemini-2.5-flash     -> model = "gemini-2.5-flash"
      api_key = “AIza...”          -> api_key = "AIza..."        (Word/telefon tırnağı)
      api_key = "AIza...           -> api_key = "AIza..."        (kapanış tırnağı yok)
      yol = "C:\\Oyunlar\\X"        -> yol = 'C:\\Oyunlar\\X'      (ters bölü)
    Düzeltilecek bir şey yoksa None döner."""
    text = text.lstrip("\ufeff")
    out = []
    changed = False
    for line in text.splitlines():
        m = _BARE.match(line)
        s = line.strip()
        if not m or s.startswith(("#", "[")):
            out.append(line)
            continue
        prefix, value = m.group(1), m.group(2)
        new = value
        if not new:                                           # "api_key =" boş bırakılmış
            out.append(prefix + '""')
            changed = True
            continue
        # akıllı tırnakları düz tırnağa çevir
        new = new.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
        if new and new[0] not in "\"'[{" and not re.fullmatch(
                r"(true|false|-?\d+(\.\d+)?)(\s+#.*)?", new, re.I):
            # tırnaksız metin: satır sonu yorumunu ayır, tırnak içine al
            val, _, comment = new.partition(" #")
            val = val.strip().strip('"').strip("'")
            new = '"' + val.replace("\\", "\\\\").replace('"', '\\"') + '"' + (f"  #{comment}" if comment else "")
        elif new.startswith('"') and not new.startswith('"""'):
            body = new[1:]
            end = re.search(r'(?<!\\)"', body)
            if end is None:                                   # kapanış tırnağı yok
                body = body.split(" #")[0].rstrip()
                new = '"' + body + '"'
            else:
                inner, rest = body[:end.start()], body[end.start() + 1:]
                if re.search(r'\\(?![btnfr"\\]|u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8})', inner) and "'" not in inner:
                    new = "'" + inner + "'" + rest            # Windows yolu: düz (literal) metin
        if new != value:
            changed = True
            out.append(prefix + new)
        else:
            out.append(line)
    return "\n".join(out) + "\n" if changed else None


def load_config(path: Path | None = None, log=print) -> dict:
    path = path or CONFIG_PATH
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1254", errors="replace")   # Not Defteri ANSI kaydı
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as e:
            fixed = repair_toml(text)
            data = None
            if fixed is not None:
                try:
                    data = tomllib.loads(fixed)
                except tomllib.TOMLDecodeError:
                    data = None
            if data is None:
                raise ConfigError(
                    f"ayarlar.toml dosyasında yazım hatası var: {e}\n"
                    "  Metin değerleri tırnak içinde olmalı, örneğin:\n"
                    '    api_key = "AIzaSy...."\n'
                    '    model = "gemini-flash-latest"\n'
                    "  Düzeltemezsen ayarlar.toml dosyasını silip programı tekrar aç;\n"
                    "  örnek dosyadan yenisi oluşturulur ve anahtar tekrar sorulur."
                ) from e
            backup = path.with_name(path.name + ".bozuk")
            backup.write_bytes(raw)
            path.write_text(fixed, encoding="utf-8")
            log(f"ayarlar.toml içindeki yazım hatası otomatik düzeltildi (eski hali: {backup.name}).")
        cfg = _merge(cfg, data)
    # Ortam değişkeninden API anahtarı
    env_key = os.environ.get("OYUNCEVIRI_API_KEY")
    if env_key:
        motor = cfg["ceviri"]["motor"]
        if motor in ("openai", "deepl") and not cfg[motor].get("api_key"):
            cfg[motor]["api_key"] = env_key
    return cfg


def toml_literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def set_config_value(section: str, key: str, value, path: Path | None = None) -> None:
    """ayarlar.toml içinde tek bir değeri günceller, yorumları ve düzeni korur."""
    path = path or CONFIG_PATH
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    new_line = f"{key} = {toml_literal(value)}"
    lines = text.splitlines()
    in_section = False
    section_found = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            in_section = stripped[1:-1].strip() == section
            section_found = section_found or in_section
            continue
        m = re.match(
            rf"""^\s*{re.escape(key)}\s*=\s*("(?:[^"\\]|\\.)*"|'[^']*'|[^#\s]*)\s*(#.*)?$""", line
        ) if in_section else None
        if m:
            comment = f"   {m.group(2)}" if m.group(2) else ""   # değerden sonraki yorumu koru
            lines[i] = new_line + comment
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return
    if not section_found:
        lines += ["", f"[{section}]"]
        lines.append(new_line)
    else:
        # bölümün sonuna ekle
        idx = None
        in_section = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                if in_section:
                    idx = i
                    break
                in_section = stripped[1:-1].strip() == section
        if idx is None:
            lines.append(new_line)
        else:
            lines.insert(idx, new_line)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def slugify(name: str) -> str:
    table = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = name.translate(table)
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_")
    return s[:60] or "oyun"


def profile_dir(game_name: str) -> Path:
    d = PROFILES_DIR / slugify(game_name)
    d.mkdir(parents=True, exist_ok=True)
    return d


def remember_game(path: Path) -> None:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    f = PROFILES_DIR / "son_oyunlar.json"
    try:
        items = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    p = str(path)
    items = [p] + [x for x in items if x != p]
    f.write_text(json.dumps(items[:10], ensure_ascii=False, indent=2), encoding="utf-8")


def forget_game(path: Path) -> None:
    f = PROFILES_DIR / "son_oyunlar.json"
    try:
        items = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    f.write_text(json.dumps([x for x in items if x != str(path)], ensure_ascii=False, indent=2), encoding="utf-8")


def recent_games() -> list[Path]:
    f = PROFILES_DIR / "son_oyunlar.json"
    try:
        return [Path(x) for x in json.loads(f.read_text(encoding="utf-8")) if Path(x).exists()]
    except (OSError, ValueError):
        return []
