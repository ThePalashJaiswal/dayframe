import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dayframe.db.database import connect  # noqa: E402
from dayframe.db.repository import Repository  # noqa: E402
from dayframe.models import Settings  # noqa: E402

# A fixed Monday keeps every date assertion deterministic.
MONDAY = date(2026, 12, 14)


import os

PG_URL = os.environ.get("TEST_DATABASE_URL")  # e.g. postgresql://postgres@localhost:5544/postgres
BACKENDS = ["sqlite"] + (["postgres"] if PG_URL else [])


def wipe_postgres(url: str) -> None:
    import psycopg
    with psycopg.connect(url, autocommit=True) as c:
        for t in ("tasks", "audit_log", "inbox_items", "settings", "plan_runs", "meta"):
            c.execute(f"DROP TABLE IF EXISTS {t} CASCADE")


@pytest.fixture(params=BACKENDS)
def backend(request):
    return request.param


@pytest.fixture
def repo(backend):
    if backend == "postgres":
        wipe_postgres(PG_URL)
        r = Repository(connect(PG_URL))
    else:
        r = Repository(connect(":memory:"))
    yield r
    r.db.close()


@pytest.fixture
def settings():
    return Settings(daily_capacity_hours=4, buffer_percent=25)  # 180 usable minutes
