"""Built-in profile picture catalog.

``asset_url`` stores a style key (``bolt``, ``flame``, …) that the frontend
maps to a colored icon tile. Rows are seeded idempotently at startup.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import Avatar

AVATAR_CATALOG = [
    ("Bolt", "bolt"),
    ("Flame", "flame"),
    ("Star", "star"),
    ("Shield", "shield"),
    ("Target", "target"),
    ("Swords", "swords"),
]


def seed_avatars(db: Session) -> None:
    for name, style in AVATAR_CATALOG:
        existing = db.execute(
            select(Avatar).where(Avatar.name == name)
        ).scalar_one_or_none()
        if existing is None:
            db.add(Avatar(
                id=uuid.uuid4(), name=name, asset_url=style,
                unlock_level=1, is_active=True,
            ))
    db.commit()


def list_avatars(db: Session) -> list:
    rows = db.execute(
        select(Avatar).where(Avatar.is_active == True).order_by(Avatar.unlock_level, Avatar.name)  # noqa: E712
    ).scalars().all()
    return [
        {"id": str(row.id), "name": row.name, "style": row.asset_url, "unlock_level": row.unlock_level}
        for row in rows
    ]
