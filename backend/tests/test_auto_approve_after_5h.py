"""Pending proofs auto-approve after 5 hours without a peer review."""
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.challenge import Challenge, ChallengeAssignment
from app.models.group import Group
from app.models.streak import Streak
from app.models.submission import Submission
from app.models.user import User, UserPreference
from app.models.verification_review import VerificationReview
from app.models.xp_transaction import XpTransaction
from app.modules.submission.auto_review import sweep_expired_pending
from app.modules.submission.status import PENDING_REVIEW

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"


class AutoApproveAfter5hTestCase(unittest.TestCase):
    def setUp(self):
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(engine, tables=[
            User.__table__, UserPreference.__table__, Group.__table__,
            Challenge.__table__, ChallengeAssignment.__table__, Submission.__table__,
            VerificationReview.__table__, XpTransaction.__table__, Streak.__table__,
        ])
        self.Session = sessionmaker(bind=engine, expire_on_commit=False)
        self.now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
        db = self.Session()
        self.user = User(id=uuid.uuid4(), username="auto-user", email="auto@example.com",
                         password_hash="hash", email_verified=True, is_active=True,
                         profile_setup_complete=True, lifetime_xp=0, season_xp=0, level=1)
        db.add(self.user)
        self.challenge = Challenge(id=uuid.uuid4(), creator_id=self.user.id, group_id=None,
                                   title="Read", description="", category="study",
                                   difficulty="easy", base_xp=50, challenge_type="GROUP_OPEN",
                                   is_daily=False, proof_type="text", source_type="ADMIN",
                                   status="ACTIVE", created_at=self.now)
        db.add(self.challenge)
        db.commit()

    def add_submission(self, submitted_at):
        db = self.Session()
        assignment = ChallengeAssignment(id=uuid.uuid4(), challenge_id=self.challenge.id,
                                         user_id=self.user.id, group_id=None, status="pending",
                                         assigned_at=self.now)
        db.add(assignment)
        submission = Submission(id=uuid.uuid4(), assignment_id=assignment.id, user_id=self.user.id,
                                attempt_number=1, proof_url="", proof_type="text",
                                proof_text="done", description="", status=PENDING_REVIEW,
                                submitted_at=submitted_at)
        db.add(submission)
        db.commit()
        return assignment.id, submission.id

    def test_expired_pending_is_approved_and_paid_once(self):
        assignment_id, submission_id = self.add_submission(self.now - timedelta(hours=6))

        approved = sweep_expired_pending(self.Session, now=self.now, after_hours=5)

        self.assertEqual(approved, 1)
        db = self.Session()
        submission = db.get(Submission, submission_id)
        self.assertEqual(submission.status, "approved")
        reviews = db.query(VerificationReview).all()
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0].decision, "approved")
        self.assertIn("5 hours", reviews[0].comments)
        self.assertEqual(db.get(ChallengeAssignment, assignment_id).status, "completed")
        self.assertEqual(db.get(User, self.user.id).lifetime_xp, 50)

        again = sweep_expired_pending(self.Session, now=self.now, after_hours=5)
        self.assertEqual(again, 0)
        self.assertEqual(self.Session().get(User, self.user.id).lifetime_xp, 50)

    def test_recent_pending_is_left_alone(self):
        _, submission_id = self.add_submission(self.now - timedelta(hours=1))

        approved = sweep_expired_pending(self.Session, now=self.now, after_hours=5)

        self.assertEqual(approved, 0)
        self.assertEqual(self.Session().get(Submission, submission_id).status, PENDING_REVIEW)


if __name__ == "__main__":
    unittest.main()
