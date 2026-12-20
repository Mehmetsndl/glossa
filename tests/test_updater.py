import hashlib

import pytest

from oyunceviri import updater


class Resp:
    def __init__(self, status=200, data=None, body=b"", text=""):
        self.status_code, self._data, self.body, self.text = status, data, body, text
        self.ok = status < 400
        self.headers = {"content-length": str(len(body))}

    def json(self):
        return self._data

    def raise_for_status(self):
        if not self.ok:
            raise updater.requests.HTTPError(str(self.status_code))

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Sess:
    def __init__(self, routes):
        self.routes = routes

    def get(self, url, **kw):
        return self.routes[url]


def test_versions():
    assert updater.is_newer("v0.3.0", "0.2.0")
    assert updater.is_newer("0.10.0", "0.9.9")
    assert not updater.is_newer("0.3.0", "0.3.0")
    assert updater.is_newer("0.3.0", "0.3.0-beta.1")
    assert not updater.is_newer("0.3.0-beta.1", "0.3.0")
    assert updater.is_newer("1.0", "0.9.12")


def _release(digest=""):
    asset = {"name": "Glossa-Setup-0.4.0.exe", "browser_download_url": "https://x/setup.exe", "size": 5}
    if digest:
        asset["digest"] = digest
    return {"tag_name": "v0.4.0", "body": "## Yenilikler", "html_url": "https://x/rel",
            "assets": [asset, {"name": "SHA256SUMS.txt", "browser_download_url": "https://x/sums"}]}


def test_latest_reads_asset_and_checksum():
    body = b"12345"
    sha = hashlib.sha256(body).hexdigest()
    s = Sess({f"{updater.API}/repos/a/b/releases/latest": Resp(data=_release()),
              "https://x/sums": Resp(text=f"{sha}  Glossa-Setup-0.4.0.exe\n")})
    rel = updater.latest("a/b", session=s)
    assert rel.version == "0.4.0" and rel.asset_size == 5 and rel.sha256 == sha
    s2 = Sess({f"{updater.API}/repos/a/b/releases/latest": Resp(data=_release("sha256:" + "ab" * 32))})
    assert updater.latest("a/b", session=s2).sha256 == "ab" * 32


def test_download_verifies(tmp_path):
    body = b"12345"
    rel = updater.Release("0.4.0", "v0.4.0", "", "", "Glossa-Setup-0.4.0.exe", "https://x/setup.exe", 5,
                          hashlib.sha256(body).hexdigest())
    seen = []
    p = updater.download(rel, tmp_path, progress=lambda a, b: seen.append(a),
                         session=Sess({"https://x/setup.exe": Resp(body=body)}))
    assert p.read_bytes() == body and seen[-1] == 5
    rel.sha256 = "0" * 64
    with pytest.raises(updater.UpdateError):
        updater.download(rel, tmp_path / "b", session=Sess({"https://x/setup.exe": Resp(body=body)}))
    assert not list((tmp_path / "b").glob("*.exe"))


def test_no_release_message():
    s = Sess({f"{updater.API}/repos/a/b/releases/latest": Resp(status=404)})
    with pytest.raises(updater.UpdateError, match="Henüz"):
        updater.latest("a/b", session=s)
