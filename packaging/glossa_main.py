"""Glossa.exe giriş noktası (PyInstaller)."""
import os
import sys


def _streams() -> None:
    """Pencereli exe'de stdout/stderr yoktur; print() çökmesin diye kayıt dosyasına yönlendir."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    base = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Glossa")
    try:
        os.makedirs(base, exist_ok=True)
        f = open(os.path.join(base, "glossa_kayit.txt"), "a", encoding="utf-8", buffering=1)
    except OSError:
        f = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or f
    sys.stderr = sys.stderr or f


if __name__ == "__main__":
    _streams()
    from oyunceviri.__main__ import main
    main()
