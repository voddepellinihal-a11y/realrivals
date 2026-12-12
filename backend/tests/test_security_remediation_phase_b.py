"""Regression tests for Phase B (findings 7-12)."""
import uuid
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.challenge import ChallengeAssignment
from app.models.streak import Streak
from app.models.submission import Submission
from app.models.user import User
from app.models.verification_review import VerificationReview
from app.models.xp_transaction import XpTransaction
from app.modules.game.services import xp_service
from app.modules.routine import service as routine_service
from app.modules.submission import router as submission_router
from app.modules.submission.status import PENDING_REVIEW


def make_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine,
        tables=[User.__table__, XpTransaction.__table__, Submission.__table__,
                VerificationReview.__table__, Streak.__table__, ChallengeAssignment.__table__],
    )
    return sessionmaker(bind=engine)


class Finding7AssignmentOwnership(unittest.TestCase):
    def test_another_users_assignment_is_rejected(self):
        assignment = MagicMock()
        assignment.user_id = uuid.uuid4()
        assignment.challenge_id = uuid.uuid4()
        assignment.status = "pending"
        db = MagicMock()
        db.get.return_value = assignment
        user = MagicMock()
        user.id = uuid.uuid4()
        with self.assertRaises(HTTPException) as caught:
            submission_router.load_owned_assignment(db, user, uuid.uuid4())
        self.assertEqual(caught.exception.status_code, 403)

    def test_wrong_challenge_is_rejected(self):
        user = MagicMock()
        user.id = uuid.uuid4()
        assignment = MagicMock()
        assignment.user_id = user.id
        assignment.challenge_id = uuid.uuid4()
        assignment.status = "pending"
        db = MagicMock()
        db.get.return_value = assignment
        with self.assertRaises(HTTPException) as caught:
            submission_router.load_owned_assignment(db, user, uuid.uuid4(), uuid.uuid4())
        self.assertEqual(caught.exception.status_code, 400)

    def test_completed_assignment_cannot_be_submitted_again(self):
        user = MagicMock()
        user.id = uuid.uuid4()
        assignment = MagicMock()
        assignment.user_id = user.id
        assignment.challenge_id = uuid.uuid4()
        assignment.status = "completed"
        db = MagicMock()
        db.get.return_value = assignment
        with self.assertRaises(HTTPException) as caught:
            submission_router.load_owned_assignment(db, user, uuid.uuid4())
        self.assertEqual(caught.exception.status_code, 409)

    def test_one_submission_per_assignment_user_in_the_database(self):
        Session = make_db()
        db = Session()
        assignment_id = uuid.uuid4()
        user_id = uuid.uuid4()
        for _ in range(2):
            db.add(Submission(
                id=uuid.uuid4(), assignment_id=assignment_id, user_id=user_id,
                attempt_number=1, proof_url="", proof_type="text", proof_text="ok",
                description="", status=PENDING_REVIEW, submitted_at=datetime.now(timezone.utc),
            ))
        with self.assertRaises(IntegrityError):
            db.commit()
        db.rollback()


class Finding8ReviewIntegrity(unittest.TestCase):
    def test_one_review_per_submission_in_the_database(self):
        Session = make_db()
        db = Session()
        submission_id = uuid.uuid4()
        for decision in ("approved", "rejected"):
            db.add(VerificationReview(
                id=uuid.uuid4(), submission_id=submission_id, reviewer_id=uuid.uuid4(),
                decision=decision, comments="", reviewed_at=datetime.now(timezone.utc),
            ))
        with self.assertRaises(IntegrityError):
            db.commit()
        db.rollback()


class Finding9XpConcurrency(unittest.TestCase):
    def test_atomic_increments_from_two_sessions_do_not_lose_xp(self):
        Session = make_db()
        user_id = uuid.uuid4()
        first, second = Session(), Session()
        first.add(User(id=user_id, username="xp-user-" + str(user_id)[:8],
                       email=str(user_id) + "@example.com", password_hash="hash",
                       email_verified=True, is_active=True, profile_setup_complete=True,
                       lifetime_xp=0, season_xp=0, level=1))
        first.commit()
        xp_service.award_xp(first, user_id, 50, "SUBMISSION_APPROVE", str(uuid.uuid4()))
        xp_service.award_xp(second, user_id, 25, "ROUTINE_COMPLETE", str(uuid.uuid4()))
        balance = Session().get(User, user_id)
        self.assertEqual(balance.lifetime_xp, 75)
        self.assertEqual(Session().query(XpTransaction).count(), 2)

    def test_duplicate_ledger_key_is_a_noop_not_a_server_error(self):
        Session = make_db()
        db = Session()
        user_id = uuid.uuid4()
        db.add(User(id=user_id, username="dup-user-" + str(user_id)[:8],
                    email=str(user_id) + "@example.com", password_hash="hash",
                    email_verified=True, is_active=True, profile_setup_complete=True,
                    lifetime_xp=0, season_xp=0, level=1))
        db.commit()
        source = str(uuid.uuid4())
        first = xp_service.award_xp(db, user_id, 50, "SUBMISSION_APPROVE", source)
        second = xp_service.award_xp(db, user_id, 50, "SUBMISSION_APPROVE", source)
        self.assertTrue(first["awarded"])
        self.assertFalse(second["awarded"])
        self.assertEqual(Session().get(User, user_id).lifetime_xp, 50)


class Finding10StreakUniqueness(unittest.TestCase):
    def test_one_group_streak_row_per_user_group(self):
        Session = make_db()
        db = Session()
        user_id, group_id = uuid.uuid4(), uuid.uuid4()
        for _ in range(2):
            db.add(Streak(id=uuid.uuid4(), user_id=user_id, group_id=group_id,
                          current_count=1, longest_count=1,
                          last_qualified_date=date.today(), updated_at=datetime.now(timezone.utc)))
        with self.assertRaises(IntegrityError):
            db.commit()
        db.rollback()


class Finding11StatusConstants(unittest.TestCase):
    def test_pending_status_is_shared(self):
        self.assertEqual(PENDING_REVIEW, "PENDING_REVIEW")
        from app.modules.group import router as group_router
        self.assertIn(PENDING_REVIEW, group_router.pending_submission_filter_sql())


class Finding12RoutineDailyCompletion(unittest.TestCase):
    def routine(self, last_completed_on):
        r = MagicMock()
        r.id = uuid.uuid4()
        r.xp = 25
        r.completed = True
        r.last_completed_on = last_completed_on
        r.completed_at = datetime.now(timezone.utc)
        return r

    def test_already_completed_today_pays_nothing(self):
        user = MagicMock()
        user.id = uuid.uuid4()
        user.level = 1
        user.current_streak = 1
        user.longest_streak = 1
        today = date(2026, 12, 12)
        with patch.object(routine_service, "award_xp") as award, \
             patch.object(routine_service, "update_streak") as streak:
            routine_service.apply_completion(
                MagicMock(), user, self.routine(today), True, today=today
            )
        award.assert_not_called()
        streak.assert_not_called()

    def test_completion_from_a_previous_day_pays_again(self):
        user = MagicMock()
        user.id = uuid.uuid4()
        user.level = 1
        user.current_streak = 1
        user.longest_streak = 1
        today = date(2026, 12, 12)
        with patch.object(routine_service, "award_xp", return_value={"awarded": True, "amount": 25}), \
             patch.object(routine_service, "update_streak", return_value={"current_streak": 2}):
            result = routine_service.apply_completion(
                MagicMock(), user, self.routine(today - timedelta(days=1)), True, today=today
            )
        self.assertEqual(result["xp_awarded"], 25)


if __name__ == "__main__":
    unittest.main()
