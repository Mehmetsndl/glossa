"""Mod 2 - Dosya yaması (klasik "Türkçe yama").

Akış:
  1. cikar   : oyunun İngilizce dil dosyalarını bulur, tüm satırları
               profiller/<oyun>/ceviri_tablosu.csv dosyasına yazar.
  2. cevir   : tablodaki boş satırları yapay zekayla doldurur (kaldığı yerden devam eder).
               İstersen tabloyu Excel'de açıp elle düzeltebilirsin.
  3. uygula  : çevirileri oyuna yazar.
               - Unreal: orijinal pak'lara dokunmaz, Content/Paks/~mods/ içine ek bir
                 zzz_OyunCeviri_TR_P.pak koyar (sil = eski hal).
               - Açık dosyalar: orijinali profil klasörüne yedekler, sonra üzerine yazar.
  4. geri_al : her şeyi orijinal haline döndürür.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import time
from pathlib import Path

from ..detect import GameInfo
from ..translate import Translator
from .formats import format_for
from .repak import Repak, RepakError, find_repak

TABLE_NAME = "ceviri_tablosu.csv"
STATE_NAME = "yama_durum.json"
MOD_PAK_PREFIX = "zzz_OyunCeviri_TR"
COLUMNS = ["dosya", "anahtar", "orijinal", "ceviri"]


class PatchError(Exception):
    pass


# ------------------------------------------------------------------ tablo

def read_table(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        delim = ";" if sample.split("\n", 1)[0].count(";") > sample.split("\n", 1)[0].count(",") else ","
        return [dict(r) for r in csv.DictReader(f, delimiter=delim)]


def write_table(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def _state(profile: Path) -> dict:
    p = profile / STATE_NAME
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def _save_state(profile: Path, state: dict) -> None:
    (profile / STATE_NAME).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


# ------------------------------------------------------------------ 1. çıkar

def _pak_sort_key(p: Path):
    n = p.stem.lower()
    patch = n.endswith("_p")
    nums = [int(x) for x in re.findall(r"\d+", n)]
    return (patch, nums, n)


def _unreal_sources(info: GameInfo, cfg: dict, work: Path, log) -> list[dict]:
    src_lang = cfg["ceviri"].get("kaynak_dil", "en")
    dst_lang = cfg["ceviri"].get("hedef_dil", "tr")
    rx = re.compile(rf"(?i)(^|/)Localization/[^/]+/{re.escape(src_lang)}(-[a-z]+)?/[^/]+\.locres$")
    rx_dst = re.compile(rf"(?i)(^|/)Localization/[^/]+/{re.escape(dst_lang)}(-[a-z]+)?/[^/]+\.locres$")
    rp = Repak(find_repak(log), cfg["yama"].get("aes_anahtari", ""))
    found: dict[str, dict] = {}
    has_target_lang = False
    paks = [p for p in info.unreal_paks if "~mods" not in p.parts and not p.name.startswith(MOD_PAK_PREFIX)]
    for pak in sorted(paks, key=_pak_sort_key):
        try:
            pinfo = rp.info(pak)
            prefix = Repak.strip_prefix_for(pinfo.get("mount point", "../../../"))
            files = rp.list(pak, prefix)
        except RepakError as e:
            log(f"  ! {pak.name}: {e}")
            continue
        for f in files:
            if rx_dst.search(f):
                has_target_lang = True
            if rx.search(f):
                found[f] = {"pak": str(pak), "yol": f, "onek": prefix, "surum": pinfo["version_name"]}
    if has_target_lang:
        log("  Not: Oyunun içinde zaten Türkçe dil dosyası var! Oyun ayarlarından dili Türkçe yapmayı dene.")
    sources = []
    for path, meta in found.items():
        data = rp.get(Path(meta["pak"]), path, meta["onek"])
        local = work / "orijinal" / "pak" / path
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        sources.append({"sanal": "pak/" + path, "tur": "pak", **meta})
        log(f"  {Path(meta['pak']).name} -> {path}")
    return sources


def _loose_sources(info: GameInfo, profile: Path, work: Path, log) -> list[dict]:
    sources = []
    backup_root = profile / "yedek"
    for f in info.text_files:
        rel = f.relative_to(info.root).as_posix()
        # Daha önce yama uygulandıysa orijinali yedekten oku
        b = backup_root / rel
        data = b.read_bytes() if b.exists() else f.read_bytes()
        fmt = format_for(f)
        if fmt is None:
            continue
        try:
            entries = fmt.extract(data)
        except Exception as e:  # noqa: BLE001
            log(f"  - {rel}: okunamadı ({type(e).__name__})")
            continue
        if not entries:
            continue
        local = work / "orijinal" / "acik" / rel
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        sources.append({"sanal": "acik/" + rel, "tur": "acik", "gercek": str(f), "goreli": rel})
        log(f"  {rel} ({len(entries)} satır)")
    return sources


def _bethesda_sources(info: GameInfo, profile: Path, work: Path, log) -> list[dict]:
    """Skyrim/Fallout 4/Starfield dize tabloları. Arşivdekiler Data\\Strings'e yeni gevşek dosya olarak yazılır."""
    from .bethesda import find_strings
    sources = []
    backup_root = profile / "yedek"
    state = _state(profile)
    ours = {info.root / rel for rel in (state.get("uygulanan") or {}).get("olusturulan", [])}
    # kendi yazdığımız Türkçe dosyalar kaynak sayılmaz; asılları arşivde
    for name, (where, obj) in sorted(find_strings(info.game_data, log, skip=ours).items()):
        target = info.game_data / "Strings" / (obj.name if where == "gevsek" else obj[1].path.rsplit("/", 1)[-1])
        rel = target.relative_to(info.root).as_posix()
        if where == "gevsek":
            b = backup_root / rel
            data = b.read_bytes() if b.exists() else obj.read_bytes()
            kind = "acik"
        else:
            arc, af = obj
            data = arc.read(af)
            kind = "yeni"
        local = work / "orijinal" / "bgs" / rel
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
        sources.append({"sanal": "bgs/" + rel, "tur": kind, "gercek": str(target), "goreli": rel})
        log(f"  {rel}" + ("" if where == "gevsek" else f"  (arşivden: {obj[0].path.name})"))
    if not sources:
        log("  Bethesda dize tablosu bulunamadı.")
    return sources


def extract(info: GameInfo, cfg: dict, profile: Path, log=print, read_only: bool = False) -> int:
    """Dil dosyalarını okuyup çeviri tablosunu hazırlar. Oyun dosyalarına yazmaz.
    read_only=True: anti-cheat olsa da çalışır (sadece okur; ekran çevirisi bu tabloyu kullanır)."""
    work = profile / "yama"
    if (work / "orijinal").exists():
        shutil.rmtree(work / "orijinal")
    work.mkdir(parents=True, exist_ok=True)
    log("Dil dosyaları aranıyor...")
    sources: list[dict] = []
    if info.unreal_paks:
        try:
            sources += _unreal_sources(info, cfg, work, log)
        except RepakError as e:
            log(f"  ! Unreal pak okunamadı: {e}")
    sources += _loose_sources(info, profile, work, log)
    if info.engine == "bethesda" and info.game_data:
        sources += _bethesda_sources(info, profile, work, log)
    if not sources:
        raise PatchError("Çevrilebilir dil dosyası bulunamadı.")

    old = {(r["dosya"], r["anahtar"], r["orijinal"]): r.get("ceviri", "")
           for r in read_table(profile / TABLE_NAME)}
    rows = []
    for s in sources:
        data = (work / "orijinal" / s["sanal"]).read_bytes()
        fmt = format_for(s["sanal"])
        for key, text in fmt.extract(data):
            rows.append({"dosya": s["sanal"], "anahtar": key, "orijinal": text,
                         "ceviri": old.get((s["sanal"], key, text), "")})
    write_table(profile / TABLE_NAME, rows)
    state = _state(profile)
    state.update({"kaynaklar": sources, "oyun": str(info.root), "cikarma": time.strftime("%Y-%m-%d %H:%M")})
    _save_state(profile, state)
    done = sum(1 for r in rows if r["ceviri"])
    log(f"{len(rows)} satır bulundu ({done} tanesi zaten çevrili). Tablo: {profile / TABLE_NAME}")
    return len(rows)


# ------------------------------------------------------------------ 2. çevir

def translate_table(translator: Translator, profile: Path, log=print, workers: int = 4,
                    chunk: int = 0, progress=None, cancel=None) -> tuple[int, int]:
    """progress(yapılan, toplam) ilerleme bildirir; cancel() True dönerse güvenle durur."""
    path = profile / TABLE_NAME
    rows = read_table(path)
    if not rows:
        raise PatchError("Önce dil dosyalarını çıkar (tablo boş).")
    todo_idx = [i for i, r in enumerate(rows) if not r.get("ceviri")]
    total = len(todo_idx)
    if not total:
        log("Tüm satırlar zaten çevrili.")
        return 0, 0
    if not chunk:   # her kayıt adımında tüm işçilere birkaç paket düşsün
        chunk = max(200, translator.bulk_batch_size * workers)
    log(f"{total} satır çevrilecek ({workers} istek aynı anda, paket başına {translator.bulk_batch_size} satır)...")
    start = time.time()
    failed = 0
    for c in range(0, total, chunk):
        idx = todo_idx[c:c + chunk]
        texts = [rows[i]["orijinal"] for i in idx]
        out = translator.translate_many(texts, workers=workers, keep_failed=False, bulk=True)
        for i, t in zip(idx, out):
            if t is None:
                failed += 1
            else:
                rows[i]["ceviri"] = t
        write_table(path, rows)   # her parçadan sonra kaydet: kapanırsa kaldığı yerden devam
        done = min(c + chunk, total)
        if progress:
            progress(done, total)
        el = time.time() - start
        eta = el / done * (total - done) if done else 0
        log(f"  {done}/{total}  (%{done * 100 // total})  kalan ~{int(eta // 60)} dk {int(eta % 60)} sn")
        if translator.stats["hata"] and translator.last_error and failed == done:
            raise PatchError(f"Çeviri motoru çalışmıyor: {translator.last_error}")
        if cancel and cancel():
            log("Çeviri durduruldu; bir dahaki sefere kaldığı yerden devam eder.")
            break
    if failed:
        log(f"  {failed} satır çevrilemedi (tablo yeniden çalıştırılınca tekrar denenir).")
    return total - failed, failed


# ------------------------------------------------------------------ 3. uygula

def apply(info: GameInfo, cfg: dict, profile: Path, log=print) -> None:
    from ..procs import running_in
    busy = running_in(info.root)
    if busy:
        raise PatchError(f"Oyun açık ({', '.join(busy)}). Oyunu tamamen kapatıp tekrar dene; "
                         "yama oyun kapalıyken uygulanır.")
    state = _state(profile)
    sources = state.get("kaynaklar") or []
    if not sources:
        raise PatchError("Önce dil dosyalarını çıkar.")
    work = profile / "yama"
    rows = read_table(profile / TABLE_NAME)
    by_file: dict[str, dict[str, str]] = {}
    for r in rows:
        if r.get("ceviri"):
            by_file.setdefault(r["dosya"], {})[r["anahtar"]] = r["ceviri"]

    applied = state.get("uygulanan", {"paklar": [], "dosyalar": []})
    applied.setdefault("olusturulan", [])
    pak_groups: dict[tuple[str, str], list[dict]] = {}
    for s in sources:
        if s["tur"] == "pak":
            pak_groups.setdefault((s["onek"], s["surum"]), []).append(s)

    # --- açık dosyalar
    backup_root = profile / "yedek"
    for s in sources:
        if s["tur"] == "yeni":           # arşivden okunan: yeni gevşek dosya olarak yaz
            tr = by_file.get(s["sanal"], {})
            if not tr:
                continue
            orig = (work / "orijinal" / s["sanal"]).read_bytes()
            real = Path(s["gercek"])
            real.parent.mkdir(parents=True, exist_ok=True)
            real.write_bytes(format_for(s["sanal"]).apply(orig, tr))
            if s["goreli"] not in applied["olusturulan"]:
                applied["olusturulan"].append(s["goreli"])
            log(f"  yazıldı: {s['goreli']} ({len(tr)} satır)")
            continue
        if s["tur"] != "acik":
            continue
        tr = by_file.get(s["sanal"], {})
        if not tr:
            continue
        orig = (work / "orijinal" / s["sanal"]).read_bytes()
        new = format_for(s["sanal"]).apply(orig, tr)
        real = Path(s["gercek"])
        b = backup_root / s["goreli"]
        if not b.exists():
            b.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(real, b)
        real.write_bytes(new)
        if s["goreli"] not in applied["dosyalar"]:
            applied["dosyalar"].append(s["goreli"])
        log(f"  yazıldı: {s['goreli']} ({len(tr)} satır)")

    # --- Unreal mod pak'ları
    if pak_groups:
        rp = Repak(find_repak(log), cfg["yama"].get("aes_anahtari", ""))
        paks_dir = _paks_dir(info)
        for n, ((prefix, version), group) in enumerate(sorted(pak_groups.items())):
            stage = work / f"pak_icerik_{n}"
            if stage.exists():
                shutil.rmtree(stage)
            count = 0
            for s in group:
                tr = by_file.get(s["sanal"], {})
                orig = (work / "orijinal" / s["sanal"]).read_bytes()
                new = format_for(s["sanal"]).apply(orig, tr) if tr else orig
                out = stage / s["yol"]
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(new)
                count += len(tr)
            suffix = "" if len(pak_groups) == 1 else f"_{n}"
            out_pak = paks_dir / "~mods" / f"{MOD_PAK_PREFIX}{suffix}_P.pak"
            made = [out_pak]
            ue = _iostore_version(info, cfg, log) if info.unreal_iostore else ""
            if ue:
                # UE5: oyun yanında .utoc/.ucas olmayan mod pak'ını yüklemez; retoc ile üçlü üret
                legacy = work / f"legacy_{n}_P.pak"
                rp.pack(stage, legacy, version, prefix)
                try:
                    from .retoc import find_retoc, to_zen
                    made = to_zen(find_retoc(log), legacy, out_pak.with_suffix(".utoc"), ue,
                                  cfg["yama"].get("aes_anahtari", ""), log)
                    log(f"  IoStore mod paketi üretildi ({ue}): .pak + .utoc + .ucas")
                except Exception as e:  # noqa: BLE001 - retoc yoksa düz pak yine de denenir
                    log(f"  ! IoStore paketi üretilemedi ({e}); düz .pak kullanılıyor.")
                    out_pak.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(legacy, out_pak)
                    made = [out_pak]
            else:
                rp.pack(stage, out_pak, version, prefix)
            if info.pak_signed and not info.anticheat:
                made += _copy_signatures(info, made, log)
            for m in made:
                rel = str(m.relative_to(info.root))
                if rel not in applied["paklar"]:
                    applied["paklar"].append(rel)
            log(f"  mod pak oluşturuldu: {out_pak.relative_to(info.root)} ({count} satır, {version})")
    state["uygulanan"] = applied
    state["uygulama"] = time.strftime("%Y-%m-%d %H:%M")
    _save_state(profile, state)
    log("Yama uygulandı. Oyunu açıp dili İngilizce bırak; metinler Türkçe gelecek.")
    if pak_groups:
        log("Türkçe harfler (ğ, ş, ı, İ) kutucuk görünürse ayarlar.toml'da [yama] turkce_harf_yoksa = \"donustur\"\n"
            "yapıp çeviri tablosunu tekrar uygula.")


def _copy_signatures(info: GameInfo, made: list[Path], log) -> list[Path]:
    """İmzalı (anti-cheat'siz) oyunlarda mod paketinin yanına oyunun kendi .sig dosyasını kopyalar;
    birçok oyun bu durumda paketi yükler. Yüklemezse oyun -fileopenlog ile başlatılır (arayüzdeki düğme)."""
    sigs = sorted(p for p in _paks_dir(info).glob("*.sig") if not p.name.startswith(MOD_PAK_PREFIX))
    if not sigs:
        return []
    out = []
    for m in made:
        if m.suffix.lower() in (".pak", ".utoc"):
            target = m.with_suffix(".sig")
            if target not in out:
                shutil.copy2(sigs[0], target)
                out.append(target)
    if out:
        log("  imza dosyası kopyalandı (imzalı oyun). Türkçe gelmezse Glossa'daki “Oyunu başlat” düğmesini kullan.")
    return out


def needs_launch_flag(info: GameInfo, profile: Path) -> bool:
    """Yama uygulanmış, imzalı ve anti-cheat'siz bir Unreal oyunu: -fileopenlog ile başlatmak gerekebilir."""
    return info.engine == "unreal" and info.pak_signed and not info.anticheat and is_applied(profile)


def _iostore_version(info: GameInfo, cfg: dict, log) -> str:
    """UE5 IoStore oyununun motor sürümü ("UE5_4"). Ayarda elle verilebilir: [yama] ue_surum = "UE5_3"."""
    forced = str(cfg.get("yama", {}).get("ue_surum", "")).strip()
    if forced:
        return forced
    from .retoc import engine_version
    exes = [info.exe] if info.exe else []
    exes += [p for p in info.root.rglob("*-Shipping.exe")][:3]
    for exe in exes:
        v = engine_version(exe)
        if v:
            log(f"  motor sürümü: {v.replace('_', '.').replace('UE', 'Unreal ')}")
            return v if v.startswith("UE5") else ""
    log("  ! Motor sürümü bulunamadı; düz .pak denenecek (ayarlar.toml: [yama] ue_surum = \"UE5_3\" gibi elle verilebilir).")
    return ""


def _paks_dir(info: GameInfo) -> Path:
    paks = [p for p in info.unreal_paks if "~mods" not in p.parts]
    if not paks:
        raise PatchError("Paks klasörü bulunamadı.")
    # en çok pak içeren Paks klasörü
    dirs: dict[Path, int] = {}
    for p in paks:
        dirs[p.parent] = dirs.get(p.parent, 0) + 1
    return max(dirs, key=dirs.get)


# ------------------------------------------------------------------ 4. geri al

def is_applied(profile: Path) -> bool:
    applied = _state(profile).get("uygulanan") or {}
    return bool(applied.get("paklar") or applied.get("dosyalar") or applied.get("olusturulan"))


def restore(info: GameInfo, profile: Path, log=print) -> None:
    from ..procs import running_in
    busy = running_in(info.root)
    if busy:
        raise PatchError(f"Oyun açık ({', '.join(busy)}). Oyunu kapatıp tekrar dene.")
    state = _state(profile)
    applied = state.get("uygulanan") or {}
    n = 0
    for rel in applied.get("paklar", []):
        p = info.root / rel
        if p.exists():
            p.unlink()
            n += 1
            log(f"  silindi: {rel}")
        try:
            p.parent.rmdir()   # boşsa ~mods klasörünü de kaldır
        except OSError:
            pass
    backup_root = profile / "yedek"
    for rel in applied.get("dosyalar", []):
        b = backup_root / rel
        if b.exists():
            shutil.copy2(b, info.root / rel)
            n += 1
            log(f"  geri yüklendi: {rel}")
    for rel in applied.get("olusturulan", []):
        p = info.root / rel
        if p.exists():
            p.unlink()
            n += 1
            log(f"  silindi: {rel}")
    state["uygulanan"] = {"paklar": [], "dosyalar": []}
    _save_state(profile, state)
    log(f"Yama kaldırıldı ({n} dosya)." if n else "Kaldırılacak yama bulunamadı.")

