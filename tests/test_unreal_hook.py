import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from oyunceviri.detect import detect
from oyunceviri.modes import live, unreal_hook


def _game(tmp_path, with_ue4ss=True):
    root = tmp_path / "Iron Front"
    (root / "IronFront" / "Content" / "Paks").mkdir(parents=True)
    (root / "IronFront" / "Content" / "Paks" / "IronFront-Windows.pak").write_bytes(b"x")
    b = root / "IronFront" / "Binaries" / "Win64"
    b.mkdir(parents=True)
    (b / "IronFront-Win64-Shipping.exe").write_bytes(b"MZ")
    if with_ue4ss:
        (b / "ue4ss" / "Mods").mkdir(parents=True)
        (b / "ue4ss" / "Mods" / "mods.txt").write_text("CheatManagerEnablerMod : 1\nKeybinds : 1\n", encoding="utf-8")
    return root, b


def test_install_and_uninstall_mod_keeps_existing_ue4ss(tmp_path):
    root, b = _game(tmp_path)
    info = detect(root)
    assert info.engine == "unreal" and info.live_supported
    cfg = {"sunucu": {"port": 5005}}
    assert live.install(info, cfg) is True
    assert live.install(info, cfg) is False                     # değişiklik yok: yeniden başlatma gerekmez
    mods = (b / "ue4ss" / "Mods" / "mods.txt").read_text(encoding="utf-8").splitlines()
    assert mods.index("GlossaTR : 1") < mods.index("Keybinds : 1")
    assert (b / "ue4ss" / "Mods" / "GlossaTR" / "Scripts" / "main.lua").exists()
    assert live.watch_dir(info) == b / "ue4ss" / "Mods" / "GlossaTR"
    assert live.is_installed(info)
    live.uninstall(info)
    assert not (b / "ue4ss" / "Mods" / "GlossaTR").exists()
    assert "GlossaTR" not in (b / "ue4ss" / "Mods" / "mods.txt").read_text(encoding="utf-8")
    assert (b / "ue4ss" / "Mods").is_dir()                      # kullanıcının UE4SS'i yerinde kalır


def test_escape_roundtrip():
    for s in ["a\tb", "line1\nline2", "back\\slash \\n literal", "Türkçe ✓"]:
        assert unreal_hook.unesc(unreal_hook.esc(s)) == s and "\n" not in unreal_hook.esc(s)


def test_watch_translates_requests(tmp_path):
    mod = tmp_path / "GlossaTR"
    mod.mkdir()

    class T:
        def translate_many(self, texts, keep_failed=True, live=False):
            return ["TR " + t for t in texts]

    stop, state, logs = threading.Event(), {}, []
    th = threading.Thread(target=unreal_hook.watch, args=(mod, T(), logs.append, stop, state, 0.05), daemon=True)
    th.start()
    (mod / "istek.txt").write_text("Play\nOptions\\nMenu\n", encoding="utf-8")
    time.sleep(0.4)
    with open(mod / "istek.txt", "a", encoding="utf-8") as f:
        f.write("Play\nQuit\n")
    time.sleep(0.4)
    stop.set()
    lines = (mod / "ceviri.txt").read_text(encoding="utf-8").splitlines()
    assert lines == ["Play\tTR Play", "Options\\nMenu\tTR Options\\nMenu", "Quit\tTR Quit"]
    assert state["metin"] == 3


LUA_HARNESS = r'''
local widgets = {}
local function W(t) local w = {t = t}
  function w:IsValid() return true end
  function w:GetText() local s = self.t return { ToString = function() return s end } end
  function w:SetText(ft) self.t = ft.s end
  widgets[#widgets + 1] = w return w end
function FText(s) return { s = s } end
function FindAllOf(cls) if cls == "TextBlock" then return widgets end return nil end
function ExecuteInGameThread(fn) fn() end
local loop
function LoopAsync(ms, fn) loop = fn end
local a, b = W("Play"), W("Options\nMenu")
W("x")
dofile(arg[1])
loop()
local req = io.open(arg[2] .. "/istek.txt", "rb"):read("*a")
io.write("REQ:", req:gsub("\n", "|"), "\n")
local f = io.open(arg[2] .. "/ceviri.txt", "wb")
f:write("Play\tOyna\nOptions\\nMenu\tSeçenekler\\nMenü\n") f:close()
loop()
io.write("A:", a.t, " B:", (b.t:gsub("\n", "/")), "\n")
loop()
io.write("REQ2:", io.open(arg[2] .. "/istek.txt", "rb"):read("*a"):gsub("\n", "|"), "\n")
'''


@pytest.mark.skipif(shutil.which("lua5.4") is None and shutil.which("lua") is None, reason="lua yok")
def test_lua_mod_logic(tmp_path):
    mod = tmp_path / "GlossaTR"
    (mod / "Scripts").mkdir(parents=True)
    script = mod / "Scripts" / "main.lua"
    script.write_text(unreal_hook.LUA.replace("__INTERVAL__", "500"), encoding="utf-8")
    h = tmp_path / "h.lua"
    h.write_text(LUA_HARNESS, encoding="utf-8")
    lua = shutil.which("lua5.4") or shutil.which("lua")
    out = subprocess.run([lua, str(h), str(script), str(mod)], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    assert "REQ:Play|Options\\nMenu|" in out.stdout                  # bilinmeyenler istendi, "x" istenmedi
    assert "A:Oyna B:Seçenekler/Menü" in out.stdout                   # çeviri ekrana yazıldı
    assert "REQ2:Play|Options\\nMenu|\n" in out.stdout or out.stdout.rstrip().endswith("REQ2:Play|Options\\nMenu|")


def test_renpy_detect_install_uninstall(tmp_path):
    root = tmp_path / "Night Tale"
    (root / "renpy").mkdir(parents=True)
    (root / "game").mkdir()
    (root / "NightTale.exe").write_bytes(b"MZ")
    info = detect(root)
    assert info.engine == "renpy" and info.recommended_mode() == "hook"
    cfg = {"sunucu": {"port": 5123}}
    assert live.install(info, cfg) is True and live.install(info, cfg) is False
    text = (root / "game" / "zz_glossa.rpy").read_text(encoding="utf-8")
    assert "127.0.0.1:5123/toplu" in text and "config.replace_text" in text
    live.uninstall(info)
    assert not (root / "game" / "zz_glossa.rpy").exists()
