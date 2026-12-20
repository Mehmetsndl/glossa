"""Yerel çeviri sunucusu.

Glossa'nın XUnity eklentisi (GlossaTranslate.dll) biriken metinleri tek istekte yollar:
    POST http://127.0.0.1:<port>/toplu
    gövde: "from=en", "to=tr" satırları, sonra her satırda bir metin (UTF-8, base64)
    yanıt: aynı sırayla her satırda bir çeviri (UTF-8, base64)
Eklenti yüklenemezse XUnity'nin hazır "CustomTranslate" ucu yedek olarak tek tek sorar:
    GET http://127.0.0.1:<port>/translate?from=en&to=tr&text=<metin>
Hata olursa 500 döneriz ki XUnity İngilizceyi "çeviri" diye kaydetmesin.
"""

from __future__ import annotations

import base64
import binascii
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ..translate import Translator
from ..translate.protect import needs_translation


def make_handler(translator: Translator, log, state: dict):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"   # XUnity bağlantıyı açık tutar

        def log_message(self, *args):  # varsayılan gürültülü günlüğü kapat
            pass

        def _send(self, code: int, body: str, ctype: str = "text/plain; charset=utf-8"):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/translate":
                q = parse_qs(url.query, keep_blank_values=True)
                text = q.get("text", [""])[0]
                state["son_istek"] = time.time()
                state["istek"] += 1
                if not text.strip():
                    return self._send(200, text)
                try:
                    out = translator.translate_many([text], strict=True, keep_failed=False, live=True)[0]
                except Exception as e:  # noqa: BLE001 - oyuna asla çökme göndermeyelim
                    out, err = None, str(e)
                else:
                    err = "değişkenler/etiketler korunamadı"
                if out is None:
                    state["hata"] += 1
                    log(f"  ! Çevrilemedi ({err}): {_short(text)}")
                    return self._send(500, "translation failed")
                log(f"  {_short(text)}  ->  {_short(out)}")
                return self._send(200, out)
            if url.path in ("/", "/durum"):
                body = json.dumps({"durum": "calisiyor", **state, **translator.stats}, ensure_ascii=False)
                return self._send(200, body, "application/json; charset=utf-8")
            return self._send(404, "not found")

        def do_POST(self):
            if urlparse(self.path).path != "/toplu":
                return self._send(404, "not found")
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8", "replace")
            try:
                texts = [base64.b64decode(ln).decode("utf-8") for ln in raw.splitlines()
                         if ln and "=" not in ln[:5]]
            except (binascii.Error, UnicodeDecodeError):
                return self._send(400, "bad request")
            state["son_istek"] = time.time()
            state["istek"] += 1
            state["toplu"] = state.get("toplu", 0) + 1
            state["metin"] = state.get("metin", 0) + len(texts)
            before = translator.stats.get("onbellek", 0)
            t0 = time.time()
            try:
                out = translator.translate_many(texts, strict=True, keep_failed=False, live=True)
                for i, t in enumerate(out):       # paket içinde düşenleri bir kez tek tek dene
                    if t is None:
                        out[i] = translator.translate(texts[i], strict=True, keep_failed=False)
            except Exception as e:  # noqa: BLE001
                state["hata"] += 1
                log(f"  ! {len(texts)} satırlık paket çevrilemedi: {e}")
                return self._send(500, "translation failed")
            failed = [i for i, t in enumerate(out) if t is None]
            if failed and len(failed) == len(texts):
                state["hata"] += 1
                log(f"  ! {len(texts)} satır çevrilemedi (değişkenler/etiketler korunamadı): {_short(texts[0])}")
                return self._send(500, "translation failed")
            if failed:   # tek satır yüzünden tüm paketi düşürme; XUnity toplu gönderimi 60 sn kapatırdı
                state["hata"] += 1
                log(f"  ! {len(failed)} satır İngilizce bırakıldı (değişkenler/etiketler korunamadı): "
                    f"{_short(texts[failed[0]])}")
                for i in failed:
                    out[i] = texts[i]
            hits = translator.stats.get("onbellek", 0) - before
            real = [i for i, t in enumerate(texts) if needs_translation(t)]
            if real:      # sayı, tek harf, tuş adı gibi çevrilmeyen satırları kayda yazma
                i = real[0]
                log(f"  {len(real)} satır {time.time() - t0:.1f} sn'de çevrildi"
                    + (f" ({hits} önbellekten)" if hits else "") + f": {_short(texts[i], 40)} -> {_short(out[i], 40)}")
            body = "".join(base64.b64encode(t.encode("utf-8")).decode() + "\n" for t in out)
            return self._send(200, body)

    return Handler


def _short(s: str, n: int = 60) -> str:
    s = s.replace("\n", "⏎")
    return s if len(s) <= n else s[: n - 1] + "…"


def run_server(translator: Translator, port: int, log=print, stop_event: threading.Event | None = None,
               no_request_hint_sn: int = 240, state: dict | None = None, watch_dir=None) -> None:
    state = state if state is not None else {}
    state.update({"istek": 0, "hata": 0, "son_istek": 0.0, "baslangic": time.time()})
    if watch_dir is not None:          # Unreal modu dosya üzerinden haberleşir
        from .unreal_hook import watch
        threading.Thread(target=watch, args=(watch_dir, translator, log, stop_event or threading.Event(), state),
                         daemon=True).start()
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(translator, log, state))
    except OSError as e:
        raise OSError(f"{port} numaralı port kullanımda (program iki kez mi açık?): {e}") from e
    httpd.daemon_threads = True
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    log(f"Çeviri sunucusu hazır: http://127.0.0.1:{port}/translate")
    hinted = False
    try:
        while not (stop_event and stop_event.is_set()):
            time.sleep(0.5)
            if (not hinted and state["istek"] == 0
                    and time.time() - state["baslangic"] > no_request_hint_sn):
                hinted = True
                log("İpucu: Oyun açıldıysa ama hâlâ hiç istek gelmediyse oyun içi çeviri bu oyunda\n"
                    "çalışmıyor olabilir. Oyun klasöründeki BepInEx\\LogOutput.log dosyasına bak ya da\n"
                    "ekran çevirisi (OCR) moduna geç.")
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()
        log(f"Sunucu kapandı. {state['istek']} istek, {translator.stats['onbellek']} önbellekten.")
