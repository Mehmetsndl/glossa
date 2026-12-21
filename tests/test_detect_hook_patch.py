"""Oyun tanıma, Unity kurulumu/kaldırma, dosya yaması ve sunucu testleri (sahte oyun klasörleriyle)."""

import json
import struct
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest

from oyunceviri import download
from oyunceviri.detect import detect, pe_arch
from oyunceviri.modes import file_patch, unity_hook
from oyunceviri.translate.translator import Translator


def fake_exe(path: Path, machine: int = 0x8664) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = bytearray(512)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x84, machine)
    path.write_bytes(bytes(data))


def make_unity(root: Path, il2cpp=False, machine=0x8664) -> Path:
    fake_exe(root / "MyGame.exe", machine)
    fake_exe(root / "UnityCrashHandler64.exe")
    (root / "UnityPlayer.dll").write_bytes(b"x")
    data = root / "MyGame_Data"
    if il2cpp:
        (root / "GameAssembly.dll").write_bytes(b"x")
        (data / "il2cpp_data").mkdir(parents=True)
    else:
        (data / "Managed").mkdir(parents=True)
        (data / "Managed" / "Assembly-CSharp.dll").write_bytes(b"x")
    return root


# ---------------------------------------------------------------- tanıma

def test_detect_unity_mono_x86(tmp_path):
    make_unity(tmp_path / "MyGame", machine=0x14C)
    info = detect(tmp_path / "MyGame")
    assert info.engine == "unity" and info.unity_backend == "mono"
    assert info.exe.name == "MyGame.exe" and info.arch == "x86"
    assert info.recommended_mode() == "hook"


def test_detect_unity_il2cpp_nested(tmp_path):
    make_unity(tmp_path / "Steam" / "MyGame", il2cpp=True)
    info = detect(tmp_path / "Steam")
    assert info.unity_backend == "il2cpp" and info.arch == "x64"
    assert info.game_dir == tmp_path / "Steam" / "MyGame"


def test_detect_anticheat_forces_ocr(tmp_path):
    root = make_unity(tmp_path / "Online")
    (root / "EasyAntiCheat").mkdir()
    (root / "EasyAntiCheat" / "Settings.json").write_text("{}")
    info = detect(root)
    assert "Easy Anti-Cheat" in info.anticheat
    modes = info.available_modes()
    assert modes["hook"] and modes["dosya"] and not modes["ocr"]
    assert info.recommended_mode() == "ocr"
    with pytest.raises(unity_hook.HookError):
        unity_hook.install(info, {}, log=lambda *_: None)


@pytest.mark.parametrize("name", ["BattlEye", "EAAntiCheat.GameServiceLauncher.exe", "randgrid.sys", "anti_cheat.dll"])
def test_detect_other_anticheats(tmp_path, name):
    root = tmp_path / "G"
    fake_exe(root / "Game.exe")
    if "." in name:
        (root / name).write_bytes(b"x")
    else:
        (root / name).mkdir()
    assert detect(root).anticheat


def test_detect_unreal_and_loose_files(tmp_path):
    root = tmp_path / "UGame"
    fake_exe(root / "UGame.exe")
    fake_exe(root / "UGame" / "Binaries" / "Win64" / "UGame-Win64-Shipping.exe")
    paks = root / "UGame" / "Content" / "Paks"
    paks.mkdir(parents=True)
    (paks / "pakchunk0-Windows.pak").write_bytes(b"x")
    (paks / "pakchunk0-Windows.utoc").write_bytes(b"x")
    info = detect(root)
    assert info.engine == "unreal" and info.unreal_iostore
    assert info.exe.name == "UGame-Win64-Shipping.exe"
    assert info.recommended_mode() == "dosya"

    other = tmp_path / "Indie"
    fake_exe(other / "Indie.exe")
    loc = other / "data" / "Localization"
    loc.mkdir(parents=True)
    (loc / "en.json").write_text('{"a": "Hello there"}')
    (loc / "fr.json").write_text('{"a": "Bonjour"}')
    info = detect(other)
    assert [p.name for p in info.text_files] == ["en.json"]
    assert info.recommended_mode() == "dosya"


def test_pe_arch(tmp_path):
    fake_exe(tmp_path / "a.exe", 0x14C)
    assert pe_arch(tmp_path / "a.exe") == "x86"
    (tmp_path / "b.exe").write_bytes(b"not an exe")
    assert pe_arch(tmp_path / "b.exe") is None


# ---------------------------------------------------------------- Unity kurulum

def _zip(path: Path, files: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)


def test_unity_install_uninstall(tmp_path, monkeypatch, cfg):
    dl = tmp_path / "dl"
    dl.mkdir()
    monkeypatch.setattr(download, "DOWNLOADS_DIR", dl)
    _zip(dl / "BepInEx_win_x64_5.4.23.6.zip", {
        "BepInEx/core/BepInEx.dll": b"core", "winhttp.dll": b"doorstop",
        "doorstop_config.ini": b"[General]", ".doorstop_version": b"4"})
    _zip(dl / "XUnity.AutoTranslator-BepInEx-5.6.3.1.zip", {
        "BepInEx/core/XUnity.Common.dll": b"c",
        "BepInEx/plugins/XUnity.AutoTranslator/XUnity.AutoTranslator.Plugin.Core.dll": b"p"})
    game = make_unity(tmp_path / "MyGame")
    (game / "winhttp.dll").write_bytes(b"ORIGINAL")    # kullanıcının eski dosyası
    before = sorted(p.relative_to(game).as_posix() for p in game.rglob("*"))

    info = detect(game)
    unity_hook.install(info, cfg, log=lambda *_: None)
    assert (game / "BepInEx/plugins/XUnity.AutoTranslator").is_dir()
    assert (game / "winhttp.dll").read_bytes() == b"doorstop"
    ini = (game / "BepInEx/config/AutoTranslatorConfig.ini").read_text()
    assert "Endpoint=CustomTranslate" in ini
    assert "Url=http://127.0.0.1:5005/translate" in ini
    assert "Language=tr" in ini and "FromLanguage=en" in ini
    assert detect(game).has_our_install

    # XUnity'nin kendi eklediği ayarlar korunmalı, bizimkiler güncellenmeli
    (game / "BepInEx/config/AutoTranslatorConfig.ini").write_text(
        ini + "\n[TextFrameworks]\nEnableIMGUI=True\n")
    cfg["sunucu"]["port"] = 6000
    unity_hook.configure(game, cfg)
    ini2 = (game / "BepInEx/config/AutoTranslatorConfig.ini").read_text()
    assert "EnableIMGUI=True" in ini2 and "Url=http://127.0.0.1:6000/translate" in ini2
    assert ini2.count("[Custom]") == 1

    unity_hook.uninstall(game, log=lambda *_: None)
    after = sorted(p.relative_to(game).as_posix() for p in game.rglob("*"))
    assert after == before
    assert (game / "winhttp.dll").read_bytes() == b"ORIGINAL"


def test_update_ini_creates_sections(tmp_path):
    p = tmp_path / "a.ini"
    p.write_text("[Service]\nEndpoint=GoogleTranslate\n\n[Other]\nX=1\n")
    unity_hook.update_ini(p, {"Service": {"Endpoint": "CustomTranslate", "FallbackEndpoint": ""},
                              "Custom": {"Url": "u"}})
    assert p.read_text() == ("[Service]\nEndpoint=CustomTranslate\nFallbackEndpoint=\n\n"
                             "[Other]\nX=1\n\n[Custom]\nUrl=u\n")


# ---------------------------------------------------------------- sunucu

def test_server_translates(tmp_path, cfg):
    from oyunceviri.modes.server import run_server
    tr = Translator(cfg, tmp_path)
    stop = threading.Event()
    port = 5871
    th = threading.Thread(target=run_server, args=(tr, port, lambda *_: None, stop), daemon=True)
    th.start()
    time.sleep(0.5)
    q = urllib.request.quote("Press {0} to jump")
    body = urllib.request.urlopen(f"http://127.0.0.1:{port}/translate?from=en&to=tr&text={q}").read()
    assert body.decode("utf-8") == "[TR] Press {0} to jump"
    st = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/durum").read())
    assert st["istek"] == 1
    stop.set()
    th.join(3)


# ---------------------------------------------------------------- dosya yaması

def test_file_patch_loose_json(tmp_path, cfg):
    game = tmp_path / "Indie"
    fake_exe(game / "Indie.exe")
    loc = game / "Data" / "Lang"
    loc.mkdir(parents=True)
    original = json.dumps({"menu": {"play": "Play", "quit": "Quit"}, "hint": "Press {0}"}, indent=2)
    (loc / "english.json").write_text(original, encoding="utf-8")
    profile = tmp_path / "profile"
    info = detect(game)
    logs = []
    n = file_patch.extract(info, cfg, profile, logs.append)
    assert n == 3
    tr = Translator(cfg, profile)
    file_patch.translate_table(tr, profile, logs.append, workers=2)
    rows = file_patch.read_table(profile / file_patch.TABLE_NAME)
    assert all(r["ceviri"].startswith("[TR] ") for r in rows)
    # kullanıcı tabloyu Excel'de düzeltmiş olsun
    for r in rows:
        if r["orijinal"] == "Play":
            r["ceviri"] = "Oyna"
    file_patch.write_table(profile / file_patch.TABLE_NAME, rows)
    file_patch.apply(info, cfg, profile, logs.append)
    patched = json.loads((loc / "english.json").read_text(encoding="utf-8"))
    assert patched["menu"]["play"] == "Oyna"
    assert patched["hint"] == "[TR] Press {0}"
    # tekrar çıkarınca orijinal metinler yedekten okunur, çeviriler korunur
    file_patch.extract(detect(game), cfg, profile, logs.append)
    rows2 = {r["orijinal"]: r["ceviri"] for r in file_patch.read_table(profile / file_patch.TABLE_NAME)}
    assert rows2["Play"] == "Oyna"
    file_patch.restore(info, profile, logs.append)
    assert (loc / "english.json").read_text(encoding="utf-8") == original


def test_file_patch_unreal_with_fake_repak(tmp_path, cfg, monkeypatch):
    from test_locres_formats import build_locres

    locres = build_locres(2, [("", [("Play", "Play"), ("Quit", "Quit")])])
    pak_path = "UGame/Content/Localization/Game/en/Game.locres"
    packed = {}

    class FakeRepak:
        def __init__(self, exe, aes=""):
            pass

        def info(self, pak):
            return {"mount point": "../../../", "version_name": "V11"}

        strip_prefix_for = staticmethod(lambda m: "../../../")

        def list(self, pak, prefix="../../../"):
            return [pak_path, "UGame/Content/Localization/Game/de/Game.locres", "UGame/Content/Maps/A.umap"]

        def get(self, pak, path, prefix="../../../"):
            assert path == pak_path
            return locres

        def pack(self, src, out, version, mount):
            packed.update({"out": out, "version": version, "mount": mount,
                           "files": {p.relative_to(src).as_posix(): p.read_bytes()
                                     for p in src.rglob("*") if p.is_file()}})
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"PAK")

    monkeypatch.setattr(file_patch, "Repak", FakeRepak)
    monkeypatch.setattr(file_patch, "find_repak", lambda log=None: Path("repak.exe"))
    game = tmp_path / "UGame"
    fake_exe(game / "UGame" / "Binaries" / "Win64" / "UGame-Win64-Shipping.exe")
    paks = game / "UGame" / "Content" / "Paks"
    paks.mkdir(parents=True)
    (paks / "pakchunk0-Windows.pak").write_bytes(b"x")
    profile = tmp_path / "p"
    info = detect(game)
    assert file_patch.extract(info, cfg, profile, lambda *_: None) == 2
    file_patch.translate_table(Translator(cfg, profile), profile, lambda *_: None)
    file_patch.apply(info, cfg, profile, lambda *_: None)
    assert packed["out"] == paks / "~mods" / "zzz_OyunCeviri_TR_P.pak"
    assert packed["version"] == "V11" and packed["mount"] == "../../../"
    from oyunceviri.modes.locres import LocresFile
    f = LocresFile.from_bytes(packed["files"][pak_path])
    assert {e.key: e.value for _, e in f.items()} == {"Play": "[TR] Play", "Quit": "[TR] Quit"}
    assert detect(game).has_our_install
    file_patch.restore(detect(game), profile, lambda *_: None)
    assert not (paks / "~mods").exists()


def test_anticheat_allows_file_patch_but_not_hook(tmp_path):
    from oyunceviri.detect import GameInfo
    info = GameInfo(root=tmp_path, name="X", engine="unreal", anticheat=["Easy Anti-Cheat"],
                    unreal_paks=[tmp_path / "a.pak"])
    m = info.available_modes()
    assert m["dosya"] == "" and m["hook"] and "ban" not in m["hook"]
    assert info.recommended_mode() == "dosya"


def test_signed_paks_switch_to_prepared_screen_translation(tmp_path):
    from oyunceviri.detect import detect
    root = tmp_path / "Shooter"
    paks = root / "Shooter" / "Content" / "Paks"
    paks.mkdir(parents=True)
    (paks / "pakchunk0-Windows.pak").write_bytes(b"x")
    (paks / "pakchunk0-Windows.sig").write_bytes(b"x")
    b = root / "Shooter" / "Binaries" / "Win64"
    b.mkdir(parents=True)
    (b / "Shooter-Win64-Shipping.exe").write_bytes(b"MZ")
    (root / "EasyAntiCheat").mkdir()
    info = detect(root)
    assert info.pak_signed and info.anticheat and info.readable
    m = info.available_modes()
    assert "imzalı" in m["dosya"] and m["hook"] and not m["ocr"]
    assert info.recommended_mode() == "ocr"


def test_signed_without_anticheat_allows_patch_and_copies_sig(tmp_path):
    from oyunceviri.detect import detect
    from oyunceviri.modes import file_patch
    root = tmp_path / "Story"
    paks = root / "Story" / "Content" / "Paks"
    paks.mkdir(parents=True)
    (paks / "pakchunk0-Windows.pak").write_bytes(b"x")
    (paks / "pakchunk0-Windows.utoc").write_bytes(b"x")
    (paks / "pakchunk0-Windows.sig").write_bytes(b"SIG")
    info = detect(root)
    assert info.pak_signed and not info.anticheat and info.unreal_iostore
    assert info.available_modes()["dosya"] == "" and info.recommended_mode() == "dosya"
    mods = paks / "~mods"
    mods.mkdir()
    made = [mods / "zzz_OyunCeviri_TR_P.pak", mods / "zzz_OyunCeviri_TR_P.utoc", mods / "zzz_OyunCeviri_TR_P.ucas"]
    for m in made:
        m.write_bytes(b"m")
    sigs = file_patch._copy_signatures(info, made, lambda *_: None)
    assert sigs == [mods / "zzz_OyunCeviri_TR_P.sig"] and sigs[0].read_bytes() == b"SIG"
