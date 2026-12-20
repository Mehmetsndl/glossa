"""Topluluk kütüphanesi: bir GitHub deposundaki paketleri listeler, indirir ve yeni paket
yayınlar. Sunucu gerekmez.

Depo düzeni (şablon: topluluk_deposu/):
    index.json                      tüm paketlerin bilgisi (GitHub Action ile kendiliğinden güncellenir)
    packs/<oyun-adi>/<id>.glossa    paketler

Yayınlama (hesapsız): paket, kütüphanenin ayar.json dosyasında yazan gönderim sunucusuna
(Cloudflare Worker, kaynak: topluluk_deposu/sunucu/) yollanır; sunucu kütüphanede çekme isteği
açar. Depo sahibi onaylayınca paket herkese görünür. Ayarlarda GitHub anahtarı varsa eski yol
(çatal + çekme isteği kullanıcının kendi hesabıyla) kullanılır.
"""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from ..config import PROFILES_DIR, slugify
from .pack import EXT, Pack, PackError

from ..about import LIBRARY_REPO as DEFAULT_REPO   # Glossa topluluk kütüphanesi
API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"


class RegistryError(Exception):
    pass


@dataclass
class Listing:
    id: str
    game: str
    path: str
    entries: int = 0
    appid: str = ""
    author: str = ""
    notes: str = ""
    created: str = ""
    model: str = ""
    reviewed: int = 0
    engine: str = ""
    size: int = 0

    @classmethod
    def from_dict(cls, d: dict) -> "Listing":
        fields = cls.__dataclass_fields__
        return cls(**{k: d[k] for k in fields if k in d})


class Registry:
    def __init__(self, repo: str, branch: str = "main", token: str = "",
                 api: str = API, raw: str = RAW, session: requests.Session | None = None):
        if not repo or "/" not in repo:
            raise RegistryError("Topluluk deposu ayarlanmamış (Ayarlar > Topluluk).")
        self.repo, self.branch, self.token = repo.strip().strip("/"), branch or "main", token.strip()
        self.api, self.raw = api.rstrip("/"), raw.rstrip("/")
        self.s = session or requests.Session()
        self.cache_dir = PROFILES_DIR / "_topluluk"

    # ---------------------------------------------------------------- okuma
    def _raw(self, path: str) -> bytes:
        url = f"{self.raw}/{self.repo}/{self.branch}/{path.lstrip('/')}"
        try:
            r = self.s.get(url, timeout=30)
        except requests.RequestException as e:
            raise RegistryError(f"Topluluk kütüphanesine ulaşılamadı: {e}") from e
        if r.status_code == 404:
            raise RegistryError(f"Bulunamadı: {path}")
        if not r.ok:
            raise RegistryError(f"Topluluk kütüphanesi hatası ({r.status_code}).")
        return r.content

    def _fresh(self, path: str) -> bytes:
        """GitHub API'den önbelleksiz okur (raw adresi 5 dakikaya kadar eski kalabilir); olmazsa raw'a döner."""
        try:
            r = self.s.get(f"{self.api}/repos/{self.repo}/contents/{path}", params={"ref": self.branch},
                           headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "Glossa"}, timeout=20)
            if r.ok and r.content[:1] in (b"{", b"["):
                return r.content
        except requests.RequestException:
            pass
        return self._raw(path)

    def index(self) -> list[Listing]:
        try:
            data = json.loads(self._fresh("index.json"))
        except ValueError as e:
            raise RegistryError("Topluluk listesi okunamadı.") from e
        items = [Listing.from_dict(p) for p in data.get("packs", []) if isinstance(p, dict) and p.get("id")]
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        (self.cache_dir / "index.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return items

    def cached_index(self) -> list[Listing]:
        try:
            data = json.loads((self.cache_dir / "index.json").read_text(encoding="utf-8"))
            return [Listing.from_dict(p) for p in data.get("packs", [])]
        except (OSError, ValueError):
            return []

    def download(self, item: Listing) -> Pack:
        raw = self._raw(item.path)
        try:
            return Pack.from_bytes(raw)
        except PackError as e:
            raise RegistryError(f"Paket bozuk ya da geçersiz: {e}") from e

    # ---------------------------------------------------------------- yayınlama
    def _gh(self, method: str, path: str, **kw):
        if not self.token:
            raise RegistryError("Yayınlamak için GitHub anahtarı gerekiyor (Ayarlar > Topluluk).")
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        try:
            r = self.s.request(method, f"{self.api}{path}", headers=headers, timeout=60, **kw)
        except requests.RequestException as e:
            raise RegistryError(f"GitHub'a ulaşılamadı: {e}") from e
        if r.status_code == 401:
            raise RegistryError("GitHub anahtarı geçersiz ya da süresi dolmuş.")
        if r.status_code == 403:
            raise RegistryError(f"GitHub izin vermedi: {r.json().get('message', '') if r.content else ''}")
        return r

    def submit_url(self) -> str:
        """Gönderim sunucusunun adresi kütüphanedeki ayar.json'da durur; program güncellemeden değişebilir."""
        try:
            return str(json.loads(self._fresh("ayar.json")).get("gonderim_adresi") or "").strip()
        except (RegistryError, ValueError, AttributeError):
            return ""

    def submit(self, pack: Pack, url: str = "", log=print) -> str:
        """Hesapsız gönderim. Çekme isteği adresini döndürür."""
        url = url or self.submit_url()
        if not url:
            raise RegistryError("Topluluk gönderimi henüz açılmadı. Paketi “Dosya olarak dışa aktar” ile "
                                "paylaşabilirsin.")
        info = {k: v for k, v in pack.meta().items() if k in (
            "id", "game", "appid", "author", "notes", "entries", "reviewed", "model", "engine", "version")}
        log("Paket gönderiliyor...")
        try:
            r = self.s.post(url.rstrip("/") + "/gonder", data=base64.b64encode(pack.to_bytes()), timeout=180,
                            headers={"Content-Type": "text/plain",
                                     "X-Glossa-Bilgi": base64.b64encode(json.dumps(info).encode()).decode(),
                                     "User-Agent": f"Glossa/{pack.version}"})
        except requests.RequestException as e:
            raise RegistryError(f"Gönderim sunucusuna ulaşılamadı: {e}") from e
        try:
            d = r.json()
        except ValueError:
            d = {}
        if r.status_code == 429:
            raise RegistryError(d.get("hata") or "Çok sık gönderim yapıldı; biraz sonra tekrar dene.")
        if not r.ok or not d.get("adres"):
            raise RegistryError(d.get("hata") or f"Gönderilemedi (HTTP {r.status_code}).")
        return d["adres"]

    def publish_any(self, pack: Pack, log=print) -> str:
        return self.publish(pack, log) if self.token else self.submit(pack, log=log)

    def publish(self, pack: Pack, log=print) -> str:
        """Kullanıcının kendi GitHub anahtarıyla çekme isteği açar. PR adresini döndürür."""
        me = self._gh("GET", "/user")
        if not me.ok:
            raise RegistryError(f"GitHub kullanıcısı alınamadı ({me.status_code}).")
        login = me.json()["login"]
        owner, name = self.repo.split("/", 1)
        target = self.repo
        if login.lower() != owner.lower():
            log("Topluluk deposu çatallanıyor...")
            f = self._gh("POST", f"/repos/{self.repo}/forks", json={"default_branch_only": True})
            if f.status_code not in (200, 202):
                raise RegistryError(f"Depo çatallanamadı ({f.status_code}).")
            target = f.json().get("full_name", f"{login}/{name}")
            for _ in range(20):           # çatal hazır olana kadar bekle
                if self._gh("GET", f"/repos/{target}/git/ref/heads/{self.branch}").ok:
                    break
                time.sleep(1.5)
        ref = self._gh("GET", f"/repos/{target}/git/ref/heads/{self.branch}")
        if not ref.ok:
            raise RegistryError("Depo dalı bulunamadı.")
        base_sha = ref.json()["object"]["sha"]
        branch = f"paket-{slugify(pack.game).lower()}-{pack.id}"
        r = self._gh("POST", f"/repos/{target}/git/refs", json={"ref": f"refs/heads/{branch}", "sha": base_sha})
        if r.status_code not in (201, 422):        # 422: dal zaten var
            raise RegistryError(f"Dal oluşturulamadı ({r.status_code}).")
        path = f"packs/{slugify(pack.game).lower()}/{pack.id}{EXT}"
        log("Paket yükleniyor...")
        r = self._gh("PUT", f"/repos/{target}/contents/{path}", json={
            "message": f"{pack.game}: Türkçe çeviri paketi ({len(pack.entries)} satır)",
            "content": base64.b64encode(pack.to_bytes()).decode(), "branch": branch})
        if r.status_code not in (200, 201, 422):
            raise RegistryError(f"Paket yüklenemedi ({r.status_code}): {r.text[:200]}")
        head = f"{login}:{branch}" if target != self.repo else branch
        body = (f"**Oyun:** {pack.game}\n**Satır:** {len(pack.entries)}\n**Elle düzeltilen:** {pack.reviewed}\n"
                f"**Model:** {pack.model or '-'}\n**Steam appid:** {pack.appid or '-'}\n\n{pack.notes}\n\n"
                "_Glossa ile gönderildi. Pakette orijinal oyun metni yoktur, sadece parmak izi + çeviri._")
        pr = self._gh("POST", f"/repos/{self.repo}/pulls", json={
            "title": f"{pack.game} - Türkçe çeviri ({pack.author or login})", "head": head,
            "base": self.branch, "body": body})
        if pr.status_code == 422 and "already exists" in pr.text:
            return f"https://github.com/{self.repo}/pulls"
        if pr.status_code != 201:
            raise RegistryError(f"Çekme isteği açılamadı ({pr.status_code}): {pr.text[:200]}")
        return pr.json()["html_url"]


def from_config(cfg: dict) -> Registry:
    t = cfg.get("topluluk", {})
    return Registry(repo_name(cfg), t.get("dal", "main"), t.get("github_anahtari", ""))


def repo_name(cfg: dict) -> str:
    """Ayarlarda depo boşsa Glossa'nın kendi kütüphanesi kullanılır."""
    return (cfg.get("topluluk", {}).get("depo") or DEFAULT_REPO).strip()


def local_pack_path(item: Listing) -> Path:
    return PROFILES_DIR / "_topluluk" / f"{item.id}{EXT}"
