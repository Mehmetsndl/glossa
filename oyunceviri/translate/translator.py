"""Çevirinin kalbi: önbellek + elle düzeltmeler + sözlük + değişken koruma + paketleme.

Üç mod da (hook sunucusu, dosya yaması, OCR) çeviriyi buradan ister.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from .backends import Backend, TranslationError, make_backend
from .cache import Cache
from .glossary import GLOSSARY_TEMPLATE, OVERRIDES_TEMPLATE, Glossary, load_overrides
from .protect import Protected, needs_translation, protect

TR_ASCII = str.maketrans("ğĞşŞıİçÇöÖüÜ", "gGsSiIcCoOuU")


def _edges(s: str) -> tuple[str, str]:
    """Metnin başındaki ve sonundaki boşlukları (satır sonu hariç) döndürür."""
    core = s.strip(" \t")
    if not core:
        return "", ""
    lead = s[: len(s) - len(s.lstrip(" \t"))]
    trail = s[len(s.rstrip(" \t")):]
    return lead, trail


class Translator:
    def __init__(self, cfg: dict, profile: Path, backend: Backend | None = None):
        self.cfg = cfg
        self.profile = Path(profile)
        self.profile.mkdir(parents=True, exist_ok=True)
        c = cfg["ceviri"]
        self.src = c.get("kaynak_dil", "en")
        self.dst = c.get("hedef_dil", "tr")
        self.batch_size = int(c.get("paket_boyutu", 40))
        self.batch_chars = int(c.get("paket_karakter", 3500))
        self.bulk_batch_size = int(c.get("toplu_paket_boyutu", 120))
        self.bulk_batch_chars = int(c.get("toplu_paket_karakter", 9000))
        self.bulk_effort = c.get("toplu_dusunme", "none")
        # Oyun içi (canlı) çeviri: küçük paketler paralel gider, model düşünmez -> yazılar çabuk gelir
        self.live_batch_size = int(c.get("canli_paket_boyutu", 10))
        self.live_workers = int(c.get("canli_es_zamanli", 4))
        self._bulk = False
        self._mode = threading.local()       # bu iş parçacığındaki çağrının düşünme ayarı
        self.backend = backend or make_backend(cfg)
        self.cache = Cache(self.profile / "onbellek.sqlite", f"{self.src}-{self.dst}")
        self._ensure_templates()
        self.reload_glossary()
        self.reload_community()
        self._stats_lock = threading.Lock()
        self.stats = {"istek": 0, "onbellek": 0, "hata": 0, "cevrilen": 0, "topluluk": 0}
        self.last_error = ""

    # ------------------------------------------------------------------ dosyalar
    def _ensure_templates(self) -> None:
        g = self.profile / "sozluk.csv"
        if not g.exists():
            g.write_text(GLOSSARY_TEMPLATE, encoding="utf-8-sig")
        o = self.profile / "elle.csv"
        if not o.exists():
            o.write_text(OVERRIDES_TEMPLATE, encoding="utf-8-sig")

    def reload_community(self) -> None:
        """İçe aktarılan topluluk paketleri (parmak izi -> çeviri)."""
        from ..community.pack import load_entries
        self.community = load_entries(self.profile)

    def reload_glossary(self) -> None:
        self.glossary = Glossary.load(self.profile / "sozluk.csv")
        self.overrides = load_overrides(self.profile / "elle.csv")

    def _stat(self, key: str, n: int = 1) -> None:
        with self._stats_lock:
            self.stats[key] += n

    # ------------------------------------------------------------------ çeviri
    def translate(self, text: str, context: list[str] | None = None, strict: bool = False,
                  keep_failed: bool = True) -> str | None:
        return self.translate_many([text], context=context, strict=strict, keep_failed=keep_failed)[0]

    def translate_many(
        self,
        texts: list[str],
        context: list[str] | None = None,
        progress: Callable[[int, int], None] | None = None,
        strict: bool = False,
        workers: int = 1,
        keep_failed: bool = True,
        bulk: bool = False,
        live: bool = False,
    ) -> list:
        """Metin listesini çevirir. Çevrilemeyen satırlar orijinal haliyle döner
        (keep_failed=False ise None döner; strict=True ise motor hatasında
        TranslationError fırlatır)."""
        results: dict[str, str | None] = {}
        todo: list[str] = []
        for t in texts:
            if t in results:
                continue
            if not needs_translation(t):
                results[t] = t
            elif t in self.overrides:
                results[t] = self.overrides[t]
            elif self.community and (hit := self._community_hit(t)) is not None:
                results[t] = hit
            else:
                todo.append(t)
        todo = list(dict.fromkeys(todo))
        cached = self.cache.get_many(todo)
        results.update(cached)
        self._stat("onbellek", len(cached))
        todo = [t for t in todo if t not in cached]

        total = len(todo)
        done = 0
        if progress:
            progress(0, total)
        self._bulk = bulk
        effort = self.bulk_effort if (bulk or live) else None
        if live:
            workers = max(workers, self.live_workers)
            batches = [todo[i:i + self.live_batch_size] for i in range(0, len(todo), self.live_batch_size)]
        else:
            batches = list(self._batches(todo, bulk))
        progress_lock = threading.Lock()

        def run(batch: list[str]) -> None:
            nonlocal done
            self._mode.effort = effort
            translated = self._translate_batch(batch, context, strict)
            ok = {k: v for k, v in translated.items() if v is not None}
            self.cache.put_many(ok)
            self._stat("cevrilen", len(ok))
            with progress_lock:
                for k in batch:
                    v = translated.get(k)
                    results[k] = v if v is not None else (k if keep_failed else None)
                done += len(batch)
                if progress:
                    progress(done, total)

        if workers <= 1 or len(batches) <= 1:
            for b in batches:
                run(b)
        else:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                for f in [ex.submit(run, b) for b in batches]:
                    f.result()   # hataları yukarı taşı
        return [results[t] if t in results else t for t in texts]

    def _community_hit(self, text: str) -> str | None:
        from ..community.pack import key
        k = key(text)
        hit = self.community.get(k) if k else None
        if hit is not None:
            self._stat("topluluk")
            lead, trail = _edges(text)
            return lead + hit.strip(" \t") + trail
        return None

    def _batches(self, todo: list[str], bulk: bool = False):
        size = self.bulk_batch_size if bulk else self.batch_size
        max_chars = self.bulk_batch_chars if bulk else self.batch_chars
        batch: list[str] = []
        chars = 0
        for t in todo:
            if batch and (len(batch) >= size or chars + len(t) > max_chars):
                yield batch
                batch, chars = [], 0
            batch.append(t)
            chars += len(t)
        if batch:
            yield batch

    def _translate_batch(self, batch: list[str], context, strict: bool) -> dict[str, str | None]:
        prot: dict[str, Protected] = {}
        for i, t in enumerate(batch):
            lead, trail = _edges(t)
            p = protect(t[len(lead): len(t) - len(trail)] if (lead or trail) else t)
            p.lead, p.trail = lead, trail
            prot[str(i + 1)] = p
        out: dict[str, str | None] = {}
        failed = self._call(prot, context, out, strict)
        self._retry(failed, prot, context, out, strict)
        return {batch[int(k) - 1]: v for k, v in out.items()}

    def _retry(self, failed: list[str], prot: dict, context, out: dict, strict: bool, depth: int = 0) -> None:
        """Bozuk dönen satırları tekrar dener. Çok sayıdaysa (ör. cevap yarıda kesildi)
        tek tek değil, ikiye bölünmüş paketler halinde dener."""
        if not failed or len(prot) <= 1:
            return
        if len(failed) <= 3 or depth >= 3:
            for key in failed:
                self._call({key: prot[key]}, context, out, strict)
            return
        half = len(failed) // 2
        for part in (failed[:half], failed[half:]):
            sub = {k: prot[k] for k in part}
            again = self._call(sub, context, out, strict)
            self._retry(again, sub, context, out, strict, depth + 1)

    def _call(self, prot: dict[str, Protected], context, out: dict, strict: bool) -> list[str]:
        """Bir paketi motora gönderir. Geçersiz dönen anahtarları listeler."""
        items = {k: p.text for k, p in prot.items()}
        terms = self.glossary.matching([p.original for p in prot.values()])
        self._stat("istek")
        try:
            effort = getattr(self._mode, "effort", None) or (self.bulk_effort if self._bulk else None)
            if effort and getattr(self.backend, "supports_effort", False):
                reply = self.backend.translate_batch(items, terms, context, effort=effort)
            else:
                reply = self.backend.translate_batch(items, terms, context)
        except TranslationError as e:
            self._stat("hata")
            self.last_error = str(e)
            if strict:
                raise
            for k in prot:
                out[k] = None
            return []   # motor hatası: tekrar denemenin anlamı yok
        failed = []
        for k, p in prot.items():
            raw = reply.get(k)
            restored = p.restore(raw.strip(" \t")) if raw else None
            if restored is None or not restored.strip():
                failed.append(k)
                out[k] = None
                continue
            out[k] = self._post(p.lead + restored.strip(" \t") + p.trail)
        return failed

    def _post(self, text: str) -> str:
        mode = self.cfg.get("yama", {}).get("turkce_harf_yoksa", "koru")
        if mode == "donustur":
            return text.translate(TR_ASCII)
        return text

    def close(self) -> None:
        self.cache.close()
