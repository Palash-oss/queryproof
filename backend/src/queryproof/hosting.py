"""Hosting: what changes with where the site runs. On Vercel only the temporary folder can be
written to, each server has a disk of its own, and any of them can vanish."""

import os
import tempfile
from pathlib import Path


def on_vercel() -> bool:
    return bool(os.environ.get("VERCEL"))


def data_dir() -> Path:
    """Where dataset files are kept."""
    if chosen := os.environ.get("QUERYPROOF_DATA_DIR"):
        return Path(chosen)
    if on_vercel():
        return Path(tempfile.gettempdir()) / "queryproof"
    return Path(__file__).resolve().parents[2] / "data"


def database_setting() -> str:
    """The records database's address, or "" for a SQLite file in the data folder."""
    return os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or ""


def whole_number(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value.isascii() and value.isdigit() else default
