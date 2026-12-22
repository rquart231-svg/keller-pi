import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "collector"))


@pytest.fixture(autouse=True)
def im_repo(monkeypatch):
    monkeypatch.chdir(ROOT)      # die Module lesen config/... relativ, wie im Container
