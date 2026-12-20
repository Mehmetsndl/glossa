"""Çeviri önbelleği (SQLite). Aynı satır bir daha çevrilmez, para ve zaman harcanmaz."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path


class Cache:
    def __init__(self, path: Path | str, lang_pair: str = "en-tr"):
        self.path = str(path)
        self.lang_pair = lang_pair
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        with self._lock:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS ceviri ("
                " kaynak TEXT NOT NULL, dil TEXT NOT NULL, hedef TEXT NOT NULL,"
                " zaman REAL NOT NULL, PRIMARY KEY (kaynak, dil))"
            )
            self._db.commit()

    def get(self, text: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT hedef FROM ceviri WHERE kaynak=? AND dil=?", (text, self.lang_pair)
            ).fetchone()
        return row[0] if row else None

    def get_many(self, texts: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        uniq = list(dict.fromkeys(texts))
        with self._lock:
            for i in range(0, len(uniq), 500):
                chunk = uniq[i:i + 500]
                q = ",".join("?" * len(chunk))
                for k, v in self._db.execute(
                    f"SELECT kaynak, hedef FROM ceviri WHERE dil=? AND kaynak IN ({q})",
                    [self.lang_pair, *chunk],
                ):
                    out[k] = v
        return out

    def put_many(self, pairs: dict[str, str]) -> None:
        if not pairs:
            return
        now = time.time()
        with self._lock:
            self._db.executemany(
                "INSERT OR REPLACE INTO ceviri (kaynak, dil, hedef, zaman) VALUES (?,?,?,?)",
                [(k, self.lang_pair, v, now) for k, v in pairs.items()],
            )
            self._db.commit()

    def count(self) -> int:
        with self._lock:
            return self._db.execute(
                "SELECT COUNT(*) FROM ceviri WHERE dil=?", (self.lang_pair,)
            ).fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()
