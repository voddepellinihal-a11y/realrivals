"""Safety gate for the mutating end-to-end verification script.

The script creates real duels, reviews and XP. It must never point at the
shared Supabase database by accident. Both the explicit gate and an isolated
test DSN are required; nothing is read from a production-looking URL.
"""
import os


def ensure_safe_to_mutate() -> str:
    if os.environ.get("ALLOW_MUTATING_VERIFY") != "1":
        raise SystemExit(
            "Refusing to run the mutating verification script. "
            "Set ALLOW_MUTATING_VERIFY=1 and TEST_DATABASE_URL to an isolated database."
        )
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    if not dsn:
        raise SystemExit("TEST_DATABASE_URL must be set to an isolated test database.")
    lowered = dsn.lower()
    if any(marker in lowered for marker in ("supabase", "pooler", ":6543")):
        raise SystemExit("Refusing to run against a shared/Supabase database URL.")
    return os.environ.get("VERIFY_BASE_URL", "http://127.0.0.1:8000")
