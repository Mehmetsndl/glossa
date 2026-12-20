"""OpenAI uyumlu motorun gerçek HTTP akışı (sahte sunucuyla)."""

import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from oyunceviri.config import DEFAULTS
from oyunceviri.translate.backends import DeepL, make_backend

CALLS = []


class MockLLM(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, data: bytes):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS.append(body)
        if "reasoning_effort" in body:   # bu parametreyi desteklemeyen bir model gibi davran
            return self._send(400, b'{"error":{"message":"Unrecognized request argument: reasoning_effort"}}')
        items = json.loads(body["messages"][1]["content"].split("Items to translate:\n", 1)[1])
        table = {"New Game": "Yeni Oyun", "Press ⟦0⟧ to continue": "Devam etmek için ⟦0⟧ tuşuna bas"}
        out = {k: table.get(v, "TR " + v) for k, v in items.items()}
        content = "```json\n" + json.dumps({"t": out}, ensure_ascii=False) + "\n```"
        self._send(200, json.dumps({"choices": [{"message": {"content": content}}]}).encode())


def test_openai_compatible_roundtrip_and_param_fallback():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockLLM)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cfg = copy.deepcopy(DEFAULTS)
        cfg["openai"].update(base_url=f"http://127.0.0.1:{srv.server_port}/v1", api_key="k", model="m")
        b = make_backend(cfg)
        r = b.translate_batch({"1": "New Game", "2": "Press ⟦0⟧ to continue"}, [], ["önceki satır"])
        assert r == {"1": "Yeni Oyun", "2": "Devam etmek için ⟦0⟧ tuşuna bas"}
        assert "reasoning_effort" in CALLS[0] and "reasoning_effort" not in CALLS[1]
        assert CALLS[1]["model"] == "m"
    finally:
        srv.shutdown()


def test_deepl_tag_conversion():
    assert DeepL._to_xml("Give ⟦0⟧ <b> & ⟦1⟧") == 'Give <x i="0"/> &lt;b&gt; &amp; <x i="1"/>'
    assert DeepL._from_xml('<x i="1"/> ver &amp; <x i="0"></x>') == "⟦1⟧ ver & ⟦0⟧"
