"""Configuration: reads secrets from Streamlit Secrets first, then environment variables.

Nothing here is ever logged or rendered. API keys never leave this module except
to construct the Anthropic client.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_UPLOAD_MB = 10
ALLOWED_IMAGE_TYPES = ("jpg", "jpeg", "png")


def _from_streamlit_secrets(key: str) -> str | None:
    try:
        import streamlit as st

        if key in st.secrets:  # raises if no secrets file exists
            value = st.secrets[key]
            return str(value) if value is not None else None
    except Exception:
        return None
    return None


def get_secret(key: str, default: str | None = None) -> str | None:
    value = _from_streamlit_secrets(key)
    if value:
        return value
    value = os.environ.get(key)
    return value if value else default


def anthropic_api_key() -> str | None:
    return get_secret("ANTHROPIC_API_KEY")


def default_model() -> str:
    return get_secret("DAYFRAME_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def app_password() -> str | None:
    return get_secret("APP_PASSWORD")


def database_url() -> str | None:
    """A postgres:// URL (Neon, Supabase, any Postgres). When set, it is the only store used."""
    url = get_secret("DATABASE_URL")
    return url.strip() if url and url.strip() else None


def storage_target() -> str:
    return database_url() or str(db_path())


def db_path() -> Path:
    raw = get_secret("DAYFRAME_DB_PATH", "data/dayframe.db") or "data/dayframe.db"
    path = Path(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def demo_forced() -> bool:
    return (get_secret("DAYFRAME_DEMO_MODE", "") or "").lower() in {"1", "true", "yes"}
