from oyunceviri.detect import detect
from oyunceviri.modes.formats import format_for

KV = '''"lang"
{
"Language" "English"
"Tokens"
{
// bölüm adları
"HL2_Chapter1_Title"\t"POINT INSERTION"
"[english]HL2_Chapter1_Title"\t"POINT INSERTION"
"Hint_Use"\t"Press \\"%use%\\" to open\\nthe door."
"Console_Only"\t"Console text" [$X360]
"Num"\t"42"
}
}
'''


def test_source_resource_roundtrip_utf16(tmp_path):
    data = b"\xff\xfe" + KV.encode("utf-16-le")
    fmt = format_for("acik/hl2/resource/hl2_english.txt")
    got = dict(fmt.extract(data))
    assert got == {"HL2_Chapter1_Title": "POINT INSERTION", "Hint_Use": 'Press "%use%" to open\nthe door.',
                   "Console_Only": "Console text"}
    out = fmt.apply(data, {"HL2_Chapter1_Title": "SIZMA NOKTASI", "Hint_Use": 'Kapıyı açmak için "%use%"\nbas.'})
    assert out.startswith(b"\xff\xfe")
    text = out[2:].decode("utf-16-le")
    assert '"HL2_Chapter1_Title"\t"SIZMA NOKTASI"' in text
    assert '"[english]HL2_Chapter1_Title"\t"POINT INSERTION"' in text
    assert '"Hint_Use"\t"Kapıyı açmak için \\"%use%\\"\\nbas."' in text
    assert dict(fmt.extract(out))["Hint_Use"] == 'Kapıyı açmak için "%use%"\nbas.'
    assert "closecaption" not in str(format_for("acik/hl2/resource/closecaption_english.txt"))


def test_detect_source_game(tmp_path):
    root = tmp_path / "Half-Life 2"
    (root / "hl2" / "resource").mkdir(parents=True)
    (root / "bin").mkdir()
    (root / "hl2" / "resource" / "hl2_english.txt").write_bytes(b"\xff\xfe" + KV.encode("utf-16-le"))
    (root / "hl2" / "resource" / "closecaption_english.txt").write_text("x")
    info = detect(root)
    assert info.engine == "source" and info.recommended_mode() == "dosya"
    assert [p.name for p in info.text_files] == ["hl2_english.txt"]
