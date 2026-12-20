"""Yerel çeviri sunucusu.

XUnity.AutoTranslator'ın "CustomTranslate" ucu oyundaki her yeni metni şu adrese sorar:
    GET http://127.0.0.1:<port>/translate?from=en&to=tr&text=<metin>
Cevap gövdesinde sadece çeviri metni döner. Hata olursa 500 döneriz ki XUnity
İngilizceyi "çeviri" diye kaydetmesin.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ..translate import Translator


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
                    out = translator.translate(text, strict=True, keep_failed=False)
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

    return Handler


def _short(s: str, n: int = 60) -> str:
    s = s.replace("\n", "⏎")
    return s if len(s) <= n else s[: n - 1] + "…"


def run_server(translator: Translator, port: int, log=print, stop_event: threading.Event | None = None,
               no_request_hint_sn: int = 240, state: dict | None = None) -> None:
    state = state if state is not None else {}
    state.update({"istek": 0, "hata": 0, "son_istek": 0.0, "baslangic": time.time()})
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
