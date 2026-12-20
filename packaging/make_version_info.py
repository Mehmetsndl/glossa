"""PyInstaller için Windows sürüm bilgisi (Özellikler > Ayrıntılar sekmesi) üretir."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
v = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "oyunceviri" / "__init__.py").read_text(encoding="utf-8")).group(1)
nums = [int(x) for x in re.findall(r"\d+", v)[:3]] + [0] * 4
t = tuple(nums[:4])
(Path(__file__).parent / "version_info.txt").write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041F04B0', [
      StringStruct('CompanyName', 'Mehmet (github.com/Mehmetsndl)'),
      StringStruct('FileDescription', 'Glossa - oyunları Türkçe oyna'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', 'Glossa'),
      StringStruct('LegalCopyright', 'Mehmet · lidnesdev@gmail.com'),
      StringStruct('OriginalFilename', 'Glossa.exe'),
      StringStruct('ProductName', 'Glossa'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [0x041F, 1200])])
  ]
)
""", encoding="utf-8")
print(v)
