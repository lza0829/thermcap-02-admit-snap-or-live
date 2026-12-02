from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_BACKEND))

# 环境必须在导入 app 之前钉好：测试库落在临时目录，不碰真实库。
_TMP = tempfile.mkdtemp(prefix="thermcap-test-")
os.environ["THERMCAP_DB"] = str(Path(_TMP) / "test.db")

from app.config import DB_PATH  # noqa: E402
from app.seed import seed_if_empty  # noqa: E402
from app.main import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def _wipe_db() -> None:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB_PATH) + suffix)
        if p.exists():
            p.unlink()


@pytest.fixture()
def client():
    _wipe_db()
    seed_if_empty()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db_path():
    return Path(DB_PATH)
