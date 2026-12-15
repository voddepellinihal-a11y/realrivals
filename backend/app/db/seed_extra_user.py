"""Create one additional preloaded user (private instance has no public signup).

Values come from the environment only — never commit them:

    NEW_USER_EMAIL=rival3@realliferivals.com
    NEW_USER_USERNAME=rival3
    NEW_USER_PASSWORD=<strong password>

Run locally with those set in your shell or backend/.env-loaded process:
    python -m app.db.seed_extra_user

Existing accounts are never overwritten.
"""
import os
import sys
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.user import User, UserPreference
from app.modules.auth.security import hash_password


def create_extra_user(db: Session, email: str, username: str, password: str):
    existing = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if existing is not None:
        return existing, False
    user = User(
        id=uuid.uuid4(), username=username, email=email,
        password_hash=hash_password(password), email_verified=True,
        profile_setup_complete=False, is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(UserPreference(
        id=uuid.uuid4(), user_id=user.id, interests={},
        timezone="UTC", notification_preferences={},
    ))
    db.commit()
    db.refresh(user)
    return user, True


def main() -> int:
    email = os.environ.get("NEW_USER_EMAIL", "rival3@realliferivals.com").strip()
    username = os.environ.get("NEW_USER_USERNAME", "").strip() or email.split("@")[0]
    password = os.environ.get("NEW_USER_PASSWORD", "")
    if not password:
        print("Missing NEW_USER_PASSWORD in environment — set it locally (never commit it).")
        return 1
    db = SessionLocal()
    try:
        user, created = create_extra_user(db, email, username, password)
    except IntegrityError:
        db.rollback()
        print("Username already taken — choose NEW_USER_USERNAME in your local env and retry.")
        return 1
    finally:
        db.close()
    print(f"{email}: {'created' if created else 'already exists'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
