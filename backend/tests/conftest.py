import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ws-test-")
TOKEN = "test-token"
os.environ["WORKSPACE_TOKEN"] = TOKEN
os.environ["FRONTEND_DIR"] = str(ROOT / "nonexistent-frontend")
os.environ["TIMEZONE"] = "Europe/London"
os.environ["ANTHROPIC_API_KEY"] = ""  # never call the real Claude API from tests
os.environ["GITHUB_TOKEN"] = ""


@pytest.fixture()
def db_url(tmp_path):
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture()
def setup_db(db_url, monkeypatch):
    from alembic import command
    from alembic.config import Config

    from app import db as dbmod
    from app.config import get_settings

    get_settings.cache_clear()
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    cfg.attributes["url"] = db_url
    command.upgrade(cfg, "head")
    dbmod.configure(db_url)
    yield
    get_settings.cache_clear()


@pytest.fixture()
def session(setup_db):
    from app.db import SessionLocal

    with SessionLocal() as s:
        yield s


@pytest.fixture()
def client(setup_db):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {TOKEN}"
        yield c
