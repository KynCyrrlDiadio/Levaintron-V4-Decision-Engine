"""Shared DB URL resolution for the seasonal tools.

Reads DEMO_DATABASE_URL, falling back to the builder's default. On the dev box the
default is wrong, so export DEMO_DATABASE_URL first (see README.md).
"""
import os

DEFAULT = "postgresql://demo:CHANGE_ME@localhost:5432/levaintron_demo"


def db_url() -> str:
    return os.environ.get("DEMO_DATABASE_URL", DEFAULT)
