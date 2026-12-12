"""Auto-approve pending proofs that nobody reviewed within the grace window.

A background sweep approves submissions still in PENDING_REVIEW after
``AUTO_APPROVE_AFTER_HOURS`` (default 5). The approval goes through the same
ledger/XP-once-per-assignment path as a peer approval, with a system review
record so the decision stays auditable. On the free Render plan the process
sleeps when idle; the sweep simply resumes on the next boot/wake.
"""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.time_utils import today_in_timezone
from app.db.session import SessionLocal
from app.models.challenge import Challenge, ChallengeAssignment
from app.models.submission import Submission
from app.models.user import UserPreference
from app.models.verification_review import VerificationReview
from app.models.xp_transaction import XpTransaction
from app.modules.submission.status import APPROVED, PENDING_REVIEW

logger = logging.getLogger(__name__)


def _user_timezone(db, user_id) -> str:
    prefs = db.execute(
        select(UserPreference).where(UserPreference.user_id == user_id)
    ).scalars().first()
    return prefs.timezone if prefs and prefs.timezone else "UTC"


def sweep_expired_pending(session_factory=SessionLocal, now=None, after_hours=None, limit=50) -> int:
    """Approve every pending submission older than the grace window. Returns count."""
    now = now or datetime.now(timezone.utc)
    hours = settings.AUTO_APPROVE_AFTER_HOURS if after_hours is None else after_hours
    cutoff = now - timedelta(hours=float(hours))

    probe = session_factory()
    try:
        expired_ids = probe.execute(
            select(Submission.id)
            .where(Submission.status == PENDING_REVIEW, Submission.submitted_at <= cutoff)
            .order_by(Submission.submitted_at.asc())
            .limit(limit)
        ).scalars().all()
    finally:
        probe.close()

    approved = 0
    for submission_id in expired_ids:
        opportunity = _approve_one(session_factory, submission_id, now)
        approved += 1 if opportunity else 0
    return approved


def _already_paid_for_assignment(db, assignment, submission) -> bool:
    attempt_ids = [
        str(row[0]) for row in db.execute(
            select(Submission.id).where(Submission.assignment_id == assignment.id)
        ).all()
    ]
    return bool(
        attempt_ids and db.execute(
            select(XpTransaction.id).where(
                XpTransaction.source_type == "SUBMISSION_APPROVE",
                XpTransaction.source_id.in_(attempt_ids),
            )
        ).first()
    )


def _approve_one(session_factory, submission_id, now) -> bool:
    from app.modules.game.services.streak_service import apply_streak_record
    from app.modules.game.services.xp_service import award_xp, maybe_bonus_drop
    from app.modules.game.realtime import publish_leaderboard

    db = session_factory()
    try:
        submission = db.execute(
            select(Submission).where(Submission.id == submission_id).with_for_update()
        ).scalar_one_or_none()
        if submission is None or submission.status != PENDING_REVIEW:
            return False
        assignment = db.get(ChallengeAssignment, submission.assignment_id)
        if assignment is None:
            return False
        challenge = db.get(Challenge, assignment.challenge_id)
        existing_review = db.execute(
            select(VerificationReview).where(
                VerificationReview.submission_id == submission.id
            )
        ).scalar_one_or_none()
        if existing_review is not None:
            return False

        db.add(VerificationReview(
            id=uuid.uuid4(),
            submission_id=submission.id,
            reviewer_id=submission.user_id,
            decision=APPROVED,
            comments="Auto-approved after 5 hours with no review",
            reviewed_at=now,
        ))
        submission.status = APPROVED

        if not _already_paid_for_assignment(db, assignment, submission):
            base_xp = challenge.base_xp if challenge else 50
            award_xp(db, submission.user_id, base_xp, "SUBMISSION_APPROVE",
                     submission.id, commit=False)
            maybe_bonus_drop(db, submission.user_id, submission.id, base_xp, commit=False)

        assignment.status = "completed"
        assignment.completed_at = now
        today = today_in_timezone(_user_timezone(db, submission.user_id))
        apply_streak_record(db, submission.user_id, assignment.group_id, today=today)
        submitter_id = submission.user_id
        db.commit()
        publish_leaderboard()
    except IntegrityError:
        db.rollback()
        return False
    except Exception as exc:
        db.rollback()
        logger.error("Auto-approve failed for a submission: %s", type(exc).__name__)
        return False
    finally:
        db.close()

    try:
        from app.modules.game.services.achievement_service import check_and_unlock_achievements
        db = session_factory()
        try:
            check_and_unlock_achievements(db, submitter_id, "submission_approved")
        finally:
            db.close()
    except Exception as exc:
        logger.error("Achievement check failed after auto-approve: %s", type(exc).__name__)
    return True


async def auto_approve_loop(poll_seconds: int = 60) -> None:
    """Periodic sweep; runs for the life of the server process."""
    while True:
        try:
            count = await asyncio.to_thread(sweep_expired_pending)
            if count:
                logger.info("Auto-approved %s expired submission(s)", count)
        except Exception as exc:
            logger.error("Auto-approve sweep failed: %s", type(exc).__name__)
        await asyncio.sleep(poll_seconds)
