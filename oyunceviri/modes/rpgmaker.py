"""RPG Maker MV/MZ veri dosyaları (data/*.json).

Diyaloglar olay komutlarında durur: 401 (mesaj satırı), 405 (kayan yazı satırı), 102 (seçenekler),
402 (seçenek dalı; seçenek metniyle aynı olmalı), 101 (MZ: konuşan adı), 320/324/325 (ad değiştir).
Bir mesaj kutusunun satırları (art arda gelen 401'ler) tek metin olarak çevrilir, sonra aynı sayıda
satıra geri dağıtılır; böylece yarım cümleler ayrı ayrı çevrilmez.

Anahtarlar JSON işaretçisidir ("/12/note" gibi). Mesaj kutuları "kutu:/events/3/pages/0/list/5:4"
biçimindedir: listedeki 5. komuttan başlayan 4 satır.
"""

from __future__ import annotations

import json
import re

from .formats import Decoded, Format, decode, looks_like_text

DB_FIELDS = {
    "Actors": ("name", "nickname", "profile"),
    "Classes": ("name",),
    "Items": ("name", "description"),
    "Weapons": ("name", "description"),
    "Armors": ("name", "description"),
    "Skills": ("name", "description", "message1", "message2"),
    "States": ("name", "message1", "message2", "message3", "message4"),
    "Enemies": ("name",),
}
SYSTEM_LISTS = ("elements", "skillTypes", "weaponTypes", "armorTypes", "equipTypes")
TERM_LISTS = ("basic", "commands", "params")
LINE_CODES = (401, 405)
MAX_LINE = 54          # mesaj kutusuna sığan yaklaşık karakter (varsayılan yazı tipiyle)


def _kind(path: str) -> str:
    name = re.split(r"[\\/]", path)[-1]
    return name[:-5] if name.lower().endswith(".json") else name


def _ptr(parts) -> str:
    return "/" + "/".join(str(p) for p in parts)


def _get(root, ptr: str):
    cur = root
    for p in ptr.strip("/").split("/"):
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    return cur


def _set(root, ptr: str, value) -> None:
    parts = ptr.strip("/").split("/")
    cur = root
    for p in parts[:-1]:
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    last = parts[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def _event_lists(kind: str, data):
    """(işaretçi parçaları, komut listesi) çiftleri."""
    if kind.startswith("Map") and isinstance(data, dict):
        for ei, ev in enumerate(data.get("events") or []):
            if isinstance(ev, dict):
                for pi, page in enumerate(ev.get("pages") or []):
                    if isinstance(page, dict) and isinstance(page.get("list"), list):
                        yield ("events", ei, "pages", pi, "list"), page["list"]
    elif kind == "CommonEvents" and isinstance(data, list):
        for ci, ce in enumerate(data):
            if isinstance(ce, dict) and isinstance(ce.get("list"), list):
                yield (ci, "list"), ce["list"]
    elif kind == "Troops" and isinstance(data, list):
        for ti, tr in enumerate(data):
            if isinstance(tr, dict):
                for pi, page in enumerate(tr.get("pages") or []):
                    if isinstance(page, dict) and isinstance(page.get("list"), list):
                        yield (ti, "pages", pi, "list"), page["list"]


def _text(v) -> bool:
    return isinstance(v, str) and looks_like_text(v)


def split_lines(text: str, n: int, width: int = MAX_LINE) -> list[str]:
    """Çeviriyi mesaj kutusunun satırlarına dağıtır. Model satır sonlarını koruduysa onları kullanır."""
    given = text.split("\n")
    if len(given) == n:
        return given
    words = " ".join(t.strip() for t in given).split()
    lines: list[str] = []
    cur = ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width and len(lines) < n - 1:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}" if cur else w
    lines.append(cur)
    return lines + [""] * (n - len(lines))


class RpgMakerFormat(Format):
    name = "rpgmaker"

    def __init__(self, path: str = ""):
        self.kind = _kind(path)

    # ---------------------------------------------------------------- çıkar
    def extract(self, data: bytes) -> list[tuple[str, str]]:
        root = json.loads(decode(data).text)
        out: list[tuple[str, str]] = []
        k = self.kind
        if k in DB_FIELDS and isinstance(root, list):
            for i, row in enumerate(root):
                if isinstance(row, dict):
                    for f in DB_FIELDS[k]:
                        if _text(row.get(f)):
                            out.append((_ptr((i, f)), row[f]))
        elif k == "System" and isinstance(root, dict):
            if _text(root.get("gameTitle")):
                out.append(("/gameTitle", root["gameTitle"]))
            if _text(root.get("currencyUnit")):
                out.append(("/currencyUnit", root["currencyUnit"]))
            for lst in SYSTEM_LISTS:
                for i, v in enumerate(root.get(lst) or []):
                    if _text(v):
                        out.append((_ptr((lst, i)), v))
            terms = root.get("terms") or {}
            for lst in TERM_LISTS:
                for i, v in enumerate(terms.get(lst) or []):
                    if _text(v):
                        out.append((_ptr(("terms", lst, i)), v))
            for key, v in (terms.get("messages") or {}).items():
                if _text(v):
                    out.append((_ptr(("terms", "messages", key)), v))
        if k.startswith("Map") and isinstance(root, dict) and _text(root.get("displayName")):
            out.append(("/displayName", root["displayName"]))
        for base, cmds in _event_lists(k, root):
            out += self._from_commands(base, cmds)
        return out

    def _from_commands(self, base, cmds: list) -> list[tuple[str, str]]:
        out = []
        i = 0
        while i < len(cmds):
            c = cmds[i]
            code = c.get("code") if isinstance(c, dict) else None
            params = c.get("parameters") or [] if isinstance(c, dict) else []
            if code in LINE_CODES:
                j = i
                lines = []
                while j < len(cmds) and isinstance(cmds[j], dict) and cmds[j].get("code") == code:
                    p = cmds[j].get("parameters") or [""]
                    lines.append(p[0] if p and isinstance(p[0], str) else "")
                    j += 1
                text = "\n".join(lines).strip("\n")
                if _text(text):
                    out.append((f"kutu:{_ptr(base + (i,))}:{j - i}", text))
                i = j
                continue
            if code == 102 and params and isinstance(params[0], list):
                for ci, ch in enumerate(params[0]):
                    if _text(ch):
                        out.append((_ptr(base + (i, "parameters", 0, ci)), ch))
            elif code == 101 and len(params) > 4 and _text(params[4]):          # MZ konuşan adı
                out.append((_ptr(base + (i, "parameters", 4)), params[4]))
            elif code in (320, 324, 325) and len(params) > 1 and _text(params[1]):
                out.append((_ptr(base + (i, "parameters", 1)), params[1]))
            i += 1
        return out

    # ---------------------------------------------------------------- uygula
    def apply(self, data: bytes, tr: dict[str, str]) -> bytes:
        d: Decoded = decode(data)
        root = json.loads(d.text)
        choice_map: dict[str, str] = {}
        for key, value in tr.items():
            if not value:
                continue
            if key.startswith("kutu:"):
                ptr = key[len("kutu:"): key.rindex(":")]
                n = int(key[key.rindex(":") + 1:])
                parts = ptr.strip("/").split("/")
                cmds = _get(root, "/" + "/".join(parts[:-1]))
                start = int(parts[-1])
                for off, line in enumerate(split_lines(value, n)):
                    cmd = cmds[start + off]
                    if cmd.get("parameters"):
                        cmd["parameters"][0] = line
                continue
            try:
                old = _get(root, key)
            except (KeyError, IndexError, ValueError, TypeError):
                continue
            if isinstance(old, str):
                _set(root, key, value)
                if "/parameters/0/" in key:
                    choice_map[old] = value
        if choice_map:                     # "Seçenek şuysa" dalları seçenek metniyle aynı kalmalı
            for _, cmds in _event_lists(self.kind, root):
                for c in cmds:
                    if isinstance(c, dict) and c.get("code") == 402:
                        p = c.get("parameters") or []
                        if len(p) > 1 and p[1] in choice_map:
                            p[1] = choice_map[p[1]]
        text = json.dumps(root, ensure_ascii=False, separators=(",", ":"))
        return (b"\xef\xbb\xbf" if d.bom else b"") + text.encode("utf-8")


def is_rpgmaker_path(path: str) -> bool:
    from ..detect import RPGM_FILES
    p = path.replace("\\", "/")
    return "/data/" in "/" + p and bool(RPGM_FILES.match(p.rsplit("/", 1)[-1]))
