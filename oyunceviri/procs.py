"""Açık olan oyun pencerelerini bulur (Windows). Oyun klasörünü exe yolundan çıkarır."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

NOT_GAMES = {
    "explorer", "chrome", "msedge", "firefox", "opera", "brave", "vivaldi", "discord", "steam", "steamwebhelper",
    "epicgameslauncher", "eadesktop", "ubisoftconnect", "upc", "battle.net", "galaxyclient", "code", "python",
    "pythonw", "obs64", "obs32", "spotify", "whatsapp", "telegram", "teams", "ms-teams", "claude", "slack",
    "systemsettings", "applicationframehost", "textinputhost", "searchhost", "shellexperiencehost",
    "startmenuexperiencehost", "nvidia app", "nvidia overlay", "nvcontainer", "radeonsoftware", "taskmgr",
    "notepad", "notepad++", "cmd", "powershell", "windowsterminal", "wt", "conhost", "lockapp", "msedgewebview2",
    "winword", "excel", "powerpnt", "outlook", "vlc", "mpc-hc64", "photos", "calculatorapp", "rider64",
    "devenv", "idea64", "pycharm64", "unity", "unityhub", "blender", "photoshop", "qbittorrent", "anydesk",
}


@dataclass
class GameWindow:
    title: str
    exe: Path
    pid: int
    folder: Path
    likely: bool          # Steam/Epic/GOG klasöründe ya da tam ekran


def game_folder(exe: Path) -> Path:
    parts = [p.lower() for p in exe.parts]
    for marker in ("common",):                      # ...\steamapps\common\<Oyun>
        if marker in parts:
            i = parts.index(marker)
            if i > 0 and parts[i - 1] == "steamapps" and i + 1 < len(exe.parts) - 1:
                return type(exe)(*exe.parts[: i + 2])
    for marker in ("epic games", "gog games", "gog galaxy\\games", "xboxgames", "ea games", "ubisoft game launcher"):
        if marker in parts:
            i = parts.index(marker)
            if i + 1 < len(exe.parts) - 1:
                return type(exe)(*exe.parts[: i + 2])
    folder = exe.parent
    # Unreal: <Oyun>\<Proje>\Binaries\Win64\x.exe -> <Oyun>
    if folder.name.lower() in ("win64", "win32", "wingdk") and folder.parent.name.lower() == "binaries":
        return folder.parent.parent.parent
    return folder


def list_game_windows() -> list[GameWindow]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    found: dict[int, GameWindow] = {}
    own_pid = kernel32.GetCurrentProcessId()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):   # GW_OWNER: sahipli pencereleri atla
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid or pid.value in found:
            return True
        h = kernel32.OpenProcess(0x1000, False, pid.value)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return True
        try:
            size = wintypes.DWORD(1024)
            path = ctypes.create_unicode_buffer(1024)
            if not kernel32.QueryFullProcessImageNameW(h, 0, path, ctypes.byref(size)):
                return True
        finally:
            kernel32.CloseHandle(h)
        exe = Path(path.value)
        low = str(exe).lower()
        if exe.stem.lower() in NOT_GAMES or "\\windows\\" in low or "windowsapps" in low:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h2 = rect.right - rect.left, rect.bottom - rect.top
        if w < 320 or h2 < 240:
            return True
        fullscreen = w >= sw * 0.9 and h2 >= sh * 0.9
        likely = fullscreen or any(m in low for m in ("steamapps", "epic games", "gog", "xboxgames", "games"))
        found[pid.value] = GameWindow(buf.value, exe, pid.value, game_folder(exe), likely)
        return True

    user32.EnumWindows(cb, 0)
    return sorted(found.values(), key=lambda g: (not g.likely, g.title.lower()))


def running_in(folder: Path) -> list[str]:
    """Klasörün içinden çalışan programların adları (oyun açık mı?). Windows dışında []."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes
    folder = Path(folder).resolve()
    psapi, kernel32 = ctypes.windll.psapi, ctypes.windll.kernel32
    arr = (wintypes.DWORD * 4096)()
    needed = wintypes.DWORD()
    if not psapi.EnumProcesses(ctypes.byref(arr), ctypes.sizeof(arr), ctypes.byref(needed)):
        return []
    names = []
    for pid in arr[: needed.value // ctypes.sizeof(wintypes.DWORD)]:
        h = kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            continue
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                p = Path(buf.value)
                try:
                    p.resolve().relative_to(folder)
                    names.append(p.name)
                except ValueError:
                    pass
        finally:
            kernel32.CloseHandle(h)
    return sorted(set(names))


def launch_game(info, args: list[str], log=print) -> str:
    """Oyunu verilen parametrelerle başlatır. Steam oyunlarında Steam üzerinden (oynama süresi ve
    başarımlar çalışsın diye), diğerlerinde exe'yi doğrudan açar. Kullanılan yolu döndürür."""
    import os
    import subprocess
    from .community.steam import _steam_manifest_appid
    appid = _steam_manifest_appid(info.root)
    if appid and sys.platform == "win32":
        url = f"steam://run/{appid}//{' '.join(args)}/"
        os.startfile(url)                    # Steam ilk seferde parametre için onay sorabilir
        log(f"Steam üzerinden başlatıldı: {' '.join(args)}")
        return url
    exe = info.exe
    if exe is None:
        raise RuntimeError("Oyunun exe dosyası bulunamadı.")
    subprocess.Popen([str(exe), *args], cwd=str(exe.parent))
    log(f"Başlatıldı: {exe.name} {' '.join(args)}")
    return str(exe)
