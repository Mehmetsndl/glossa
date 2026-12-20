"""Eklentiyi derlemek için XUnity.AutoTranslator'ın (BepInEx sürümü) çekirdek DLL'lerini indirir."""
import io
import os
import sys
import zipfile
from pathlib import Path

import requests

OUT = Path(__file__).parent / "ref"
NEED = ("XUnity.AutoTranslator.Plugin.Core.dll", "XUnity.Common.dll")
h = {"Accept": "application/vnd.github+json", "User-Agent": "glossa-build"}
if os.environ.get("GH_TOKEN"):
    h["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
rel = requests.get("https://api.github.com/repos/bbepis/XUnity.AutoTranslator/releases/latest", headers=h, timeout=30)
rel.raise_for_status()
asset = next(a for a in rel.json()["assets"]
             if a["name"].startswith("XUnity.AutoTranslator-BepInEx-") and "IL2CPP" not in a["name"])
print("XUnity:", asset["name"])
data = requests.get(asset["browser_download_url"], timeout=120).content
OUT.mkdir(exist_ok=True)
with zipfile.ZipFile(io.BytesIO(data)) as z:
    for name in z.namelist():
        if Path(name).name in NEED:
            (OUT / Path(name).name).write_bytes(z.read(name))
            print("  ", name)
missing = [n for n in NEED if not (OUT / n).exists()]
if missing:
    sys.exit(f"Bulunamadı: {missing}")
