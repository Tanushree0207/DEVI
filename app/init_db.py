"""Standalone database initialization and synthetic demo seeding entrypoint."""

from __future__ import annotations

from app.database import SessionLocal, init_db
from app.seed import seed_demo_data


def initialize_database() -> None:
    """Create schema tables and seed demonstration records idempotently."""
    init_db()
    with SessionLocal() as db:
        seed_demo_data(db)


if __name__ == "__main__":
    initialize_database()
    print("D.E.V.I. database initialized and demonstration records ready.")
