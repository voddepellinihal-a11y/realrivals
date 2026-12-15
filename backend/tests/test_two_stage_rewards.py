"""Two-stage rewards: pending-boost endpoint + extra preloaded user seed."""
import unittest
import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.seed_extra_user import create_extra_user
from app.models.challenge import Challenge, ChallengeAssignment
from app.models.group import Group
from app.models.submission import Submission
from app.models.user import User, UserPreference
from app.modules.auth.security import verify_password
from app.modules.submission.router import list_my_pending
from app.modules.submission.status import APPROVED, PENDING_REVIEW

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"


class TwoStageRewardsTestCase(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine, tables=[
            User.__table__, UserPreference.__table__, Group.__table__,
            Challenge.__table__, ChallengeAssignment.__table__, Submission.__table__,
        ])
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        db = self.Session()
        self.user = User(id=uuid.uuid4(), username="stageuser", email="stage@example.com",
                         password_hash="hash", email_verified=True, is_active=True,
                         profile_setup_complete=True)
        db.add(self.user)
        challenge = Challenge(id=uuid.uuid4(), creator_id=self.user.id, group_id=None,
                              title="Read 20 pages", description="", category="study",
                              difficulty="easy", base_xp=40, challenge_type="GROUP_OPEN",
                              is_daily=False, proof_type="text", source_type="ADMIN",
                              status="ACTIVE", created_at=datetime.now(timezone.utc))
        db.add(challenge)
        assignment = ChallengeAssignment(id=uuid.uuid4(), challenge_id=challenge.id,
                                         user_id=self.user.id, group_id=None, status="pending",
                                         assigned_at=datetime.now(timezone.utc))
        db.add(assignment)
        for status in (PENDING_REVIEW, APPROVED):
            db.add(Submission(id=uuid.uuid4(), assignment_id=assignment.id, user_id=self.user.id,
                              attempt_number=1 if status == PENDING_REVIEW else 2,
                              proof_url="", proof_type="text", proof_text="done",
                              description="", status=status,
                              submitted_at=datetime.now(timezone.utc)))
        db.commit()

    def test_pending_endpoint_counts_only_pending(self):
        result = list_my_pending(self.user, self.Session())
        self.assertEqual(result["pending_count"], 1)
        self.assertEqual(result["pending"][0]["challenge_title"], "Read 20 pages")

    def test_extra_user_created_once_with_email_and_password(self):
        db = self.Session()
        user, created = create_extra_user(db, "rival3@realliferivals.com", "rival3", "NewPass123!")
        self.assertTrue(created)
        self.assertTrue(user.email_verified)
        self.assertTrue(verify_password("NewPass123!", user.password_hash))
        again, created_again = create_extra_user(db, "rival3@realliferivals.com", "rival3", "OtherPass123!")
        self.assertFalse(created_again)
        self.assertEqual(again.id, user.id)
        self.assertTrue(verify_password("NewPass123!", again.password_hash))


if __name__ == "__main__":
    unittest.main()
