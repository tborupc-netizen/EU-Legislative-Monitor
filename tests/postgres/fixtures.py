"""Shared setup files for disposable PostgreSQL test databases."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def setup_files():
    """Auth fixture, optionally the hosted Supabase defaults simulation, then every migration."""
    files = [ROOT / "tests/postgres/auth_fixture.sql"]
    if os.environ.get("MONITOR_TEST_HOSTED_DEFAULTS") == "1":
        files.append(ROOT / "tests/supabase/hosted_defaults.sql")
    return [*files, *sorted((ROOT / "supabase/migrations").glob("*.sql"))]
