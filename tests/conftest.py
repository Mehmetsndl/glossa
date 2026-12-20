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
