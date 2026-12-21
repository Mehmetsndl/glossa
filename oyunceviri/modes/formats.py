"""Dil dosyası biçimleri: her biçim için (anahtar, metin) çıkarma ve geri yazma.

    locres  - Unreal Engine
    json    - {"menu_play": "Play", ...} ya da iç içe yapılar
    csv/tsv - anahtar,en,fr,... sütunlu tablolar (İngilizce sütun yerinde değiştirilir)
    po      - gettext
    kv      - key=value / "key" "value" (Valve) satırları (.txt, .ini)
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..translate.protect import needs_translation
from .locres import LocresFile

_ID_RE = re.compile(r"[a-z0-9]+(?:[_.\-/:][a-z0-9]+)+|[A-Z0-9]+(?:_[A-Z0-9]+)+|#?[0-9a-fA-F]{6,8}|[a-z][a-zA-Z0-9]*[A-Z][a-zA-Z0-9]*")


def looks_like_text(s: str) -> bool:
    """Kimlik/kod gibi duran değerleri (ui_button_play, MAX_HP, #ff00aa, camelCase) ele."""
    if not needs_translation(s):
        return False
    t = s.strip()
    if " " not in t and _ID_RE.fullmatch(t):
        return False
    return True


# ------------------------------------------------------------------ kodlama

@dataclass
class Decoded:
    text: str
    bom: bool
    newline: str


def decode(data: bytes) -> Decoded:
    bom = data.startswith(b"\xef\xbb\xbf")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16")
        bom = True
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    newline = "\r\n" if "\r\n" in text[:5000] else "\n"
    return Decoded(text, bom, newline)


def encode(text: str, d: Decoded) -> bytes:
    return (b"\xef\xbb\xbf" if d.bom else b"") + text.encode("utf-8")


# ------------------------------------------------------------------ biçimler

class Format:
    name = ""

    def extract(self, data: bytes) -> list[tuple[str, str]]:
        raise NotImplementedError

    def apply(self, data: bytes, tr: dict[str, str]) -> bytes:
        raise NotImplementedError


class LocresFormat(Format):
    name = "locres"

    def extract(self, data):
        f = LocresFile.from_bytes(data)
        return [(json.dumps([ns, e.key], ensure_ascii=False), e.value) for ns, e in f.items()]

    def apply(self, data, tr):
        f = LocresFile.from_bytes(data)
        for ns, e in f.items():
            k = json.dumps([ns, e.key], ensure_ascii=False)
            if k in tr:
                e.value = tr[k]
        return f.to_bytes()


class JsonFormat(Format):
    name = "json"

    def _walk(self, node, path: str, visit: Callable):
        if isinstance(node, dict):
            for k in list(node):
                p = f"{path}/{_esc(k)}"
                if isinstance(node[k], str):
                    r = visit(p, node[k])
                    if r is not None:
                        node[k] = r
                else:
                    self._walk(node[k], p, visit)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                p = f"{path}/{i}"
                if isinstance(v, str):
                    r = visit(p, v)
                    if r is not None:
                        node[i] = r
                else:
                    self._walk(v, p, visit)

    def extract(self, data):
        d = decode(data)
        obj = json.loads(d.text)
        out: list[tuple[str, str]] = []
        self._walk(obj, "", lambda p, v: out.append((p, v)) if looks_like_text(v) else None)
        return out

    def apply(self, data, tr):
        d = decode(data)
        obj = json.loads(d.text)
        self._walk(obj, "", lambda p, v: tr.get(p))
        indent = _detect_indent(d.text)
        if indent is None:
            text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        else:
            text = json.dumps(obj, ensure_ascii=False, indent=indent)
        if d.newline == "\r\n":
            text = text.replace("\n", "\r\n")
        return encode(text, d)


def _esc(k: str) -> str:
    return str(k).replace("~", "~0").replace("/", "~1")


def _detect_indent(text: str):
    lines = text.splitlines()
    if len(lines) <= 1:
        return None
    for line in lines[1:20]:
        m = re.match(r"^(\s+)\S", line)
        if m:
            ws = m.group(1)
            return "\t" if ws.startswith("\t") else len(ws)
    return 2


SOURCE_COLS = ("en", "english", "en-us", "en_us", "enus", "en-gb", "eng", "source", "text",
               "value", "string", "default", "original", "english(united states)")


class CsvFormat(Format):
    name = "csv"

    def __init__(self, delimiter: str | None = None):
        self.delimiter = delimiter

    def _parse(self, data: bytes):
        d = decode(data)
        delim = self.delimiter
        if delim is None:
            sample = d.text[:5000]
            try:
                delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
            except csv.Error:
                delim = ","
        rows = list(csv.reader(io.StringIO(d.text, newline=""), delimiter=delim))
        return d, delim, rows

    def _source_col(self, rows) -> int | None:
        if not rows:
            return None
        header = [h.strip().lower() for h in rows[0]]
        for name in SOURCE_COLS:
            if name in header:
                return header.index(name)
        if len(header) == 2:
            return 1
        return None

    def extract(self, data):
        d, delim, rows = self._parse(data)
        col = self._source_col(rows)
        if col is None:
            return []
        out = []
        for i, row in enumerate(rows[1:], start=1):
            if col < len(row) and looks_like_text(row[col]):
                key = f"{i}:{row[0] if row and col != 0 else ''}"
                out.append((key, row[col]))
        return out

    def apply(self, data, tr):
        d, delim, rows = self._parse(data)
        col = self._source_col(rows)
        if col is None:
            return data
        for i, row in enumerate(rows[1:], start=1):
            key = f"{i}:{row[0] if row and col != 0 else ''}"
            if key in tr and col < len(row):
                row[col] = tr[key]
        quote_all = d.text.lstrip("\ufeff").startswith('"')
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delim, lineterminator=d.newline,
                       quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL)
        w.writerows(rows)
        return encode(buf.getvalue(), d)


# ---- gettext .po

_PO_STR = re.compile(r'^\s*"(.*)"\s*$')


def _po_unescape(s: str) -> str:
    return s.encode("latin-1", "backslashreplace").decode("unicode_escape") if "\\" in s else s


def _po_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


class PoFormat(Format):
    name = "po"

    def _entries(self, text: str):
        """(msgctxt, msgid, msgstr, msgstr_satir_araligi) listesi."""
        lines = text.splitlines()
        entries = []
        cur: dict = {}
        field = None
        i = 0

        def flush():
            if "msgid" in cur and "msgstr" in cur and "plural" not in cur:
                entries.append(dict(cur))
            cur.clear()

        while i < len(lines):
            line = lines[i]
            s = line.strip()
            if not s:
                flush()
                field = None
            elif s.startswith("#"):
                if field == "msgstr":
                    flush()
                    field = None
            elif s.startswith("msgctxt "):
                if field == "msgstr":
                    flush()
                field = "msgctxt"
                cur["msgctxt"] = _po_unescape(_PO_STR.match(s[8:]).group(1)) if _PO_STR.match(s[8:]) else ""
            elif s.startswith("msgid_plural"):
                cur["plural"] = True
                field = "plural"
            elif s.startswith("msgid "):
                if field == "msgstr":
                    flush()
                field = "msgid"
                m = _PO_STR.match(s[6:])
                cur["msgid"] = _po_unescape(m.group(1)) if m else ""
            elif s.startswith("msgstr["):
                cur["plural"] = True
                field = "plural"
            elif s.startswith("msgstr "):
                field = "msgstr"
                m = _PO_STR.match(s[7:])
                cur["msgstr"] = _po_unescape(m.group(1)) if m else ""
                cur["span"] = [i, i]
            elif s.startswith('"') and field in ("msgctxt", "msgid", "msgstr"):
                m = _PO_STR.match(s)
                if m:
                    cur[field] = cur.get(field, "") + _po_unescape(m.group(1))
                    if field == "msgstr":
                        cur["span"][1] = i
            i += 1
        flush()
        return lines, entries

    @staticmethod
    def _key(e) -> str:
        return (e.get("msgctxt", "") + "\x04" if e.get("msgctxt") else "") + e["msgid"]

    def extract(self, data):
        d = decode(data)
        _, entries = self._entries(d.text)
        out = []
        for e in entries:
            if not e["msgid"]:
                continue  # başlık
            src = e["msgstr"] or e["msgid"]
            if looks_like_text(src):
                out.append((self._key(e), src))
        return out

    def apply(self, data, tr):
        d = decode(data)
        lines, entries = self._entries(d.text)
        for e in reversed(entries):
            k = self._key(e)
            if e["msgid"] and k in tr:
                a, b = e["span"]
                indent = lines[a][: len(lines[a]) - len(lines[a].lstrip())]
                lines[a:b + 1] = [f'{indent}msgstr "{_po_escape(tr[k])}"']
        return encode(d.newline.join(lines) + d.newline, d)


# ---- key=value ve Valve "key" "value"

_VALVE = re.compile(r'^(\s*"((?:[^"\\]|\\.)*)"\s+")((?:[^"\\]|\\.)*)("\s*(?://.*)?)$')
_KV = re.compile(r'^(\s*([^=;#\[\s][^=]*?)\s*=\s*)("?)(.*?)(\3)(\s*)$')


class KvFormat(Format):
    name = "kv"

    def _scan(self, text: str):
        lines = text.splitlines()
        found = []  # (satır no, anahtar, değer, kalıp)
        self._skipped = 0
        for i, line in enumerate(lines):
            s = line.strip()
            if not s or s.startswith(("//", ";", "#")) or (s.startswith("[") and s.endswith("]")):
                continue
            m = _VALVE.match(line)
            if m:
                key = m.group(2)
                if key.lower().startswith("[english]"):
                    self._skipped += 1
                    continue
                found.append((i, key, m.group(3).replace('\\"', '"'), "valve"))
                continue
            m = _KV.match(line)
            if m:
                found.append((i, m.group(2).strip(), m.group(4), "kv"))
        return lines, found

    def extract(self, data):
        d = decode(data)
        lines, found = self._scan(d.text)
        meaningful = [x for x in lines if x.strip()
                      and not x.strip().startswith(("//", ";", "#", "{", "}", "["))
                      and not re.fullmatch(r'\s*"[^"]*"\s*', x)]     # Valve blok adları ("lang")
        if not found or len(found) + self._skipped < 0.5 * max(1, len(meaningful)):
            return []   # bu bir dil dosyasına benzemiyor
        return [(f"{i}:{k}", v) for i, k, v, _ in found if looks_like_text(v)]

    def apply(self, data, tr):
        d = decode(data)
        lines, found = self._scan(d.text)
        for i, k, v, kind in found:
            key = f"{i}:{k}"
            if key not in tr:
                continue
            new = tr[key]
            if kind == "valve":
                m = _VALVE.match(lines[i])
                lines[i] = m.group(1) + new.replace('"', '\\"') + m.group(4)
            else:
                m = _KV.match(lines[i])
                lines[i] = m.group(1) + m.group(3) + new + m.group(5) + m.group(6)
        trailing = d.newline if d.text.endswith(("\n", "\r")) else ""
        return encode(d.newline.join(lines) + trailing, d)


def format_for(path: str | Path) -> Format | None:
    from .rpgmaker import RpgMakerFormat, is_rpgmaker_path
    if is_rpgmaker_path(str(path)):
        return RpgMakerFormat(str(path))
    from .source_engine import SourceResourceFormat, is_source_path
    if is_source_path(str(path)):
        return SourceResourceFormat()
    ext = Path(path).suffix.lower()
    if ext in (".strings", ".dlstrings", ".ilstrings"):
        from .bethesda import StringsFormat
        return StringsFormat(str(path))
    return {
        ".locres": LocresFormat(),
        ".json": JsonFormat(),
        ".csv": CsvFormat(),
        ".tsv": CsvFormat("\t"),
        ".po": PoFormat(),
        ".txt": KvFormat(),
        ".ini": KvFormat(),
    }.get(ext)
