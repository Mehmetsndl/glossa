"""Değişkenleri ve etiketleri ({0}, %s, <color=...>, [E], \\n ...) çeviriden korur.

Metindeki korunacak parçalar ⟦0⟧, ⟦1⟧ ... işaretleriyle değiştirilir, model bu işaretlere
dokunmaz, çeviri gelince eski haline döndürülür. İşaretlerden biri kaybolursa çeviri
geçersiz sayılır.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

TOKEN_RE = re.compile(r"⟦(\d+)⟧")

_PATTERNS = [
    r"\\[A-Za-z]{1,3}\[[^\]\n]{0,12}\]",           # RPG Maker: \C[2] \N[1] \V[3] \I[64] \FS[24]
    r"\\[{}!.|<>^$G]",                             # RPG Maker: \{ \} \! \. \| \> \< \^ \$ \G
    r"\{(?:[a-z]+(?:=[^{}]*)?|/[a-z]*)\}",          # Ren'Py metin etiketleri: {b} {/b} {color=#f00} {w=0.5} {nw}
    # Unreal çoğul/cinsiyet ifadeleri: {Count}|plural(one=item,other=items)
    r"\{[^{}]+\}\|(?:plural|gender|ordinal|hpp)\((?:[^()]|\([^()]*\))*\)",
    r"\{\{[^{}]*\}\}",                       # {{degisken}}
    r"\{[^{}\s][^{}]{0,40}\}",               # {0} {name} {0:N2}
    r"%%",                                    # %%
    r"%(?:\d+\$)?[-+0#]*\d*(?:\.\d+)?(?:hh|h|ll|l)?[sdifuxXoeEgGcp@]",  # printf
    r"</>",                                   # Unreal rich text kapanışı
    r"</?[A-Za-z][A-Za-z0-9_.\-]*(?:[\s=][^<>]{0,80})?/?>",  # <color=#fff> <b> </b> <sprite name=x>
    r"\[/?(?:b|i|u|s|color|size|url|img|center|quote|code|font|sprite|icon|key|action)(?:=[^\]]*)?\]",
    r"\[[A-Z0-9][A-Z0-9 _+\-]{0,10}\]",       # [E] [LMB] [F1]  (tuş ipuçları)
    r"\[[a-z_][a-z0-9_.]*\]",                  # [player_name]  (Ren'Py vb. değişkenler)
    r"&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);",   # HTML varlıkları
    r"\\[nrt]",                               # yazı olarak \n \t
    r"\r?\n",                                 # gerçek satır sonu
    r"\$[A-Za-z_][A-Za-z0-9_]*\$",            # $VARIABLE$
]
PROTECT_RE = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))

_LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)


@dataclass
class Protected:
    original: str
    text: str                      # işaretli metin
    tokens: list[str] = field(default_factory=list)
    lead: str = ""                 # baştaki/sondaki boşluklar (modele gönderilmez)
    trail: str = ""

    def restore(self, translated: str) -> str | None:
        """İşaretleri geri koyar. İşaretler eksik/fazlaysa None döner."""
        found = Counter(int(m) for m in TOKEN_RE.findall(translated))
        expected = Counter(range(len(self.tokens)))
        if found != expected:
            return None
        return TOKEN_RE.sub(lambda m: self.tokens[int(m.group(1))], translated)


def protect(text: str) -> Protected:
    tokens: list[str] = []

    def repl(m: re.Match) -> str:
        tokens.append(m.group(0))
        return f"⟦{len(tokens) - 1}⟧"

    return Protected(text, PROTECT_RE.sub(repl, text), tokens)


_KEYS = {"LMB", "RMB", "MMB", "ESC", "TAB", "CTRL", "ALT", "SHIFT", "ENTER", "WASD", "SPACE", "DEL", "INS", "HOME",
         "END", "PGUP", "PGDN", "CAPS", "LB", "RB", "LT", "RT", "LS", "RS", "HP", "MP", "XP", "SP", "FPS", "UI", "ID",
         "PC", "NPC", "AI", "DLC", "FOV", "HDR", "VSYNC", "DLSS", "FSR", "TAA", "FXAA", "SSAO", "RGB", "USB", "VR"}


def needs_translation(text: str) -> bool:
    """Harf içermeyen, sadece değişken/etiketten oluşan veya dosya yolu gibi duran
    metinleri çevirmeye gerek yok."""
    if not text or not text.strip():
        return False
    stripped = PROTECT_RE.sub(" ", text)
    if not _LETTER_RE.search(stripped):
        return False
    s = text.strip()
    if re.fullmatch(r"[\w\-./\\]+\.(?:png|jpg|wav|ogg|mp3|json|txt|uasset|prefab|asset|mat|dds|tga|exe|dll|bat|"
                    r"ini|cfg|log|xml|csv|bin|dat)", s, re.I):
        return False
    if re.fullmatch(r"[xX×#]?\s?[\d.,:%+\-]+[xXkKmM%]?", s):   # x22, #3, 3x, 12:30, +5%, 1.2k
        return False
    letters = _LETTER_RE.findall(stripped)
    if len(letters) == 1:                                       # A, E, 5 E, [Q], (B)
        return False
    if " " not in s and len(s) <= 6 and re.search(r"\d", s):   # A1, F12, B2, LV5, 1st, 4K
        return False
    if s.upper() in _KEYS or re.fullmatch(r"(?:[A-Z]{1,5}\s?\+\s?)+[A-Z0-9]{1,5}", s) or re.fullmatch(
            r"(?:(?:ctrl|alt|shift|cmd|win|fn)\s*\+\s*)+\w{1,6}", s, re.I):          # LMB, ESC, CTRL+S, Ctrl + Shift + S
        return False
    if re.fullmatch(r"https?://\S+", s):
        return False
    return True


def token_count(text: str) -> int:
    return len(TOKEN_RE.findall(text))
