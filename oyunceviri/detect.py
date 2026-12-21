"""Oyun klasörünü inceler: motor (Unity/Unreal), mimari, anti-cheat, dil dosyaları.

Buna göre hangi çeviri yönteminin güvenle kullanılabileceğine karar verir:
    anti-cheat var        -> oyun içi çeviri kapalı; dosya yaması oyun kapalıyken yapılır
    Unity                 -> oyun içi çeviri (hook)
    Unreal (.pak)         -> dosya yaması (.locres)
    açık dil dosyaları    -> dosya yaması
    hiçbiri               -> OCR
"""

from __future__ import annotations

import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

# (görünen ad, dosya/klasör adı deseni)  -- küçük harfle karşılaştırılır
ANTICHEAT_SIGNATURES: list[tuple[str, str]] = [
    ("Easy Anti-Cheat", r"^easyanticheat(_eos)?$"),
    ("Easy Anti-Cheat", r"^easyanticheat.*\.(dll|exe|sys)$"),
    ("Easy Anti-Cheat", r"^start_protected_game\.exe$"),
    ("BattlEye", r"^battleye$"),
    ("BattlEye", r"^beservice.*\.exe$"),
    ("BattlEye", r"^beclient(_x64)?\.dll$"),
    ("EA Javelin Anti-Cheat", r"^eaanticheat.*$"),
    ("nProtect GameGuard", r"^gameguard$"),
    ("nProtect GameGuard", r"^(gamemon|npgg).*"),
    ("XIGNCODE3", r"^xigncode.*$"),
    ("XIGNCODE3", r"^x3\.xem$"),
    ("PunkBuster", r"^pnkbstr[ab]\.exe$"),
    ("Tencent ACE", r"^anticheatexpert$"),
    ("Tencent ACE", r"^ace-.*\.sys$"),
    ("Tencent ACE", r"^sguard(64)?\.exe$"),
    ("miHoYo mhyprot", r"^mhyprot.*\.sys$"),
    ("Denuvo Anti-Cheat", r"^denuvo-anti-cheat.*$"),
    ("EQU8", r"^equ8.*$"),
    ("Call of Duty Ricochet", r"^randgrid\.sys$"),
    ("Riot Vanguard", r"^vgk\.sys$"),
    ("HackShield", r"^ehsvc\.dll$"),
    ("Bilinmeyen anti-cheat", r".*anti[-_ ]?cheat.*"),
]
_AC_RE = [(name, re.compile(rx)) for name, rx in ANTICHEAT_SIGNATURES]

LOC_DIR_RE = re.compile(r"^(localization|localisation|loc|lang|langs|language|languages|text|texts|strings|i18n|locale|locales|translations?)$", re.I)
LOC_EXTS = {".json", ".csv", ".tsv", ".po", ".txt", ".ini"}
SKIP_EXES = re.compile(
    r"(unitycrashhandler|crashreport|crashpad|unins\d*|uninstall|vc_?redist|dxsetup|dotnet|ue4prereq|"
    r"ueprereq|easyanticheat|start_protected|battleye|beservice|launcher_?helper|setup|installer|"
    r"cefprocess|webhelper|eaanticheat|redist|oalinst|physx)", re.I)

MAX_DEPTH = 5


@dataclass
class GameInfo:
    root: Path
    name: str
    exe: Path | None = None
    engine: str = "bilinmiyor"           # unity | unreal | renpy | rpgmaker | godot | bethesda | bilinmiyor
    game_data: Path | None = None        # Ren'Py "game" klasörü / RPG Maker "data" klasörü
    unity_backend: str | None = None     # mono | il2cpp
    unity_data: Path | None = None
    arch: str | None = None              # x64 | x86
    anticheat: list[str] = field(default_factory=list)
    anticheat_files: list[Path] = field(default_factory=list)
    unreal_paks: list[Path] = field(default_factory=list)
    pak_signed: bool = False             # .sig dosyaları: oyun sadece imzalı pak'ları yükler
    unreal_iostore: bool = False
    text_files: list[Path] = field(default_factory=list)
    has_bepinex: bool = False
    bepinex_major: int | None = None
    has_melonloader: bool = False
    has_our_install: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def game_dir(self) -> Path:
        """Oyunun .exe dosyasının bulunduğu klasör (Unity modları buraya kurulur)."""
        return self.exe.parent if self.exe else self.root

    @property
    def live_supported(self) -> bool:
        """Oyun içi (canlı) çeviri bu motorda var mı?"""
        return self.engine in ("unity", "unreal", "renpy")

    def available_modes(self) -> dict[str, str]:
        """mod -> kullanılamıyorsa neden ('' = kullanılabilir)"""
        ac = ", ".join(sorted(set(self.anticheat)))
        modes = {"hook": "", "dosya": "", "ocr": ""}
        if self.anticheat:     # anti-cheat oyuna eklenti yüklenmesine izin vermez
            modes["hook"] = f"{ac} oyuna eklenti yüklenmesine izin vermiyor; dosya yamasını ya da ekran çevirisini kullan"
        elif not self.live_supported:
            modes["hook"] = "bu oyun motorunda yok (Unity, Unreal ve Ren'Py oyunlarında çalışır)"
        elif self.engine == "unity" and self.has_melonloader:
            modes["hook"] = "oyunda MelonLoader kurulu, BepInEx ile çakışır"
        if not (self.unreal_paks or self.text_files or self.engine == "bethesda"):
            modes["dosya"] = "çevrilebilir dil dosyası bulunamadı"
        elif self.pak_signed and self.anticheat and not self.text_files:
            modes["dosya"] = ("oyunun dosyaları imzalı ve anti-cheat korumalı: oyun değiştirilmiş dosyayı yüklemez. "
                              "Glossa yazıları oyuna dokunmadan okuyup ekran çevirisinde kullanır")
        return modes

    @property
    def readable(self) -> bool:
        """Yazılar oyun dosyalarından (oyuna dokunmadan) okunabilir mi? Ekran çevirisi bunları kullanır."""
        return bool(self.unreal_paks or self.text_files or self.engine == "bethesda")

    def recommended_mode(self) -> str:
        modes = self.available_modes()
        # Unreal'da dosya yaması daha güvenli ve eksiksiz; canlı çeviri onu tamamlar
        order = (("dosya", "hook", "ocr") if self.engine in ("unreal", "rpgmaker", "bethesda", "source")
                 else ("hook", "dosya", "ocr"))
        for m in order:
            if not modes[m]:
                return m
        return "ocr"

    def summary(self) -> str:
        lines = [f"Oyun        : {self.name}", f"Klasör      : {self.root}"]
        if self.exe:
            lines.append(f"Çalıştırılabilir: {self.exe.name} ({self.arch or '?'})")
        eng = ENGINE_NAMES[self.engine]
        if self.engine == "unity" and self.unity_backend:
            eng += f" ({self.unity_backend.upper()})"
        if self.engine == "unreal":
            eng += f" - {len(self.unreal_paks)} pak dosyası" + (" (IoStore)" if self.unreal_iostore else "")
        lines.append(f"Oyun motoru : {eng}")
        if self.anticheat:
            lines.append("Anti-cheat  : " + ", ".join(sorted(set(self.anticheat))) + "  -> dosya yaması oyun kapalıyken yapılır")
        else:
            lines.append("Anti-cheat  : bulunamadı")
        if self.text_files:
            lines.append(f"Dil dosyası : {len(self.text_files)} aday dosya")
        if self.has_bepinex:
            lines.append(f"BepInEx     : kurulu (sürüm {self.bepinex_major or '?'})")
        if self.has_melonloader:
            lines.append("MelonLoader : kurulu")
        lines += [f"Not         : {n}" for n in self.notes]
        return "\n".join(lines)


ENGINE_NAMES = {"unity": "Unity", "unreal": "Unreal Engine", "renpy": "Ren'Py", "rpgmaker": "RPG Maker",
                "source": "Source",
                "godot": "Godot", "bethesda": "Creation Engine (Bethesda)", "bilinmiyor": "Bilinmiyor"}

RPGM_FILES = re.compile(r"^(Map\d{3}|CommonEvents|Troops|Items|Weapons|Armors|Skills|States|Actors|Classes|Enemies|"
                        r"System)\.json$", re.I)


def pe_arch(exe: Path) -> str | None:
    try:
        with open(exe, "rb") as f:
            if f.read(2) != b"MZ":
                return None
            f.seek(0x3C)
            off = struct.unpack("<I", f.read(4))[0]
            f.seek(off)
            if f.read(4) != b"PE\0\0":
                return None
            machine = struct.unpack("<H", f.read(2))[0]
    except (OSError, struct.error):
        return None
    return {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine)


def _walk(root: Path, max_depth: int = MAX_DEPTH):
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        p = Path(dirpath)
        depth = len(p.parts) - root_depth
        # Gereksiz büyük klasörlere girme
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in
                       ("__pycache__", "node_modules", "shadercache", "_oyunceviri_yedek")]
        if depth >= max_depth:
            dirnames[:] = []
        yield p, dirnames, filenames, depth


def detect(root: Path | str) -> GameInfo:
    root = Path(root).expanduser().resolve()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        raise FileNotFoundError(f"Klasör bulunamadı: {root}")
    info = GameInfo(root=root, name=root.name)

    exes: list[tuple[Path, int]] = []
    unity_candidates: list[tuple[Path, Path]] = []  # (exe, data_dir)
    for p, dirnames, filenames, depth in _walk(root):
        lower_files = {f.lower(): f for f in filenames}
        # anti-cheat
        for name in list(dirnames) + filenames:
            low = name.lower()
            for ac_name, rx in _AC_RE:
                if rx.match(low):
                    if ac_name == "Bilinmeyen anti-cheat" and info.anticheat:
                        break
                    info.anticheat.append(ac_name)
                    info.anticheat_files.append(p / name)
                    break
        # exe listesi
        for f in filenames:
            if f.lower().endswith(".exe") and not SKIP_EXES.search(f):
                exes.append((p / f, depth))
        # Unity
        for d in dirnames:
            if d.endswith("_Data"):
                exe_name = d[:-5] + ".exe"
                if exe_name.lower() in lower_files:
                    unity_candidates.append((p / lower_files[exe_name.lower()], p / d))
        # Unreal
        if p.name.lower() == "paks" and p.parent.name.lower() == "content":
            for f in filenames:
                fl = f.lower()
                if fl.endswith(".pak"):
                    info.unreal_paks.append(p / f)
                elif fl.endswith(".utoc"):
                    info.unreal_iostore = True
                elif fl.endswith(".sig") and not fl.startswith("zzz_oyunceviri"):
                    info.pak_signed = True
            # ~mods klasöründeki kendi pak'ımızı da gör
            mods = p / "~mods"
            if mods.is_dir():
                for f in mods.iterdir():
                    if f.name.lower().startswith("zzz_oyunceviri"):
                        info.has_our_install = True
        # BepInEx / MelonLoader
        if depth <= 2:
            if "bepinex" in [d.lower() for d in dirnames]:
                core = p / "BepInEx" / "core"
                if core.is_dir():
                    info.has_bepinex = True
                    if (core / "BepInEx.Core.dll").exists():
                        info.bepinex_major = 6
                    elif (core / "BepInEx.dll").exists():
                        info.bepinex_major = 5
            if "melonloader" in [d.lower() for d in dirnames]:
                info.has_melonloader = True
            if "oyunceviri_kurulum.json" in lower_files:
                info.has_our_install = True
        # açık dil dosyaları
        if LOC_DIR_RE.match(p.name) or any(LOC_DIR_RE.match(part) for part in p.parts[len(root.parts):]):
            for f in filenames:
                fp = p / f
                if fp.suffix.lower() in LOC_EXTS and _looks_like_source_lang(fp):
                    info.text_files.append(fp)

    info.anticheat_files = info.anticheat_files[:20]
    _detect_other_engines(root, info)

    if info.engine in ("renpy", "rpgmaker", "godot"):
        pass
    elif unity_candidates:
        info.engine = "unity"
        exe, data = sorted(unity_candidates, key=lambda c: len(c[0].parts))[0]
        info.exe, info.unity_data = exe, data
        game_dir = exe.parent
        if (game_dir / "GameAssembly.dll").exists() or (data / "il2cpp_data").is_dir():
            info.unity_backend = "il2cpp"
        elif (data / "Managed").is_dir():
            info.unity_backend = "mono"
        else:
            info.notes.append("Unity türü (Mono/IL2CPP) anlaşılamadı.")
    elif info.unreal_paks:
        info.engine = "unreal"
        shipping = [e for e, _ in exes if e.name.lower().endswith("-shipping.exe")]
        info.exe = shipping[0] if shipping else None
    if info.exe is None and exes:
        # Kök klasöre en yakın, en büyük exe
        exes.sort(key=lambda e: (e[1], -_size(e[0])))
        info.exe = exes[0][0]
    if info.exe:
        info.arch = pe_arch(info.exe)
        if info.engine == "unity" and info.name.lower() in ("common", "steamapps", "games"):
            info.name = info.exe.stem
    if info.engine == "unreal" and info.unreal_iostore:
        info.notes.append("UE5 IoStore oyunu: .locres yaması çoğunlukla çalışır ama garanti değil.")
    if info.text_files and len(info.text_files) > 200:
        info.notes.append(f"{len(info.text_files)} dil dosyası bulundu, ilk 200'ü kullanılacak.")
        info.text_files = info.text_files[:200]
    return info


def _detect_other_engines(root: Path, info: GameInfo) -> None:
    """Ren'Py, RPG Maker MV/MZ, Bethesda (Creation Engine) ve Godot oyunlarını tanır."""
    from .modes.bethesda import EXES
    if (root / "Data").is_dir() and any((root / e).exists() for e in EXES) or (
            (root / "Data").is_dir() and any(p.name.lower() in EXES for p in root.glob("*.exe"))):
        info.engine, info.game_data = "bethesda", root / "Data"
        return
    res = [p for p in root.glob("*/resource/*_english.txt") if not p.name.lower().startswith("closecaption")]
    if res and ((root / "bin").is_dir() or any(root.glob("*/bin")) or (root / "hl2.exe").exists()):
        info.engine = "source"
        info.text_files = sorted(set(info.text_files) | set(res))
        return
    for base in (root, *[d for d in root.iterdir() if d.is_dir()][:20]):
        if (base / "renpy").is_dir() and (base / "game").is_dir():
            info.engine, info.game_data = "renpy", base / "game"
            return
        for data in (base / "www" / "data", base / "data"):
            if (data / "System.json").is_file() and ((base / "js").is_dir() or (base / "www" / "js").is_dir()):
                info.engine, info.game_data = "rpgmaker", data
                files = sorted(f for f in data.iterdir() if RPGM_FILES.match(f.name))
                info.text_files = [f for f in info.text_files if f.parent != data] + files
                return
        if any(base.glob("*.pck")) or (base / "project.godot").is_file():
            info.engine = "godot"
            return


def _size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


_OTHER_LANG_RE = re.compile(
    r"(^|[\\/_.\-])(de|fr|es|it|ru|pl|pt|ja|jp|ko|kr|zh|cn|tw|chs|cht|ar|cs|hu|nl|sv|uk|th|"
    r"german|french|spanish|italian|russian|polish|portuguese|japanese|korean|chinese|schinese|"
    r"tchinese|arabic|czech|hungarian|dutch|swedish|ukrainian|thai|brazilian|latam)([\\/_.\-]|$)", re.I)


def _looks_like_source_lang(fp: Path) -> bool:
    """Başka bir dile ait olduğu belli olan dosyaları ele (ör. fr.json, german.txt)."""
    rel = fp.as_posix()
    tail = "/".join(Path(rel).parts[-3:])
    if _OTHER_LANG_RE.search(tail):
        return False
    try:
        if fp.stat().st_size > 50 * 1024 * 1024 or fp.stat().st_size < 10:
            return False
    except OSError:
        return False
    return True
