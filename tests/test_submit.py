import base64
import json

import pytest

from oyunceviri.community.pack import Pack
from oyunceviri.community.registry import Registry, RegistryError


class R:
    def __init__(self, status, data):
        self.status_code, self._d = status, data
        self.ok = status < 400
        self.content = json.dumps(data).encode()

    def json(self):
        return self._d


class S:
    def __init__(self, cfg=None, reply=(200, {"adres": "https://github.com/x/pull/3"})):
        self.cfg, self.reply, self.sent = cfg, reply, None

    def get(self, url, timeout=None, **kw):
        if "/contents/" in url:          # API okuması: test sunucusu yok, raw'a düşer
            return R(404, {})
        assert url.endswith("/sahip/kutuphane/main/ayar.json")
        return R(200, self.cfg) if self.cfg is not None else R(404, {})

    def post(self, url, data=None, headers=None, timeout=None):
        self.sent = (url, data, headers)
        return R(*self.reply)


def _pack():
    return Pack(game="Şeytan Kapısı", entries={"0123456789abcdef": "Oyna"}, appid="10", author="anonim")


def test_submit_sends_pack_and_info():
    s = S({"gonderim_adresi": "https://g.workers.dev/"})
    reg = Registry("sahip/kutuphane", session=s)
    assert reg.publish_any(_pack()) == "https://github.com/x/pull/3"
    url, body, headers = s.sent
    assert url == "https://g.workers.dev/gonder"
    assert base64.b64decode(body)[:2] == b"\x1f\x8b"
    info = json.loads(base64.b64decode(headers["X-Glossa-Bilgi"]))
    assert info["game"] == "Şeytan Kapısı" and info["appid"] == "10" and "translations" not in info


def test_submit_not_configured_and_errors():
    with pytest.raises(RegistryError, match="henüz açılmadı"):
        Registry("sahip/kutuphane", session=S()).submit(_pack())
    s = S({"gonderim_adresi": "https://g"}, reply=(429, {"hata": "sınır"}))
    with pytest.raises(RegistryError, match="sınır"):
        Registry("sahip/kutuphane", session=s).submit(_pack())
