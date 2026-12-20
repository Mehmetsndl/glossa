"""Kaldırılmış model (404) senaryosu: sihirbaz önerilen modele geçer ve ayarı kaydeder."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from oyunceviri import __main__ as cli
from oyunceviri.config import load_config

GONE = "This model models/gemini-2.5-flash-lite is no longer available to new users. " \
       "Please update your code to use models/gemini-3.5-flash-lite for the latest features and improvements."


class FakeGemini(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"data": [{"id": "models/gemini-3.5-flash-lite"}, {"id": "models/gemini-3.5-flash"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"] not in ("gemini-3.5-flash-lite", "gemini-3.5-flash"):
            return self._send(404, [{"error": {"code": 404, "message": GONE, "status": "NOT_FOUND"}}])
        items = json.loads(body["messages"][1]["content"].split("Items to translate:\n", 1)[1])
        tr = {"New Game": "Yeni Oyun", "Press ⟦0⟧ to continue": "Devam etmek için ⟦0⟧ tuşuna bas"}
        self._send(200, {"choices": [{"message": {"content": json.dumps({"t": {k: tr[v] for k, v in items.items()}})}}]})


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeGemini)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1beta/openai/"
    srv.shutdown()


def test_wizard_switches_to_suggested_model(tmp_path, monkeypatch, server):
    conf = tmp_path / "ayarlar.toml"
    conf.write_text(f'[openai]\nbase_url = "{server}"\napi_key = "k"\nmodel = "gemini-2.5-flash-lite"\n',
                    encoding="utf-8")
    monkeypatch.setattr(cli, "set_config_value",
                        lambda sec, key, val: __import__("oyunceviri.config", fromlist=["x"]).set_config_value(sec, key, val, conf))
    monkeypatch.setattr("builtins.input", lambda *_: "")          # "Bu modele geçilsin mi? (E/h)" -> Enter
    logs = []
    monkeypatch.setattr(cli, "log", lambda m="": logs.append(m))
    cfg = load_config(conf)
    assert cli.test_engine(cfg) is True
    assert load_config(conf)["openai"]["model"] == "gemini-3.5-flash-lite"
    text = "\n".join(logs)
    assert "gemini-2.5-flash-lite' modeli kullanılamıyor" in text
    assert "New Game -> Yeni Oyun" in text
    assert "Traceback" not in text


def test_wizard_lists_models_when_no_suggestion(tmp_path, monkeypatch, server):
    conf = tmp_path / "ayarlar.toml"
    conf.write_text(f'[openai]\nbase_url = "{server}"\napi_key = "k"\nmodel = "yanlis-model"\n', encoding="utf-8")
    import oyunceviri.translate.backends as be
    monkeypatch.setattr(be, "suggested_model", lambda m: "")
    monkeypatch.setattr(cli, "set_config_value", lambda *a: None)
    answers = iter(["1"])                                           # listeden 1. model
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    logs = []
    monkeypatch.setattr(cli, "log", lambda m="": logs.append(m))
    cfg = load_config(conf)
    assert cli.test_engine(cfg) is True
    assert cfg["openai"]["model"] == "gemini-3.5-flash"      # sıralı listede ilk model
    assert any("1. gemini-3.5-flash" in m for m in logs)
