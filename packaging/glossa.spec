# PyInstaller tarifi:  pyinstaller packaging/glossa.spec --noconfirm   (proje kökünden)
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
datas = [
    (str(ROOT / "ayarlar.ornek.toml"), "."),
    (str(ROOT / "README.md"), "."),
    (str(ROOT / "oyunceviri" / "gui" / "assets"), "oyunceviri/gui/assets"),
]
plugin = ROOT / "packaging" / "xunity" / "bin" / "GlossaTranslate.dll"
if plugin.is_file():                 # Unity oyun içi çevirisi için toplu gönderim eklentisi
    datas.append((str(plugin), "xunity"))
else:
    print("[glossa] GlossaTranslate.dll yok; oyun içi çeviri tek tek istekle çalışır")
binaries = []
hidden = ["pynput.keyboard._win32", "pynput.mouse._win32", "pynput._util.win32"]
hidden += collect_submodules("oyunceviri")

for pkg in ("winrt", "rapidocr_onnxruntime"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hidden += h
    except Exception as e:   # isteğe bağlı paketler kurulu değilse atla
        print(f"[glossa] {pkg} paketlenmedi: {e}")

a = Analysis(
    [str(Path(SPECPATH) / "glossa_main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Glossa",
    icon=str(Path(SPECPATH) / "glossa.ico"),
    version=str(Path(SPECPATH) / "version_info.txt"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Glossa", upx=False)
