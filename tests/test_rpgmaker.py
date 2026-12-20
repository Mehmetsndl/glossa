import json

from oyunceviri.detect import detect
from oyunceviri.modes.formats import format_for
from oyunceviri.modes.rpgmaker import split_lines

MAP = {
    "displayName": "Old Forest",
    "events": [None, {"pages": [{"list": [
        {"code": 101, "parameters": ["Actor1", 0, 0, 2, "Harold"]},
        {"code": 401, "parameters": ["\\C[2]Harold\\C[0]: I told you not to"]},
        {"code": 401, "parameters": ["come here alone. Go back."]},
        {"code": 102, "parameters": [["Yes", "No"], 1, 0, 2, 0]},
        {"code": 402, "parameters": [0, "Yes"]},
        {"code": 401, "parameters": ["Good."]},
        {"code": 402, "parameters": [1, "No"]},
        {"code": 355, "parameters": ["$gameVariables.setValue(1, 'x');"]},
        {"code": 0, "parameters": []},
    ]}]}],
}
SYSTEM = {"gameTitle": "My Quest", "currencyUnit": "G", "elements": ["", "Physical", "Fire"],
          "terms": {"basic": ["Level", "Lv"], "commands": ["Fight", "Escape", None], "params": ["Max HP"],
                    "messages": {"actionFailure": "There was no effect on %1!"}}}
ITEMS = [None, {"id": 1, "name": "Potion", "description": "Restores 500 HP.", "note": "<tag:1>"}]


def _game(tmp_path):
    root = tmp_path / "Quest"
    (root / "www" / "data").mkdir(parents=True)
    (root / "www" / "js").mkdir()
    (root / "Game.exe").write_bytes(b"MZ")
    d = root / "www" / "data"
    (d / "Map001.json").write_text(json.dumps(MAP), encoding="utf-8")
    (d / "System.json").write_text(json.dumps(SYSTEM), encoding="utf-8")
    (d / "Items.json").write_text(json.dumps(ITEMS), encoding="utf-8")
    (d / "MapInfos.json").write_text("[]", encoding="utf-8")
    return root


def test_detects_rpgmaker_and_lists_data_files(tmp_path):
    info = detect(_game(tmp_path))
    assert info.engine == "rpgmaker"
    assert sorted(f.name for f in info.text_files) == ["Items.json", "Map001.json", "System.json"]
    assert info.available_modes()["dosya"] == "" and info.recommended_mode() == "dosya"


def test_extract_and_apply_map(tmp_path):
    f = _game(tmp_path) / "www" / "data" / "Map001.json"
    fmt = format_for("acik/www/data/Map001.json")
    entries = dict(fmt.extract(f.read_bytes()))
    box = [k for k in entries if k.startswith("kutu:")]
    assert entries[box[0]] == "\\C[2]Harold\\C[0]: I told you not to\ncome here alone. Go back."
    assert "Harold" in entries.values() and "Yes" in entries.values() and "Old Forest" in entries.values()
    assert not any("$gameVariables" in v for v in entries.values())
    tr = {k: {"Yes": "Evet", "No": "Hayır", "Good.": "Güzel.", "Harold": "Harold", "Old Forest": "Yaşlı Orman"}.get(v)
          for k, v in entries.items()}
    tr[box[0]] = "\\C[2]Harold\\C[0]: Buraya yalnız gelmemeni söylemiştim.\nGeri dön."
    out = json.loads(fmt.apply(f.read_bytes(), tr))
    cmds = out["events"][1]["pages"][0]["list"]
    assert cmds[1]["parameters"][0].startswith("\\C[2]Harold\\C[0]: Buraya")
    assert cmds[2]["parameters"][0] == "Geri dön."
    assert cmds[3]["parameters"][0] == ["Evet", "Hayır"]
    assert cmds[4]["parameters"][1] == "Evet" and cmds[6]["parameters"][1] == "Hayır"   # dallar eşleşir
    assert cmds[7]["parameters"][0] == "$gameVariables.setValue(1, 'x');"
    assert out["displayName"] == "Yaşlı Orman"


def test_system_and_database(tmp_path):
    d = _game(tmp_path) / "www" / "data"
    sysv = dict(format_for("data/System.json").extract((d / "System.json").read_bytes()))
    assert {"My Quest", "Physical", "Fire", "Level", "Fight", "Escape", "Max HP", "There was no effect on %1!"} <= set(sysv.values())
    items = dict(format_for("data/Items.json").extract((d / "Items.json").read_bytes()))
    assert set(items.values()) == {"Potion", "Restores 500 HP."}
    out = json.loads(format_for("data/Items.json").apply((d / "Items.json").read_bytes(),
                                                          {"/1/name": "İksir", "/1/description": "500 CP yeniler."}))
    assert out[1]["name"] == "İksir" and out[1]["note"] == "<tag:1>"


def test_split_lines_keeps_box_line_count():
    assert split_lines("a\nb", 2) == ["a", "b"]
    lines = split_lines("Bu çok uzun bir cümle ve mesaj kutusuna tek satırda sığmayacak kadar uzun olmalı", 2, 30)
    assert len(lines) == 2 and all(lines)
    assert split_lines("Kısa.", 3) == ["Kısa.", "", ""]
