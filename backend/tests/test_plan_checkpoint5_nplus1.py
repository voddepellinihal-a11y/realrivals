"""Checkpoint 5 guard: group pending-review feed must not query usersrow-by-row."""
import unittest
import uuid
from datetime import datetime, timezone

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.challenge import Challenge, ChallengeAssignment
from app.models.group import Group, GroupMember
from app.models.submission import Submission
from app.models.user import User
from app.modules.group.router import pending_reviews
from app.modules.submission.status import PENDING_REVIEW


class PendingReviewsQueryCountTestCase(unittest.TestCase):
    def test_pending_feed_loads_submitters_in_one_user_query(self):
        engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(
            engine,
            tables=[
                User.__table__, Group.__table__, GroupMember.__table__,
                Challenge.__table__, ChallengeAssignment.__table__, Submission.__table__,
            ],
        )
        Session = sessionmaker(bind=engine, expire_on_commit=False)
        db = Session()

        reviewer = User(id=uuid.uuid4(), username="reviewer", email="reviewer@example.com",
                        password_hash="hash", email_verified=True, is_active=True,
                        profile_setup_complete=True)
        now = datetime.now(timezone.utc)
        group = Group(id=uuid.uuid4(), name="Squad", description="", invite_code_hash="x",
                      created_by=reviewer.id, is_active=True, created_at=now, updated_at=now)
        db.add_all([reviewer, group])
        db.add(GroupMember(group_id=group.id, user_id=reviewer.id, role="admin", status="active", joined_at=now))

        challenge = Challenge(id=uuid.uuid4(), creator_id=reviewer.id, group_id=group.id,
                              title="Run", description="", category="fitness",
                              difficulty="medium", base_xp=50, challenge_type="GROUP_OPEN",
                              is_daily=False, proof_type="text", source_type="ADMIN", status="ACTIVE",
                              created_at=datetime.now(timezone.utc))
        db.add(challenge)
        expected_usernames = set()
        for index in range(3):
            submitter = User(id=uuid.uuid4(), username=f"submitter{index}",
                             email=f"s{index}@example.com", password_hash="hash",
                             email_verified=True, is_active=True, profile_setup_complete=True)
            db.add(submitter)
            assignment = ChallengeAssignment(id=uuid.uuid4(), challenge_id=challenge.id,
                                             user_id=submitter.id, group_id=group.id,
                                             status="pending", assigned_at=datetime.now(timezone.utc))
            db.add(assignment)
            db.add(Submission(id=uuid.uuid4(), assignment_id=assignment.id, user_id=submitter.id,
                              attempt_number=1, proof_url="", proof_type="text", proof_text="done",
                              description="", status=PENDING_REVIEW,
                              submitted_at=datetime.now(timezone.utc)))
            expected_usernames.add(submitter.username)
        db.commit()

        statements = []

        def count_users_select(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT") and "FROM USERS" in statement.upper():
                statements.append(statement)

        event.listen(engine, "before_cursor_execute", count_users_select)
        try:
            result = pending_reviews(group.id, reviewer, db)
        finally:
            event.remove(engine, "before_cursor_execute", count_users_select)

        self.assertEqual({row["submitter_username"] for row in result}, expected_usernames)
        self.assertEqual(len(statements), 1, statements)


if __name__ == "__main__":
    unittest.main()
