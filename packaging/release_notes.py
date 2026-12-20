"""CHANGELOG.md içinden verilen sürümün notlarını çıkarır (GitHub sürüm açıklaması olur)."""
import re
import sys
from pathlib import Path

v = sys.argv[1].lstrip("vV")
text = Path(__file__).resolve().parent.parent.joinpath("CHANGELOG.md").read_text(encoding="utf-8")
m = re.search(rf"^##\s*\[?v?{re.escape(v)}\]?[^\n]*\n(.*?)(?=^##\s|\Z)", text, re.M | re.S)
body = (m.group(1).strip() if m else "Hata düzeltmeleri ve iyileştirmeler.")
body += ("\n\n---\n**Kurulum:** `Glossa-Setup-" + v + ".exe` dosyasını indirip çalıştır. "
         "Kuruluysa program bu sürümü kendisi haber verip kurar.\n\n"
         "Geliştirici: Mehmet · [Instagram @mehmet__sndl](https://instagram.com/mehmet__sndl) · "
         "[GitHub](https://github.com/Mehmetsndl) · lidnesdev@gmail.com")
Path("release_notes.md").write_text(body, encoding="utf-8")
print(body)
