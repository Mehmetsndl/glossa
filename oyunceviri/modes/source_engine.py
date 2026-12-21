"""Valve Source motoru dil dosyaları: <oyun>/resource/<ad>_english.txt (KeyValues).

    "lang"
    {
        "Language"  "English"
        "Tokens"
        {
            "HL2_Chapter1_Title"    "POINT INSERTION"
            "[english]HL2_..."      "..."      <- çevirmen notu, atlanır
        }
    }

Dosyalar çoğunlukla UTF-16 LE (BOM'lu) olur; Glossa aynı kodlamayla geri yazar. Oyun dili
İngilizce kalırken Türkçe görünsün diye _english.txt dosyasının kendisi (yedeklenip) değiştirilir.
"""

from __future__ import annotations

import re

from .formats import Format, looks_like_text

SOURCE_RE = re.compile(r"(?i)(^|/)resource/(?!closecaption)[^/]+_english\.txt$")


def _decode(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le"), "utf-16-le"
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be"), "utf-16-be"
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8-sig"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "utf-8"


def _encode(text: str, enc: str) -> bytes:
    if enc == "utf-16-le":
        return b"\xff\xfe" + text.encode("utf-16-le")
    if enc == "utf-16-be":
        return b"\xfe\xff" + text.encode("utf-16-be")
    if enc == "utf-8-sig":
        return b"\xef\xbb\xbf" + text.encode("utf-8")
    return text.encode("utf-8")


_TOK = re.compile(r'"((?:[^"\\]|\\.)*)"|(\{)|(\})|(//[^\n]*)|(\[[^\]\n]*\])', re.S)


def _unesc(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def _pairs(text: str):
    """Tokens bloğundaki (anahtar, değer_yayılımı, değer) üçlüleri. Yayılım tırnak içidir."""
    stack: list[str] = []
    last_str = None
    pending_key = None
    for m in _TOK.finditer(text):
        s, ob, cb, comment, cond = m.groups()
        if comment is not None or cond is not None:
            continue
        if ob:
            stack.append((last_str or "").lower())
            last_str = pending_key = None
            continue
        if cb:
            if stack:
                stack.pop()
            last_str = pending_key = None
            continue
        in_tokens = bool(stack) and stack[-1] == "tokens"
        if in_tokens:
            if pending_key is None:
                pending_key = s
            else:
                yield pending_key, m.span(1), _unesc(s)
                pending_key = None
        last_str = s


class SourceResourceFormat(Format):
    name = "source-kv"

    def extract(self, data: bytes) -> list[tuple[str, str]]:
        text, _ = _decode(data)
        out = []
        for key, _span, value in _pairs(text):
            if key.lower().startswith("[english]") or not looks_like_text(value):
                continue
            out.append((key, value))
        return out

    def apply(self, data: bytes, tr: dict[str, str]) -> bytes:
        text, enc = _decode(data)
        parts, pos = [], 0
        for key, (a, b), _value in _pairs(text):
            if key in tr and tr[key]:
                parts.append(text[pos:a])
                parts.append(_esc(tr[key]))
                pos = b
        parts.append(text[pos:])
        return _encode("".join(parts), enc)


def is_source_path(path: str) -> bool:
    return bool(SOURCE_RE.search(str(path).replace("\\", "/")))
