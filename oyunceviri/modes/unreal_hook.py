"""Unreal Engine oyunlarında oyun içi çeviri (UE4SS ile, deneysel).

RE-UE4SS oyunun Binaries\\Win64 klasörüne kurulur ve bir Lua modu (GlossaTR) eklenir. Mod, ekrandaki
arayüz yazılarını (UMG TextBlock / RichTextBlock) yarım saniyede bir tarar:
  - Türkçesi biliniyorsa yazıyı değiştirir,
  - bilinmiyorsa istek.txt dosyasına ekler.
Glossa istek.txt'yi izler, gelen yazıları toplu çevirir ve ceviri.txt'ye ekler; mod oradan okur.
Dosya yaması (.locres) ile birlikte kullanılabilir: yamanın kaçırdığı, kodun içine yazılmış
menü yazılarını tamamlar.

Satır biçimi (iki dosyada da): kaçışlı metin, ceviri.txt'de "kaynak<TAB>çeviri". Kaçış: \\\\ \\n \\t
"""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path

from ..detect import GameInfo
from ..download import DownloadError, github_asset, safe_extract

MOD_NAME = "GlossaTR"
MANIFEST = "glossa_ue4ss.json"
REQ = "istek.txt"
TR = "ceviri.txt"

LUA = r'''-- Glossa oyun içi çeviri (otomatik oluşturuldu)
local dir = debug.getinfo(1, "S").source:match("^@?(.*[\\/])") or ""
local base = dir:gsub("[Ss]cripts[\\/]$", "")        -- ...\\Mods\\GlossaTR\\
local REQ, TRF = base .. "istek.txt", base .. "ceviri.txt"
local tr, asked, done = {}, {}, {}
local readPos = 0

local function unesc(s) return (s:gsub("\\(.)", { n = "\n", t = "\t", ["\\"] = "\\" })) end
local function esc(s) return (s:gsub("\\", "\\\\"):gsub("\r", ""):gsub("\n", "\\n"):gsub("\t", "\\t")) end

local function load()
    local f = io.open(TRF, "rb")
    if not f then return end
    local size = f:seek("end")
    if size <= readPos then f:close() return end
    f:seek("set", readPos)
    local data = f:read("*a")
    f:close()
    local last = data:match(".*()\n")          -- yarım kalmış son satırı sonraya bırak
    if not last then return end
    readPos = readPos + last
    for line in data:sub(1, last):gmatch("([^\n]*)\n") do
        local a, b = line:match("^(.-)\t(.*)$")
        if a then
            local s, t = unesc(a), unesc(b)
            tr[s] = t
            done[t] = true
        end
    end
end

local function scan()
    load()
    local pending = {}
    for _, cls in ipairs({ "TextBlock", "RichTextBlock" }) do
        local list = FindAllOf(cls)
        if list then
            for _, w in ipairs(list) do
                if w:IsValid() then
                    local ok, txt = pcall(function() return w:GetText():ToString() end)
                    if ok and type(txt) == "string" and #txt > 1 and not done[txt] then
                        local t = tr[txt]
                        if t then
                            pcall(function() w:SetText(FText(t)) end)
                        elseif not asked[txt] then
                            asked[txt] = true
                            pending[#pending + 1] = txt
                        end
                    end
                end
            end
        end
    end
    if #pending > 0 then
        local f = io.open(REQ, "ab")
        if f then
            for _, s in ipairs(pending) do f:write(esc(s) .. "\n") end
            f:close()
        end
    end
end

LoopAsync(__INTERVAL__, function()
    ExecuteInGameThread(function() pcall(scan) end)
    return false
end)
print("[GlossaTR] Glossa oyun içi çeviri yüklendi\n")
'''


class UnrealHookError(Exception):
    pass


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace("\t", "\\t")


def unesc(s: str) -> str:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            out.append({"n": "\n", "t": "\t", "\\": "\\"}.get(s[i + 1], s[i + 1]))
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _bin_dir(info: GameInfo) -> Path:
    if info.exe and info.exe.name.lower().endswith("-shipping.exe"):
        return info.exe.parent
    for p in info.root.rglob("*-Shipping.exe"):
        if p.parent.name.lower() in ("win64", "wingdk"):
            return p.parent
    raise UnrealHookError("Oyunun ...-Shipping.exe dosyası bulunamadı; oyun içi çeviri kurulamıyor.")


def _mods_dir(bin_dir: Path) -> Path | None:
    for cand in (bin_dir / "ue4ss" / "Mods", bin_dir / "Mods"):
        if cand.is_dir():
            return cand
    return None


def mod_dir(info: GameInfo) -> Path | None:
    try:
        m = _mods_dir(_bin_dir(info))
    except UnrealHookError:
        return None
    return m / MOD_NAME if m and (m / MOD_NAME).is_dir() else None


def is_installed(info: GameInfo) -> bool:
    try:
        return (_bin_dir(info) / MANIFEST).exists()
    except UnrealHookError:
        return False


def _enable(mods: Path) -> None:
    f = mods / "mods.txt"
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.exists() else []
    if not any(l.split(":")[0].strip() == MOD_NAME for l in lines):
        # "Keybinds" satırından önce ekle (UE4SS'in kendi düzeni)
        idx = next((i for i, l in enumerate(lines) if l.strip().lower().startswith("keybinds")), len(lines))
        lines.insert(idx, f"{MOD_NAME} : 1")
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")


def install(info: GameInfo, cfg: dict, log=print) -> bool:
    """UE4SS'i ve modu kurar. Bir şey değiştiyse True (oyun açıksa yeniden başlatılmalı)."""
    if info.anticheat:
        raise UnrealHookError("Bu oyunun anti-cheat'i eklenti yüklenmesine izin vermiyor. Dosya yamasını kullan.")
    bin_dir = _bin_dir(info)
    mpath = bin_dir / MANIFEST
    manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else {"dosyalar": [], "yedekler": []}
    changed = False
    mods = _mods_dir(bin_dir)
    if mods is None:
        u = cfg.get("unreal", {})
        try:
            z = github_asset("UE4SS-RE/RE-UE4SS", r"^UE4SS_v[\d.]+\.zip$", prerelease=False,
                             override_url=u.get("ue4ss_url", ""), log=log)
        except DownloadError as e:
            raise UnrealHookError(str(e)) from e
        created, backed = safe_extract(z, bin_dir, bin_dir / "_glossa_yedek")
        manifest["dosyalar"] += created
        manifest["yedekler"] += backed
        manifest["ue4ss_bizden"] = True
        changed = True
        log(f"UE4SS kuruldu ({len(created)} dosya).")
        mods = _mods_dir(bin_dir)
        if mods is None:
            raise UnrealHookError("UE4SS kuruldu ama Mods klasörü bulunamadı.")
    md = mods / MOD_NAME
    (md / "Scripts").mkdir(parents=True, exist_ok=True)
    interval = str(int(cfg.get("unreal", {}).get("tarama_ms", 600)))
    lua = LUA.replace("__INTERVAL__", interval)
    main = md / "Scripts" / "main.lua"
    if not main.exists() or main.read_text(encoding="utf-8", errors="replace") != lua:
        main.write_text(lua, encoding="utf-8")
        (md / "enabled.txt").write_text("", encoding="utf-8")
        changed = True
    _enable(mods)
    manifest["mod"] = str(md)
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if changed:
        log("Glossa modu eklendi: " + str(md.relative_to(info.root)))
    return changed


def uninstall(info: GameInfo, log=print) -> bool:
    try:
        bin_dir = _bin_dir(info)
    except UnrealHookError as e:
        log(str(e))
        return False
    mpath = bin_dir / MANIFEST
    if not mpath.exists():
        log("Bu oyunda Glossa'nın Unreal kurulumu yok.")
        return False
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    md = Path(manifest.get("mod", ""))
    if md.is_dir():
        shutil.rmtree(md, ignore_errors=True)
    mods = _mods_dir(bin_dir)
    if mods and (mods / "mods.txt").exists():
        f = mods / "mods.txt"
        f.write_text("\n".join(l for l in f.read_text(encoding="utf-8").splitlines()
                               if l.split(":")[0].strip() != MOD_NAME) + "\n", encoding="utf-8")
    if manifest.get("ue4ss_bizden"):
        for rel in manifest.get("dosyalar", []):
            p = bin_dir / rel
            if p.is_file():
                p.unlink()
        for d in sorted({(bin_dir / rel).parent for rel in manifest.get("dosyalar", [])},
                        key=lambda p: len(p.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                pass
        backup = bin_dir / "_glossa_yedek"
        for rel in manifest.get("yedekler", []):
            b = backup / rel
            if b.exists():
                shutil.move(str(b), str(bin_dir / rel))
        shutil.rmtree(backup, ignore_errors=True)
    mpath.unlink()
    log("Unreal oyun içi çeviri kaldırıldı.")
    return True


# ---------------------------------------------------------------- Glossa tarafı: istekleri izle


def watch(mod: Path, translator, log, stop: threading.Event, state: dict, every: float = 0.3) -> None:
    """Modun istek.txt dosyasını izler, yeni yazıları çevirip ceviri.txt'ye ekler."""
    req, out = mod / REQ, mod / TR
    pos = 0
    known: set[str] = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8", errors="replace").splitlines():
            if "\t" in line:
                known.add(unesc(line.split("\t", 1)[0]))
    while not stop.is_set():
        try:
            if req.exists():
                size = req.stat().st_size
                if size < pos:            # dosya sıfırlandı
                    pos = 0
                if size > pos:
                    with open(req, "rb") as f:
                        f.seek(pos)
                        data = f.read()
                    cut = data.rfind(b"\n") + 1
                    pos += cut
                    texts = [unesc(l) for l in data[:cut].decode("utf-8", "replace").splitlines() if l]
                    texts = [t for t in dict.fromkeys(texts) if t not in known]
                    if texts:
                        t0 = time.time()
                        res = translator.translate_many(texts, keep_failed=True, live=True)
                        with open(out, "a", encoding="utf-8", newline="\n") as f:
                            f.write("".join(f"{esc(s)}\t{esc(t)}\n" for s, t in zip(texts, res) if t))
                        known.update(texts)
                        state["istek"] = state.get("istek", 0) + 1
                        state["metin"] = state.get("metin", 0) + len(texts)
                        state["son_istek"] = time.time()
                        log(f"  {len(texts)} satır {time.time() - t0:.1f} sn'de çevrildi: "
                            f"{texts[0][:40]} -> {res[0][:40]}")
        except Exception as e:  # noqa: BLE001
            log(f"  ! Unreal çeviri hatası: {e}")
            time.sleep(2)
        stop.wait(every)
