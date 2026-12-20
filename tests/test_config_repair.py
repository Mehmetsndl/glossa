"""Elle bozulmuş ayarlar.toml dosyalarının otomatik onarımı."""

from pathlib import Path

import pytest

from oyunceviri.config import ConfigError, load_config, repair_toml, set_config_value

BASE = (Path(__file__).resolve().parent.parent / "ayarlar.ornek.toml").read_text(encoding="utf-8")


def _with(old: str, new: str) -> str:
    assert old in BASE
    return BASE.replace(old, new, 1)


@pytest.mark.parametrize("bad_api,bad_model", [
    ('api_key = AIzaSyABC123-xyz_456', 'model = gemini-2.5-flash'),               # tırnaksız
    ('api_key = “AIzaSyABC123-xyz_456”', 'model = "gemini-2.5-flash"'),           # akıllı tırnak
    ('api_key = "AIzaSyABC123-xyz_456', 'model = "gemini-2.5-flash"   # yorum'),  # kapanmayan tırnak
    ("api_key = 'AIzaSyABC123-xyz_456'", "model = gemini-2.5-flash  # yeni model"),
    ('api_key = AIzaSyABC123-xyz_456   # anahtarım', 'model="gemini-2.5-flash"'),
])
def test_repairs_common_mistakes(tmp_path, bad_api, bad_model):
    text = _with('api_key = ""\nmodel = "gemini-flash-latest"', f"{bad_api}\n{bad_model}")
    p = tmp_path / "ayarlar.toml"
    p.write_text(text, encoding="utf-8")
    msgs = []
    cfg = load_config(p, log=msgs.append)
    assert cfg["openai"]["api_key"] == "AIzaSyABC123-xyz_456"
    assert cfg["openai"]["model"] == "gemini-2.5-flash"
    assert cfg["deepl"]["api_key"] == ""            # diğer ayarlar bozulmadı
    assert cfg["ocr"]["kisayol_menu"] == "<f10>"
    # sadece gerçekten bozuk olan dosya yeniden yazılır
    if (tmp_path / "ayarlar.toml.bozuk").exists():
        assert msgs and "düzeltildi" in msgs[0]
        assert load_config(p) == cfg               # onarılmış dosya artık temiz


def test_windows_path_and_empty_value(tmp_path):
    p = tmp_path / "ayarlar.toml"
    p.write_text(BASE.replace('aes_anahtari = ""', 'aes_anahtari = "C:\\Oyunlar\\key"')
                 .replace("zaman_asimi = 90", "zaman_asimi = 90\ntemperature ="), encoding="utf-8")
    cfg = load_config(p, log=lambda *_: None)
    assert cfg["yama"]["aes_anahtari"] == "C:\\Oyunlar\\key"


def test_bom_and_notepad_ansi(tmp_path):
    p = tmp_path / "ayarlar.toml"
    p.write_bytes(b"\xef\xbb\xbf" + _with('api_key = ""', 'api_key = "abc"').encode("utf-8"))
    assert load_config(p)["openai"]["api_key"] == "abc"
    p.write_bytes(_with('hitap = "sen"', 'hitap = "siz"').encode("cp1254"))
    assert load_config(p)["ceviri"]["hitap"] == "siz"


def test_unfixable_gives_turkish_message(tmp_path):
    p = tmp_path / "ayarlar.toml"
    p.write_text("[openai\napi_key = \"x\"\n", encoding="utf-8")
    with pytest.raises(ConfigError) as e:
        load_config(p)
    assert "tırnak içinde" in str(e.value)


def test_clean_file_not_touched(tmp_path):
    p = tmp_path / "ayarlar.toml"
    p.write_text(BASE, encoding="utf-8")
    assert repair_toml(BASE) is None
    load_config(p)
    assert not (tmp_path / "ayarlar.toml.bozuk").exists()


def test_set_config_value_keeps_comment(tmp_path):
    p = tmp_path / "ayarlar.toml"
    p.write_text(BASE, encoding="utf-8")
    set_config_value("openai", "api_key", 'AIza"x', p)
    assert load_config(p)["openai"]["api_key"] == 'AIza"x'
    set_config_value("openai", "api_key", "AIzaNEW", p)
    cfg = load_config(p)
    assert cfg["openai"]["api_key"] == "AIzaNEW"
    assert cfg["deepl"]["api_key"] == ""
