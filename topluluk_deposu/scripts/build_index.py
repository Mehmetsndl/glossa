"""packs/ klasöründeki paketleri denetler ve index.json'u üretir.

    python scripts/build_index.py            index.json'u yaz
    python scripts/build_index.py --kontrol  sadece denetle (çekme isteklerinde)
"""

import gzip
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEX16 = re.compile(r"^[0-9a-f]{16}$")
MAX_SIZE = 25 * 1024 * 1024


def check(data: dict) -> str | None:
    if data.get("format") != 1:
        return "format 1 değil"
    tr = data.get("translations")
    if not isinstance(tr, dict) or not tr or len(tr) > 400_000:
        return "çeviri listesi geçersiz"
    for k, v in tr.items():
        if not HEX16.match(k) or not isinstance(v, str) or len(v) > 4000:
            return "geçersiz satır (sadece 16 haneli parmak izi + çeviri olmalı)"
    if not isinstance(data.get("game"), str) or not data["game"].strip():
        return "oyun adı yok"
    extra = set(data) - {"format", "id", "game", "appid", "engine", "author", "notes", "created", "src_lang",
                         "dst_lang", "model", "reviewed", "entries", "version", "translations", "glossary"}
    if extra:
        return f"bilinmeyen alanlar: {sorted(extra)}"
    return None


def main() -> int:
    only_check = "--kontrol" in sys.argv
    packs, errors = [], []
    for f in sorted([*(ROOT / "packs").glob("*/*.glossa"), *(ROOT / "packs").glob("*/*.ocpaket")]):
        rel = f.relative_to(ROOT).as_posix()
        if f.stat().st_size > MAX_SIZE:
            errors.append(f"{rel}: dosya çok büyük")
            continue
        try:
            data = json.loads(gzip.decompress(f.read_bytes()))
        except Exception as e:  # noqa: BLE001
            errors.append(f"{rel}: okunamadı ({e})")
            continue
        err = check(data)
        if err:
            errors.append(f"{rel}: {err}")
            continue
        meta = {k: data.get(k) for k in ("id", "game", "appid", "engine", "author", "notes", "created",
                                          "model", "reviewed", "entries")}
        meta["entries"] = len(data["translations"])
        meta["path"] = rel
        meta["size"] = f.stat().st_size
        packs.append(meta)
    for e in errors:
        print("HATA:", e)
    if errors:
        return 1
    if not only_check:
        packs.sort(key=lambda p: (p.get("created") or "", p["entries"]), reverse=True)
        (ROOT / "index.json").write_text(json.dumps({"format": 1, "updated": time.strftime("%Y-%m-%d %H:%M"),
                                                      "packs": packs}, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    print(f"{len(packs)} paket {'denetlendi' if only_check else 'listelendi'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
