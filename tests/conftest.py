import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oyunceviri.config import DEFAULTS  # noqa: E402


@pytest.fixture
def cfg():
    c = copy.deepcopy(DEFAULTS)
    c["ceviri"]["motor"] = "test"
    return c
import pytest


@pytest.fixture(autouse=True)
def _no_background_steam_lookup(monkeypatch, request):
    """Testler Steam'e ad araması göndermesin (kapak eşleştirme testleri kendi sahtesini kurar)."""
    if "find_appid_uses_saved_match" in request.node.name:
        return
    from oyunceviri.community import steam
    monkeypatch.setattr(steam, "_lookup_later", lambda p: None)
