import os
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "web"), str(ROOT / "collector")]
for k in ("MARIADB_USER", "MARIADB_PASSWORD", "MARIADB_DATABASE"):
    os.environ.setdefault(k, "test")
os.environ["DB_HOST"] = "127.0.0.1"
os.environ["TSDB_URL"] = os.environ.get("TEST_VM_URL") or "http://127.0.0.1:9"      # nie ein echter Speicher aus Versehen


@pytest.fixture(scope="session", autouse=True)
def wie_im_container(tmp_path_factory):
    """/app nachbauen (static und config nebeneinander); Hintergrund-Threads der App nicht starten."""
    d = tmp_path_factory.mktemp("app")
    (d / "static").symlink_to(ROOT / "web/static")
    (d / "config").symlink_to(ROOT / "config")
    os.chdir(d)
    start = threading.Thread.start
    threading.Thread.start = lambda self: None if self.name in ("control", "datencheck", "bericht") else start(self)
    yield
    threading.Thread.start = start
