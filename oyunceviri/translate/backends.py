"""Çeviri motorları.

- openai : OpenAI uyumlu her API (Google Gemini, OpenAI, Ollama, LM Studio, OpenRouter...)
- deepl  : DeepL API (ücretsiz anahtar da olur)
- test   : İnternetsiz deneme; metnin başına [TR] ekler
"""

from __future__ import annotations

import html
import json
import re
import threading
import time
from typing import Protocol

import requests

from .glossary import Term

LANG_NAMES = {
    "en": "English", "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "de": "German",
    "fr": "French", "es": "Spanish", "it": "Italian", "ru": "Russian", "pl": "Polish",
    "pt": "Portuguese", "tr": "Turkish",
}


class TranslationError(Exception):
    pass


class ModelNotFound(TranslationError):
    """Model adı yanlış ya da sağlayıcı modeli kaldırmış. suggested: sağlayıcının önerdiği model."""

    def __init__(self, msg: str, model: str = "", suggested: str = ""):
        super().__init__(msg)
        self.model = model
        self.suggested = suggested


def api_error_message(r: requests.Response) -> str:
    """API'nin hata cevabından okunur mesajı çıkarır (OpenAI ve Gemini biçimleri)."""
    try:
        data = r.json()
    except ValueError:
        return r.text.strip()[:300]
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, dict):
        err = data.get("error", data)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"]).strip()
        if isinstance(err, str):
            return err
    return r.text.strip()[:300]


def suggested_model(message: str) -> str:
    """"...use models/gemini-3.5-flash-lite for..." gibi önerilerden model adını alır."""
    m = re.search(r"\b(?:use|try|switch to|migrate to)\s+(?:the\s+)?(?:models/)?([A-Za-z0-9][\w.\-:]*[A-Za-z0-9])", message)
    return m.group(1) if m else ""


def list_models(cfg: dict) -> list[str]:
    """OpenAI uyumlu sunucudaki modelleri listeler (Gemini, OpenAI, Ollama, OpenRouter...)."""
    o = cfg["openai"]
    base = (o.get("base_url") or "https://api.openai.com/v1/").rstrip("/") + "/"
    headers = {"Authorization": f"Bearer {o['api_key']}"} if o.get("api_key") else {}
    try:
        r = requests.get(base + "models", headers=headers, timeout=30)
        r.raise_for_status()
        items = r.json().get("data", [])
    except (requests.RequestException, ValueError, AttributeError):
        return []
    names = [str(i.get("id", "")).removeprefix("models/") for i in items if isinstance(i, dict)]
    return sorted(n for n in names if n)


class _ThreadSessions:
    """Her iş parçacığına ayrı requests.Session (eşzamanlı çeviri için)."""

    def __init__(self):
        self._local = threading.local()

    @property
    def session(self) -> requests.Session:
        s = getattr(self._local, "s", None)
        if s is None:
            s = self._local.s = requests.Session()
        return s


class Backend(Protocol):
    name: str

    def translate_batch(
        self,
        items: dict[str, str],
        terms: list[Term],
        context: list[str] | None = None,
    ) -> dict[str, str]: ...


# --------------------------------------------------------------------------- yardımcılar

def build_system_prompt(src: str, hitap: str) -> str:
    src_name = LANG_NAMES.get(src, src)
    address = 'informal "sen"' if hitap != "siz" else 'formal "siz"'
    return f"""You are an expert video game localizer. Translate game text from {src_name} into Turkish (Türkçe) the way a professional Turkish localization team would.

Rules:
1. Write natural, fluent Turkish that a Turkish gamer would expect. Do not translate word for word.
2. Markers like ⟦0⟧, ⟦1⟧ stand for variables, formatting tags or line breaks. Keep every marker exactly once and unchanged. You may move a marker to fit Turkish word order.
3. Never attach a Turkish suffix directly to a marker (such as ⟦0⟧'ı or ⟦0⟧'e): the value is unknown, so vowel harmony would break. Rephrase instead, e.g. "Hedef: ⟦0⟧", "⟦0⟧ adlı oyuncu", "⟦0⟧ öğesi".
4. Short UI labels (buttons, menu items, settings) must stay short. Use common Turkish game UI conventions such as "Yeni Oyun", "Devam Et", "Ayarlar", "Kaydet", "Yükle", "Çıkış", "Geri", "Onayla", "İptal".
5. Address the player with the {address} form.
6. Keep character names, place names and brand names as they are unless the glossary says otherwise.
7. When a glossary term appears, use the glossary translation exactly.
8. If an item is already Turkish, or is a code, ID or file name, return it unchanged.
9. Reply with JSON only, in this exact shape: {{"t": {{"<id>": "<Turkish translation>"}}}} with one entry for every input id. No explanations."""


def build_user_prompt(items: dict[str, str], terms: list[Term], context: list[str] | None) -> str:
    parts = []
    if terms:
        lines = []
        for t in terms[:80]:
            target = "(keep as is, do not translate)" if t.keep else t.target
            note = f"  [{t.note}]" if t.note else ""
            lines.append(f"- {t.source} => {target}{note}")
        parts.append("Glossary:\n" + "\n".join(lines))
    if context:
        parts.append(
            "Previous lines of the same scene, for context only (do not translate these):\n"
            + "\n".join(f"> {c}" for c in context)
        )
    parts.append("Items to translate:\n" + json.dumps(items, ensure_ascii=False, indent=0))
    return "\n\n".join(parts)


def parse_json_reply(text: str) -> dict[str, str]:
    """Modelin cevabından JSON'u çıkarır (``` bloklarını ve fazlalıkları temizler)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    start = t.find("{")
    end = t.rfind("}")
    if start < 0 or end <= start:
        raise TranslationError("Modelin cevabında JSON bulunamadı.")
    try:
        data = json.loads(t[start:end + 1])
    except json.JSONDecodeError as e:
        raise TranslationError(f"Modelin cevabı geçerli JSON değil: {e}") from e
    if isinstance(data, dict) and isinstance(data.get("t"), dict):
        data = data["t"]
    if not isinstance(data, dict):
        raise TranslationError("Modelin cevabı beklenen biçimde değil.")
    return {str(k): str(v) for k, v in data.items() if isinstance(v, (str, int, float))}


# --------------------------------------------------------------------------- OpenAI uyumlu

class OpenAICompatible(_ThreadSessions):
    name = "openai"

    def __init__(self, cfg: dict, src: str = "en", hitap: str = "sen"):
        super().__init__()
        o = cfg
        self.base_url = (o.get("base_url") or "https://api.openai.com/v1/").rstrip("/") + "/"
        self.api_key = o.get("api_key") or ""
        self.model = o.get("model") or ""
        self.reasoning_effort = o.get("reasoning_effort") or None
        self.temperature = o.get("temperature")
        self.json_mode = bool(o.get("json_modu"))
        self.timeout = float(o.get("zaman_asimi") or 90)
        self.system_prompt = build_system_prompt(src, hitap)
        if not self.model:
            raise TranslationError("ayarlar.toml içinde [openai] model boş.")

    def _payload(self, user: str) -> dict:
        p: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user},
            ],
        }
        if self.reasoning_effort:
            p["reasoning_effort"] = self.reasoning_effort
        if self.temperature not in (None, ""):
            p["temperature"] = float(self.temperature)
        if self.json_mode:
            p["response_format"] = {"type": "json_object"}
        return p

    def _post(self, payload: dict) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        url = self.base_url + "chat/completions"
        last_err = ""
        for attempt in range(4):
            try:
                r = self.session.post(url, headers=headers, json=payload, timeout=self.timeout)
            except requests.RequestException as e:
                last_err = f"Bağlantı hatası: {e}"
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 400:
                body = r.text.lower()
                # Desteklenmeyen parametreleri kapatıp tekrar dene
                dropped = False
                if "reasoning_effort" in body and payload.get("reasoning_effort") == "none" \
                        and self.reasoning_effort:
                    payload["reasoning_effort"] = self.reasoning_effort   # "none" desteklenmiyorsa ayardakine dön
                    continue
                for key, attr in (("reasoning_effort", "reasoning_effort"),
                                  ("temperature", "temperature"),
                                  ("response_format", "json_mode"),
                                  ("max_tokens", None)):
                    if key in body and key in payload:
                        payload.pop(key)
                        if key == "reasoning_effort":
                            self.effort_unsupported = True     # bu modelde bir daha gönderme
                        if attr:
                            setattr(self, attr, None if attr != "json_mode" else False)
                        dropped = True
                if dropped:
                    continue
                msg = api_error_message(r)
                if "api key" in msg.lower() or "api_key" in msg.lower():
                    raise TranslationError(f"API anahtarı geçersiz: {msg}")
                raise TranslationError(f"API isteği reddetti (400): {msg}")
            if r.status_code in (401, 403):
                raise TranslationError(f"API anahtarı geçersiz ya da yetkisiz ({r.status_code}): {api_error_message(r)}")
            if r.status_code == 404:
                msg = api_error_message(r)
                raise ModelNotFound(
                    f"'{self.model}' modeli kullanılamıyor (404): {msg}",
                    model=self.model, suggested=suggested_model(msg))
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"API meşgul/limit ({r.status_code}): {api_error_message(r)}"
                try:
                    wait = float(r.headers.get("retry-after") or 0)
                except ValueError:
                    wait = 0.0
                wait = wait or 2.0 * (attempt + 1) ** 2
                time.sleep(min(wait, 30))
                continue
            if not r.ok:
                raise TranslationError(f"API hatası ({r.status_code}): {api_error_message(r)}")
            try:
                data = r.json()
                content = data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as e:
                raise TranslationError(f"API cevabı anlaşılamadı: {r.text[:300]}") from e
            if isinstance(content, list):  # bazı sunucular parça listesi döndürür
                content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
            return content or ""
        raise TranslationError(last_err or "API isteği başarısız oldu.")

    supports_effort = True

    def translate_batch(self, items, terms, context=None, effort: str | None = None):
        user = build_user_prompt(items, terms, context)
        payload = self._payload(user)
        if effort and not getattr(self, "effort_unsupported", False):
            if effort in ("none", "off", "kapali"):
                payload["reasoning_effort"] = "none"
            else:
                payload["reasoning_effort"] = effort
        # Uzun paketlerde cevap kesilmesin
        payload.setdefault("max_tokens", min(65000, 400 + sum(len(v) for v in items.values()) * 2))
        return parse_json_reply(self._post(payload))


# --------------------------------------------------------------------------- DeepL

_X_TAG = re.compile(r'<x i="(\d+)"\s*/>|<x i="(\d+)"></x>')


class DeepL(_ThreadSessions):
    name = "deepl"

    def __init__(self, cfg: dict, src: str = "en", hitap: str = "sen"):
        super().__init__()
        self.api_key = cfg.get("api_key") or ""
        if not self.api_key:
            raise TranslationError("ayarlar.toml içinde [deepl] api_key boş.")
        free = self.api_key.endswith(":fx")
        self.url = ("https://api-free.deepl.com" if free else "https://api.deepl.com") + "/v2/translate"
        self.src = src.upper()
        self.formality = cfg.get("formalite") or ("prefer_less" if hitap != "siz" else "prefer_more")

    @staticmethod
    def _to_xml(s: str) -> str:
        s = html.escape(s, quote=False)
        return re.sub(r"⟦(\d+)⟧", r'<x i="\1"/>', s)

    @staticmethod
    def _from_xml(s: str) -> str:
        s = _X_TAG.sub(lambda m: f"⟦{m.group(1) or m.group(2)}⟧", s)
        return html.unescape(s)

    def translate_batch(self, items, terms, context=None):
        ids = list(items)
        body = {
            "text": [self._to_xml(items[i]) for i in ids],
            "source_lang": self.src,
            "target_lang": "TR",
            "tag_handling": "xml",
            "ignore_tags": ["x"],
            "formality": self.formality,
        }
        if context:
            body["context"] = "\n".join(context)
        headers = {"Authorization": f"DeepL-Auth-Key {self.api_key}"}
        for attempt in range(4):
            try:
                r = self.session.post(self.url, json=body, headers=headers, timeout=60)
            except requests.RequestException as e:
                if attempt == 3:
                    raise TranslationError(f"DeepL bağlantı hatası: {e}") from e
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code in (429, 503) or r.status_code >= 500:
                time.sleep(2.0 * (attempt + 1) ** 2)
                continue
            if r.status_code == 456:
                raise TranslationError("DeepL kotası doldu (456).")
            if not r.ok:
                raise TranslationError(f"DeepL hatası ({r.status_code}): {r.text[:300]}")
            out = r.json().get("translations", [])
            return {i: self._from_xml(t.get("text", "")) for i, t in zip(ids, out)}
        raise TranslationError("DeepL isteği başarısız oldu.")


# --------------------------------------------------------------------------- test

class TestBackend:
    """API anahtarı olmadan akışı denemek için. Gerçek çeviri yapmaz."""

    name = "test"

    def __init__(self, *_, **__):
        self.calls = 0

    def translate_batch(self, items, terms, context=None):
        self.calls += 1
        out = {}
        for k, v in items.items():
            t = v
            for term in terms:
                if not term.keep:
                    t = re.sub(re.escape(term.source), term.target, t, flags=re.I)
            out[k] = "[TR] " + t
        return out


def make_backend(cfg: dict) -> Backend:
    c = cfg["ceviri"]
    motor = (c.get("motor") or "openai").lower()
    src, hitap = c.get("kaynak_dil", "en"), c.get("hitap", "sen")
    if motor == "openai":
        return OpenAICompatible(cfg["openai"], src, hitap)
    if motor == "deepl":
        return DeepL(cfg["deepl"], src, hitap)
    if motor == "test":
        return TestBackend()
    raise TranslationError(f"Bilinmeyen çeviri motoru: {motor} (openai | deepl | test)")
