"""Çeviri paketleri ve topluluk kütüphanesi (sahte GitHub ile uçtan uca)."""

import base64
import importlib.util
import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from oyunceviri.community import pack as P
from oyunceviri.community.registry import Registry, RegistryError
from oyunceviri.translate.translator import Translator

ROOT = Path(__file__).resolve().parent.parent


class LLM:
    def __init__(self):
        self.calls = 0

    def translate_batch(self, items, terms, context=None):
        self.calls += 1
        return {k: "TR " + v for k, v in items.items()}


def make_profile(tmp_path, cfg) -> Path:
    prof = tmp_path / "ben"
    t = Translator(cfg, prof, LLM())
    t.translate_many(["New Game", "Press {0} to continue", "Wolf attacked you"])
    t.close()
    (prof / "elle.csv").write_text("orijinal,ceviri\nNew Game,Yeni Oyun\n", encoding="utf-8")
    (prof / "sozluk.csv").write_text("ingilizce,turkce,not\nArthur,Arthur,isim\n", encoding="utf-8")
    return prof


def test_pack_has_no_original_text_and_roundtrips(tmp_path, cfg):
    prof = make_profile(tmp_path, cfg)
    pk = P.build(prof, "Hollow Path", author="mehmet", appid="123")
    raw = pk.to_bytes()
    import gzip
    text = gzip.decompress(raw).decode()
    data = json.loads(text)
    assert all(len(k) == 16 for k in data["translations"])          # anahtarlar sadece parmak izi
    assert "New Game" not in text                                      # orijinal metin yok
    assert "Yeni Oyun" in text
    back = P.Pack.from_bytes(raw)
    assert back.meta()["entries"] == 3 and back.reviewed == 1 and back.id == pk.id


def test_friend_installs_pack_and_saves_tokens(tmp_path, cfg):
    prof = make_profile(tmp_path, cfg)
    f = P.build(prof, "Hollow Path").save(tmp_path / "Hollow Path")
    assert f.name == "Hollow Path.glossa"
    friend = tmp_path / "arkadas"
    P.install(P.Pack.from_bytes(f.read_bytes()), friend)
    llm = LLM()
    t = Translator(cfg, friend, llm)
    # OCR biraz farklı okusa da (büyük/küçük harf, noktalama) eşleşir; motor çağrılmaz
    out = t.translate_many(["new game", "Press {0} to continue", "WOLF ATTACKED YOU!"])
    assert out == ["Yeni Oyun", "TR Press {0} to continue", "TR Wolf attacked you"]
    assert llm.calls == 0 and t.stats["topluluk"] == 3
    assert "Arthur" in (friend / "sozluk.csv").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("bad", [
    {"format": 1, "game": "X", "translations": {"Wolf attacked you": "Kurt"}},   # orijinal metin anahtar olmuş
    {"format": 2, "game": "X", "translations": {"0123456789abcdef": "a"}},
    {"format": 1, "game": "", "translations": {"0123456789abcdef": "a"}},
])
def test_invalid_packs_rejected(bad):
    import gzip
    with pytest.raises(P.PackError):
        P.Pack.from_bytes(gzip.compress(json.dumps(bad).encode()))


# ---------------------------------------------------------------- sahte GitHub

class FakeGitHub:
    def __init__(self, repo_dir: Path):
        self.repo_dir = repo_dir        # yukarı akış deposunun "main" dalı (raw buradan okunur)
        self.fork_files: dict[str, bytes] = {}
        self.prs = []
        self.refs = set()


def make_server(gh: FakeGitHub):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj=None, raw=None):
            data = raw if raw is not None else json.dumps(obj or {}).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            p = self.path
            if p.startswith("/raw/sahip/topluluk/main/"):
                f = gh.repo_dir / p.split("/main/", 1)[1]
                return self._send(200, raw=f.read_bytes()) if f.exists() else self._send(404)
            if self.headers.get("Authorization") != "Bearer gizli":
                return self._send(401)
            if p == "/api/user":
                return self._send(200, {"login": "ayse"})
            if p.endswith("/git/ref/heads/main"):
                return self._send(200, {"object": {"sha": "abc"}})
            return self._send(404)

        def do_POST(self):
            body = self._body()
            if self.path == "/api/repos/sahip/topluluk/forks":
                return self._send(202, {"full_name": "ayse/topluluk"})
            if self.path == "/api/repos/ayse/topluluk/git/refs":
                gh.refs.add(body["ref"])
                return self._send(201, {})
            if self.path == "/api/repos/sahip/topluluk/pulls":
                gh.prs.append(body)
                return self._send(201, {"html_url": "https://github.com/sahip/topluluk/pull/1"})
            return self._send(404)

        def do_PUT(self):
            body = self._body()
            path = self.path.split("/contents/", 1)[1]
            gh.fork_files[path] = base64.b64decode(body["content"])
            return self._send(201, {})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_publish_review_and_download(tmp_path, cfg, monkeypatch):
    repo = tmp_path / "depo"
    shutil.copytree(ROOT / "topluluk_deposu", repo)
    gh = FakeGitHub(repo)
    srv = make_server(gh)
    base = f"http://127.0.0.1:{srv.server_port}"
    import oyunceviri.community.registry as R
    monkeypatch.setattr(R, "PROFILES_DIR", tmp_path / "profiller")
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    try:
        prof = make_profile(tmp_path, cfg)
        pk = P.build(prof, "Hollow Path", author="ayse", appid="123")
        reg = Registry("sahip/topluluk", token="gizli", api=base + "/api", raw=base + "/raw")
        url = reg.publish(pk, log=lambda *_: None)
        assert url.endswith("/pull/1")
        pr = gh.prs[0]
        assert pr["head"].startswith("ayse:paket-hollow_path-") and "3" in pr["body"]
        (path, data), = gh.fork_files.items()
        assert path == f"packs/hollow_path/{pk.id}.glossa"

        # depo sahibi onayladı: dosya ana dala geçer, Action index.json üretir
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_bytes(data)
        spec = importlib.util.spec_from_file_location("bi", repo / "scripts" / "build_index.py")
        bi = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bi)
        monkeypatch.setattr(bi.sys, "argv", ["x"])
        assert bi.main() == 0

        # başka bir oyuncu listeyi görür ve indirir
        reader = Registry("sahip/topluluk", api=base + "/api", raw=base + "/raw")
        items = reader.index()
        assert [(i.game, i.entries, i.author, i.appid) for i in items] == [("Hollow Path", 3, "ayse", "123")]
        got = reader.download(items[0])
        assert got.entries == pk.entries
        with pytest.raises(RegistryError):
            reader.publish(pk)                     # anahtar yokken yayınlanamaz
    finally:
        srv.shutdown()


def test_index_builder_rejects_bad_pack(tmp_path, monkeypatch):
    import gzip
    repo = tmp_path / "depo"
    shutil.copytree(ROOT / "topluluk_deposu", repo)
    bad = repo / "packs" / "x" / "kotu.ocpaket"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(gzip.compress(json.dumps({"format": 1, "game": "X",
                                              "translations": {"Hello world": "Merhaba"}}).encode()))
    spec = importlib.util.spec_from_file_location("bi2", repo / "scripts" / "build_index.py")
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    monkeypatch.setattr(bi.sys, "argv", ["x", "--kontrol"])
    assert bi.main() == 1


def test_steam_appid(tmp_path):
    from oyunceviri.community.steam import find_appid
    sa = tmp_path / "SteamLibrary" / "steamapps"
    (sa / "common" / "Hollow Path" / "bin").mkdir(parents=True)
    (sa / "appmanifest_1234560.acf").write_text('"AppState"\n{\n\t"appid"\t\t"1234560"\n\t"installdir"\t\t"Hollow Path"\n}\n')
    (sa / "appmanifest_99.acf").write_text('"AppState"\n{\n\t"appid"\t\t"99"\n\t"installdir"\t\t"Other"\n}\n')
    assert find_appid(sa / "common" / "Hollow Path") == "1234560"
    assert find_appid(sa / "common" / "Hollow Path" / "bin") == "1234560"
    assert find_appid(tmp_path) == ""


def test_epic_and_folder_names_match_steam_carefully(tmp_path):
    from oyunceviri.community import steam
    gd = tmp_path / "Epic Games" / "HellLetLoose"
    gd.mkdir(parents=True)
    man = [{"DisplayName": "Hell Let Loose", "InstallLocation": str(gd) + "\\\\"}]
    assert steam.display_name(gd, man) == "Hell Let Loose"
    assert steam.display_name(gd, []) == "Hell Let Loose"           # klasör adından
    other = tmp_path / "Control_Ultimate-Edition"
    other.mkdir()
    assert steam.display_name(other, []) == "Control Ultimate Edition"
    items = [{"appid": "1", "name": "Hell Let Loose - Soundtrack"}, {"appid": "686810", "name": "Hell Let Loose"}]
    assert steam.best_match("Hell Let Loose", items) == "686810"
    assert steam.best_match("Control Ultimate Edition", [{"appid": "870780", "name": "Control Ultimate Edition"}]) == "870780"
    assert steam.best_match("Fortnite", [{"appid": "9", "name": "Fort Defense"}]) == ""   # emin değilse kapak koyma


def test_find_appid_uses_saved_match_without_network(tmp_path, monkeypatch):
    from oyunceviri.community import steam
    monkeypatch.setattr(steam, "_match", {str(tmp_path / "x").lower(): "123"})
    calls = []
    monkeypatch.setattr(steam, "_lookup_later", lambda p: calls.append(p))
    assert steam.find_appid(tmp_path / "x") == "123" and not calls
    assert steam.find_appid(tmp_path / "y") == "" and calls == [tmp_path / "y"]
