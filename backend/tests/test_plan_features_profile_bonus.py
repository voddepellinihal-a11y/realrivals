"""Plan follow-up features: profile alias option + deterministic bonus drop."""
import unittest
import uuid

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.user import User, UserPreference
from app.models.xp_transaction import XpTransaction
from app.modules.auth import router as auth_router
from app.modules.auth import schemas
from app.modules.game.services.xp_service import award_xp, bonus_amount_for, maybe_bonus_drop

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"


def make_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=[User.__table__, UserPreference.__table__, XpTransaction.__table__])
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_user(db, username):
    user = User(id=uuid.uuid4(), username=username, email=f"{username}@example.com",
                password_hash="hash", email_verified=True, is_active=True,
                profile_setup_complete=True, lifetime_xp=0, season_xp=0, level=1)
    db.add(user)
    db.commit()
    return user


class ProfileAliasTestCase(unittest.TestCase):
    def test_alias_and_username_update(self):
        Session = make_session()
        db = Session()
        user = make_user(db, "rival1")
        result = auth_router._update_profile(
            schemas.ProfileUpdateRequest(display_name="Night Owl", username="nightowl", timezone="Asia/Kolkata"),
            user, db,
        )
        self.assertEqual(result["user"]["display_name"], "Night Owl")
        self.assertEqual(result["user"]["username"], "nightowl")
        self.assertEqual(result["user"]["timezone"], "Asia/Kolkata")

    def test_taken_username_is_rejected(self):
        Session = make_session()
        db = Session()
        make_user(db, "taken")
        user = make_user(db, "someone")
        with self.assertRaises(HTTPException) as caught:
            auth_router._update_profile(
                schemas.ProfileUpdateRequest(username="taken"), user, db
            )
        self.assertEqual(caught.exception.status_code, 409)

    def test_clearing_alias_restores_username_display(self):
        Session = make_session()
        db = Session()
        user = make_user(db, "rival2")
        auth_router._update_profile(schemas.ProfileUpdateRequest(display_name="Fox"), user, db)
        result = auth_router._update_profile(schemas.ProfileUpdateRequest(display_name="  "), user, db)
        self.assertIsNone(result["user"]["display_name"])


class BonusDropTestCase(unittest.TestCase):
    def test_bonus_is_deterministic_and_paid_once(self):
        Session = make_session()
        db = Session()
        user = make_user(db, "bonususer")
        submission_id = None
        for _ in range(200):
            candidate = uuid.uuid4()
            if bonus_amount_for(candidate, 50) == 25:
                submission_id = candidate
                break
        self.assertIsNotNone(submission_id)
        self.assertEqual(bonus_amount_for(submission_id, 50), 25)
        self.assertEqual(bonus_amount_for(submission_id, 50), 25)

        award_xp(db, user.id, 50, "SUBMISSION_APPROVE", str(submission_id))
        bonus = maybe_bonus_drop(db, user.id, submission_id, 50)
        self.assertEqual(bonus, 25)
        self.assertEqual(maybe_bonus_drop(db, user.id, submission_id, 50), 0)
        fresh = Session()
        self.assertEqual(fresh.get(User, user.id).lifetime_xp, 75)
        crit_rows = fresh.query(XpTransaction).filter_by(source_type="BONUS_CRIT").all()
        self.assertEqual(len(crit_rows), 1)
        self.assertEqual(crit_rows[0].amount, 25)


if __name__ == "__main__":
    unittest.main()
