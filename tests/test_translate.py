import json
import re

import pytest

from oyunceviri.translate.backends import TranslationError, parse_json_reply, build_user_prompt
from oyunceviri.translate.glossary import load_overrides
from oyunceviri.translate.protect import needs_translation, protect
from oyunceviri.translate.translator import Translator


# ---------------------------------------------------------------- koruma

@pytest.mark.parametrize("text,tokens", [
    ("Press {0} to continue", ["{0}"]),
    ("You have %d gold and %s", ["%d", "%s"]),
    ("<color=#ff0000>Danger</color> ahead", ["<color=#ff0000>", "</color>"]),
    ("Press [E] to open", ["[E]"]),
    ("Line one\nLine two", ["\n"]),
    ("Line one\\nLine two", ["\\n"]),
    ("Hello [player_name]!", ["[player_name]"]),
    ("{Count}|plural(one=item,other=items) left", ["{Count}|plural(one=item,other=items)"]),
    ("50% off today", []),
    ("<RichText.Bold>Warning</> stop", ["<RichText.Bold>", "</>"]),
])
def test_protect_tokens(text, tokens):
    p = protect(text)
    assert p.tokens == tokens
    assert p.restore(p.text) == text


def test_restore_detects_missing_and_moved_tokens():
    p = protect("Give {0} to {1}")
    assert p.restore("⟦1⟧ kişisine ⟦0⟧ ver") == "{1} kişisine {0} ver"
    assert p.restore("⟦0⟧ ver") is None
    assert p.restore("⟦0⟧ ⟦0⟧ ⟦1⟧") is None


def test_needs_translation():
    assert needs_translation("New Game")
    assert not needs_translation("{0}/{1}")
    assert not needs_translation("12345")
    assert not needs_translation("ui/icons/sword.png")
    assert not needs_translation("   ")


def test_parse_json_reply_variants():
    assert parse_json_reply('{"t": {"1": "Yeni Oyun"}}') == {"1": "Yeni Oyun"}
    assert parse_json_reply('```json\n{"t": {"1": "A", "2": "B"}}\n```') == {"1": "A", "2": "B"}
    assert parse_json_reply('Sure! {"1": "X"} hope it helps') == {"1": "X"}
    with pytest.raises(TranslationError):
        parse_json_reply("no json here")


# ---------------------------------------------------------------- çevirmen

class FakeLLM:
    """Gerçek bir modelin davranışını taklit eder; bazı satırlarda işaretleri bozar."""
    name = "fake"

    def __init__(self, break_tokens_once=False, fail=False):
        self.calls = []
        self.break_once = break_tokens_once
        self.fail = fail

    def translate_batch(self, items, terms, context=None):
        self.calls.append((dict(items), [t.source for t in terms], context))
        if self.fail:
            raise TranslationError("kota doldu")
        out = {}
        for k, v in items.items():
            t = "TR:" + v
            if self.break_once and "⟦" in v:
                t = re.sub(r"⟦\d+⟧", "", t)
            out[k] = t
        if self.break_once:
            self.break_once = False
        return out


def test_translator_cache_overrides_glossary(tmp_path, cfg):
    (tmp_path / "sozluk.csv").write_text("ingilizce,turkce,not\nStamina,Dayanıklılık,\n", encoding="utf-8")
    (tmp_path / "elle.csv").write_text("orijinal,ceviri\nQuit,Çıkış\n# yorum, satırı\n", encoding="utf-8")
    llm = FakeLLM()
    t = Translator(cfg, tmp_path, llm)
    out = t.translate_many(["New Game", "Quit", "Low Stamina", "New Game", "123"])
    assert out == ["TR:New Game", "Çıkış", "TR:Low Stamina", "TR:New Game", "123"]
    assert len(llm.calls) == 1
    assert llm.calls[0][1] == ["Stamina"]          # sadece geçen terim gönderildi
    assert "# yorum" not in t.overrides
    # ikinci sefer tamamen önbellekten
    t.translate_many(["New Game", "Low Stamina"])
    assert len(llm.calls) == 1
    t.close()
    # yeni nesne de diskteki önbelleği görür
    t2 = Translator(cfg, tmp_path, llm)
    assert t2.translate("New Game") == "TR:New Game"
    assert len(llm.calls) == 1


def test_translator_retries_broken_tokens(tmp_path, cfg):
    llm = FakeLLM(break_tokens_once=True)
    t = Translator(cfg, tmp_path, llm)
    out = t.translate_many(["Press {0} to start", "Options"])
    assert out == ["TR:Press {0} to start", "TR:Options"]
    assert len(llm.calls) == 2   # paket + bozulan satır tek başına


def test_translator_failure_modes(tmp_path, cfg):
    t = Translator(cfg, tmp_path, FakeLLM(fail=True))
    assert t.translate("Hello") == "Hello"
    assert t.translate("Hello", keep_failed=False) is None
    with pytest.raises(TranslationError):
        t.translate("Hello", strict=True)
    assert t.cache.count() == 0


def test_translator_preserves_edges_and_batches(tmp_path, cfg):
    cfg["ceviri"]["paket_boyutu"] = 3
    llm = FakeLLM()
    t = Translator(cfg, tmp_path, llm)
    texts = [f"  Item {i} " for i in range(10)]
    out = t.translate_many(texts, workers=3)
    assert out[0] == "  TR:Item 0 "
    assert len(llm.calls) == 4


def test_transliteration_option(tmp_path, cfg):
    cfg["yama"]["turkce_harf_yoksa"] = "donustur"

    class B:
        def translate_batch(self, items, terms, context=None):
            return {k: "Ağır Işık Şövalyesi İçeri" for k in items}

    t = Translator(cfg, tmp_path, B())
    assert t.translate("Heavy light knight inside") == "Agir Isik Sovalyesi Iceri"


def test_prompt_contains_glossary_and_context():
    from oyunceviri.translate.glossary import Term
    p = build_user_prompt({"1": "Hi"}, [Term("Arthur", "Arthur")], ["Previous line"])
    assert "Arthur => (keep as is" in p
    assert "> Previous line" in p
    assert json.loads(p.split("Items to translate:\n", 1)[1]) == {"1": "Hi"}


def test_overrides_semicolon_csv(tmp_path):
    f = tmp_path / "elle.csv"
    f.write_text("orijinal;ceviri\nSave;Kaydet\n", encoding="utf-8-sig")
    assert load_overrides(f) == {"Save": "Kaydet"}


def test_truncated_reply_is_split_not_retried_one_by_one(tmp_path, cfg):
    """Model uzun pakette cevabı yarıda keserse 100 ayrı istek değil, bölünmüş paketler gider."""
    class Truncating:
        supports_effort = True

        def __init__(self):
            self.calls, self.efforts = 0, []

        def translate_batch(self, items, terms, context=None, effort=None):
            self.calls += 1
            self.efforts.append(effort)
            keys = list(items)
            keep = keys if len(keys) <= 30 else keys[:len(keys) // 3]   # uzun cevap kesiliyor
            return {k: "TR:" + items[k] for k in keep}

    cfg["ceviri"]["toplu_paket_boyutu"] = 120
    b = Truncating()
    t = Translator(cfg, tmp_path, b)
    texts = [f"Item number {i}" for i in range(120)]
    out = t.translate_many(texts, bulk=True)
    assert out == ["TR:" + x for x in texts]
    assert b.calls <= 8
    assert set(b.efforts) == {"none"}


def test_letters_numbers_keys_are_not_sent():
    from oyunceviri.translate.protect import needs_translation as n
    for t in ["A", "E", "[Q]", "x22", "F12", "A1", "4K", "LMB", "ESC", "CTRL+S", "Ctrl + Shift + S", "12", "hagi.exe"]:
        assert not n(t), t
    for t in ["Go", "OK", "Exit", "Start Game", "Press E", "Level 5", "x2 Speed", "SAGLIK VE TEMIZLIK"]:
        assert n(t), t


def test_live_mode_splits_parallel_and_disables_thinking(tmp_path):
    import threading
    import time as _t
    from oyunceviri.config import DEFAULTS
    import copy
    from oyunceviri.translate import Translator

    class B:
        supports_effort = True

        def __init__(self):
            self.calls, self.lock, self.active, self.peak = [], threading.Lock(), 0, 0

        def translate_batch(self, items, terms, context=None, effort=None):
            with self.lock:
                self.calls.append((len(items), effort))
                self.active += 1
                self.peak = max(self.peak, self.active)
            _t.sleep(0.05)
            with self.lock:
                self.active -= 1
            return {k: "TR " + v for k, v in items.items()}

    cfg = copy.deepcopy(DEFAULTS)
    b = B()
    tr = Translator(cfg, tmp_path, backend=b)
    out = tr.translate_many([f"Item number {i}" for i in range(40)], live=True)
    assert all(o.startswith("TR ") for o in out)
    assert [n for n, _ in b.calls] == [10, 10, 10, 10] and all(e == "none" for _, e in b.calls)
    assert b.peak >= 2
    b.calls.clear()
    tr.translate_many(["Another plain sentence"])
    assert b.calls == [(1, None)]
