"""Shared per-run state: database connection, repository, settings, 'today'."""
from __future__ import annotations

from datetime import date

import streamlit as st

from dayframe import config
from dayframe.core import dates
from dayframe.db.database import connect
from dayframe.db.repository import Repository
from dayframe.models import Settings


@st.cache_resource(show_spinner="Connecting to your database…")
def _connection(target: str):
    # Raises DatabaseError if unreachable; Streamlit does not cache exceptions, so the next run retries.
    return connect(target)


def repo() -> Repository:
    conn = _connection(config.storage_target())
    r = Repository(conn)
    r.tz_name = settings_from(r).timezone
    return r


def on_streamlit_cloud() -> bool:
    try:
        host = st.context.headers.get("Host", "") or ""
    except Exception:
        return False
    return host.endswith(".streamlit.app")


def settings_from(r: Repository) -> Settings:
    s = r.load_settings()
    if not s.model:
        s.model = config.default_model()
    return s


def settings() -> Settings:
    return settings_from(repo())


def today() -> date:
    return dates.today(settings().timezone)


def agenda_start() -> date:
    s = settings()
    t = today()
    start = dates.parse_date(s.agenda_start)
    return start if start and start >= t else t
