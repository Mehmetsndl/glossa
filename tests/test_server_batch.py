import base64
import threading
import time

import requests

from oyunceviri.modes.server import run_server
from oyunceviri.modes.unity_hook import xunity_settings


class FakeTr:
    def __init__(self):
        self.stats = {"onbellek": 0}
        self.calls = []

    def translate_many(self, texts, strict=False, keep_failed=True, **kw):
        self.calls.append(list(texts))
        return [None if t == "KÖTÜ" else "TR:" + t for t in texts]

    def translate(self, text, strict=False, keep_failed=True):
        return None if text == "KÖTÜ" else "TR:" + text


def _post(port, texts):
    body = "from=en\nto=tr\n" + "".join(base64.b64encode(t.encode()).decode() + "\n" for t in texts)
    s = requests.Session()
    s.trust_env = False
    return s.post(f"http://127.0.0.1:{port}/toplu", data=body.encode(), timeout=10)


def test_batch_endpoint_roundtrip():
    tr, stop = FakeTr(), threading.Event()
    threading.Thread(target=run_server, args=(tr, 8793, lambda *_: None, stop), daemon=True).start()
    time.sleep(0.5)
    try:
        texts = ["Play", "Ayarlar ✓", "Line 1\nLine 2", "x=1"]
        r = _post(8793, texts)
        assert r.status_code == 200
        out = [base64.b64decode(x).decode() for x in r.text.splitlines()]
        assert out == ["TR:" + t for t in texts]
        assert tr.calls == [texts]                      # tek çağrıda hepsi
        r = _post(8793, ["Play", "KÖTÜ"])               # tek kötü satır paketi düşürmez
        assert r.status_code == 200
        assert [base64.b64decode(x).decode() for x in r.text.splitlines()] == ["TR:Play", "KÖTÜ"]
        assert _post(8793, ["KÖTÜ"]).status_code == 500
    finally:
        stop.set()


def test_settings_use_batch_plugin_with_fallback():
    cfg = {"ceviri": {"hedef_dil": "tr", "kaynak_dil": "en"}, "unity": {}, "sunucu": {"port": 5005}}
    s = xunity_settings(cfg)
    assert s["Service"] == {"Endpoint": "GlossaTranslate", "FallbackEndpoint": "CustomTranslate"}
    assert s["Glossa"]["Url"] == "http://127.0.0.1:5005/toplu"
    assert int(s["Glossa"]["MaxTranslationsPerRequest"]) >= 20


def test_existing_ini_value_is_updated(tmp_path):
    from oyunceviri.modes.unity_hook import update_ini
    ini = tmp_path / "AutoTranslatorConfig.ini"
    ini.write_text("[Glossa]\nMaxConcurrency=2\nUrl=x\n\n[Service]\nEndpoint=CustomTranslate\n", encoding="utf-8")
    update_ini(ini, {"Glossa": {"MaxConcurrency": "1"}, "Service": {"Endpoint": "GlossaTranslate"}})
    t = ini.read_text(encoding="utf-8")
    assert "MaxConcurrency=1" in t and "MaxConcurrency=2" not in t and "Endpoint=GlossaTranslate" in t


def test_configure_reports_restart_only_when_settings_change(tmp_path):
    from oyunceviri.modes import unity_hook
    cfg = {"ceviri": {"hedef_dil": "tr", "kaynak_dil": "en"}, "unity": {}, "sunucu": {"port": 5005}}
    (tmp_path / "BepInEx" / "config").mkdir(parents=True)
    assert unity_hook.configure(tmp_path, cfg) is True        # ilk yazım: değişti
    assert unity_hook.configure(tmp_path, cfg) is False       # aynı ayar: oyunu yeniden açmaya gerek yok
    cfg["sunucu"]["port"] = 5006
    assert unity_hook.configure(tmp_path, cfg) is True
