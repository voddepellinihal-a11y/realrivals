import base64
import datetime
import logging
import uuid
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.router import get_current_user
from app.models.challenge import Challenge, ChallengeAssignment
from app.models.group import GroupMember
from app.models.submission import Submission
from app.models.user import User
from app.models.verification_review import VerificationReview
from app.models.xp_transaction import XpTransaction
from app.core.time_utils import today_in_timezone
from app.models.user import UserPreference
from app.modules.submission.status import PENDING_REVIEW, APPROVED, REJECTED
from app.modules.submission.validation import validate_proof_url

router = APIRouter(prefix="/submissions", tags=["submissions"])
logger = logging.getLogger(__name__)


def load_owned_assignment(db: Session, user, assignment_id, challenge_id=None):
    """Only the assigned user may submit, and only while the assignment is open."""
    assignment = db.get(ChallengeAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")
    if assignment.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Not your assignment")
    if challenge_id is not None and str(assignment.challenge_id) != str(challenge_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Assignment does not belong to this challenge")
    if assignment.status == "completed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Assignment already completed")
    return assignment


def next_attempt_number(db: Session, assignment_id) -> int:
    """Next explicit attempt number for an assignment (retries are allowed)."""
    current_max = db.execute(
        select(func.max(Submission.attempt_number)).where(
            Submission.assignment_id == assignment_id
        )
    ).scalar()
    return int(current_max or 0) + 1


def _user_timezone(db: Session, user_id) -> str:
    prefs = db.execute(
        select(UserPreference).where(UserPreference.user_id == user_id)
    ).scalars().first()
    return prefs.timezone if prefs and prefs.timezone else "UTC"


@router.post("")
def create_submission(payload: dict, user=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    assignment_id = payload.get("assignment_id")
    proof_type = payload.get("proof_type") or "photo"
    proof_text = payload.get("proof_text")
    proof_url = payload.get("proof_url") or payload.get("proof_data_url")
    description = payload.get("description") or ""

    if not assignment_id:
        # If no assignment, try to find the user's assignment for the given challenge
        challenge_id = payload.get("challenge_id")
        if challenge_id:
            assignment = db.execute(
                select(ChallengeAssignment).where(
                    ChallengeAssignment.challenge_id == challenge_id,
                    ChallengeAssignment.user_id == user.id,
                )
            ).scalars().first()
            if assignment:
                assignment_id = str(assignment.id)
        if not assignment_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="assignment_id is required")

    load_owned_assignment(db, user, assignment_id, payload.get("challenge_id"))

    # Validate proof content based on type
    if proof_type == "text":
        if not proof_text:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="proof_text is required for text proof")
        stored_proof_url = None
    elif proof_type in ("photo", "link"):
        if not proof_url:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="proof_url is required for photo/link proof")
        stored_proof_url = validate_proof_url(proof_url, proof_type)
        if proof_type == "photo" and stored_proof_url.lower().startswith("data:") \
                and len(stored_proof_url) > 1024:
            # The database column is short by design: full media belongs in
            # private object storage, which is not configured in this instance.
            raise HTTPException(
                status_code=413,
                detail="Photo upload requires private object storage; please use a text or link proof",
            )
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid proof_type. Use photo, text, or link")

    submission = None
    for _attempt_try in range(3):
        submission = Submission(
            id=uuid.uuid4(),
            assignment_id=assignment_id,
            user_id=user.id,
            attempt_number=next_attempt_number(db, assignment_id),
            proof_url=stored_proof_url or "",
            proof_type=proof_type,
            proof_text=proof_text,
            description=description,
            status=PENDING_REVIEW,
            submitted_at=datetime.now(timezone.utc),
        )
        db.add(submission)
        try:
            db.commit()
            break
        except IntegrityError:
            # Concurrent submissions picked the same attempt number; retry
            # with the next one instead of failing the request.
            db.rollback()
            submission = None
    if submission is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Could not record submission; please retry")
    db.refresh(submission)
    return {
        "id": str(submission.id),
        "assignment_id": str(submission.assignment_id),
        "status": submission.status,
        "proof_type": submission.proof_type,
        "engagement": "proof_submitted",
    }


@router.post("/{submission_id}")
def submit_proof(submission_id: str, payload: dict, user=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    if submission.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your submission")
    submission.proof_text = payload.get("proof_text") or submission.proof_text
    if payload.get("proof_url"):
        submission.proof_url = validate_proof_url(payload["proof_url"], submission.proof_type)
    submission.status = PENDING_REVIEW
    submission.submitted_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": str(submission.id), "status": submission.status}


@router.get("/mine/pending")
def list_my_pending(user=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """My proofs awaiting review — drives the Pending Boost indicator (no XP yet)."""
    total = db.execute(
        select(func.count()).select_from(Submission).where(
            Submission.user_id == user.id, Submission.status == PENDING_REVIEW
        )
    ).scalar() or 0
    rows = db.execute(
        select(Submission, Challenge)
        .join(ChallengeAssignment, Submission.assignment_id == ChallengeAssignment.id)
        .join(Challenge, ChallengeAssignment.challenge_id == Challenge.id)
        .where(Submission.user_id == user.id, Submission.status == PENDING_REVIEW)
        .order_by(Submission.submitted_at.desc())
        .limit(10)
    ).all()
    return {
        "pending_count": int(total),
        "pending": [
            {
                "submission_id": str(sub.id),
                "challenge_title": challenge.title,
                "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
            }
            for sub, challenge in rows
        ],
    }


@router.get("/{submission_id}")
def get_submission(submission_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")
    assignment = db.get(ChallengeAssignment, submission.assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Assignment not found")

    is_participant = (assignment.user_id == user.id) or (challenge_participant(db, user.id, assignment.challenge_id) and submission.user_id == user.id)
    is_rival_view = challenge_participant(db, user.id, assignment.challenge_id) and submission.user_id != user.id
    if not (is_participant or is_rival_view):
        # also allow if user is in the same group
        if not in_group(db, user.id, assignment.group_id):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view this submission")

    return {
        "id": str(submission.id),
        "challenge_id": str(assignment.challenge_id),
        "assignment_id": str(submission.assignment_id),
        "user_id": str(submission.user_id),
        "username": submission_username(db, submission.user_id),
        "attempt_number": submission.attempt_number,
        "proof_url": submission.proof_url,
        "proof_text": submission.proof_text,
        "proof_type": submission.proof_type,
        "description": submission.description,
        "status": submission.status,
        "submitted_at": submission.submitted_at.isoformat() if submission.submitted_at else None,
    }


def challenge_participant(db: Session, user_id, challenge_id) -> bool:
    challenge = db.get(Challenge, challenge_id)
    if challenge is None:
        return False
    if challenge.challenge_type == "DIRECT_VS":
        return challenge.creator_id == user_id or challenge.target_user_id == user_id
    assignment = db.execute(
        select(ChallengeAssignment).where(ChallengeAssignment.challenge_id == challenge_id, ChallengeAssignment.user_id == user_id)
    ).scalar_one_or_none()
    return assignment is not None


def in_group(db: Session, user_id, group_id) -> bool:
    if not group_id:
        return False
    membership = db.execute(
        select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
    ).scalar_one_or_none()
    return membership is not None


def submission_username(db: Session, user_id) -> str | None:
    u = db.get(User, user_id)
    return (u.display_name or u.username) if u else None


def usernames_by_id(db: Session, user_ids) -> dict:
    """Bulk-load usernames for a list endpoint (one query for the whole page)."""
    ids = set(user_ids)
    if not ids:
        return {}
    rows = db.execute(select(User).where(User.id.in_(ids))).scalars().all()
    return {row.id: (row.display_name or row.username) for row in rows}


@router.get("/challenge/{challenge_id}/submissions")
def list_challenge_submissions(challenge_id: str, user=Depends(get_current_user), db: Session = Depends(get_db)) -> list:
    challenge = db.get(Challenge, challenge_id)
    if challenge is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Challenge not found")

    # Only participants (direct rivals or group members) can view
    is_participant = (
        challenge.challenge_type == "DIRECT_VS" and (challenge.creator_id == user.id or challenge.target_user_id == user.id)
    ) or in_group(db, user.id, challenge.group_id) or challenge_participant(db, user.id, challenge_id)
    if not is_participant:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to view submissions for this challenge")

    submissions = (
        db.execute(
            select(Submission)
            .join(ChallengeAssignment, Submission.assignment_id == ChallengeAssignment.id)
            .where(ChallengeAssignment.challenge_id == challenge_id)
            .order_by(Submission.submitted_at.desc())
        )
        .scalars()
        .all()
    )

    usernames = usernames_by_id(db, [sub.user_id for sub in submissions])
    result = []
    for sub in submissions:
        uname = usernames.get(sub.user_id)
        result.append({
            "id": str(sub.id),
            "challenge_id": challenge_id,
            "user_id": str(sub.user_id),
            "username": uname,
            "proof_url": sub.proof_url,
            "proof_text": sub.proof_text,
            "proof_type": sub.proof_type,
            "description": sub.description,
            "status": sub.status,
            "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
            "is_me": sub.user_id == user.id,
        })
    return result


@router.post("/{submission_id}/reviews")
def review_submission(submission_id: str, payload: dict, user=Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    # Lock the submission so two reviewers cannot both pass the check below.
    submission = db.execute(
        select(Submission).where(Submission.id == submission_id).with_for_update()
    ).scalar_one_or_none()
    if submission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Submission not found")

    if submission.status not in (PENDING_REVIEW,):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Submission already reviewed")

    assignment = db.get(ChallengeAssignment, submission.assignment_id)
    if assignment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assignment not found")

    challenge = db.get(Challenge, assignment.challenge_id)

    if submission.user_id == user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot review your own submission")

    is_authorized = challenge_participant(db, user.id, assignment.challenge_id) or in_group(db, user.id, assignment.group_id)
    if not is_authorized:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to review this submission")

    existing_review = db.execute(
        select(VerificationReview).where(VerificationReview.submission_id == submission.id)
    ).scalar_one_or_none()
    if existing_review is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Submission already reviewed")

    decision = payload.get("decision")
    if decision not in (APPROVED, REJECTED):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Decision must be 'approved' or 'rejected'")

    comments = payload.get("comments") or ""
    review = VerificationReview(
        id=uuid.uuid4(),
        submission_id=submission.id,
        reviewer_id=user.id,
        decision=decision,
        comments=comments,
        reviewed_at=now,
    )

    xp_awarded = 0
    try:
        db.add(review)
        submission.status = decision
        if decision == APPROVED:
            from app.modules.game.services.xp_service import award_xp, maybe_bonus_drop
            from app.modules.game.services.streak_service import apply_streak_record

            base_xp = challenge.base_xp if challenge else 50
            # An assignment pays its XP at most once, even with multiple
            # attempts: skip the award if any attempt already paid out.
            attempt_ids = [
                str(row[0]) for row in db.execute(
                    select(Submission.id).where(
                        Submission.assignment_id == assignment.id
                    )
                ).all()
            ]
            already_paid = bool(
                attempt_ids and db.execute(
                    select(XpTransaction.id).where(
                        XpTransaction.source_type == "SUBMISSION_APPROVE",
                        XpTransaction.source_id.in_(attempt_ids),
                    )
                ).first()
            )
            if not already_paid:
                award = award_xp(
                    db, submission.user_id, base_xp, "SUBMISSION_APPROVE",
                    submission.id, commit=False,
                )
                if award.get("awarded"):
                    xp_awarded = int(award.get("amount") or 0)
                    xp_awarded += maybe_bonus_drop(
                        db, submission.user_id, submission.id, base_xp, commit=False
                    )

            assignment.status = "completed"
            assignment.completed_at = now
            today = today_in_timezone(_user_timezone(db, submission.user_id))
            apply_streak_record(db, submission.user_id, assignment.group_id, today=today)
        db.commit()
    except IntegrityError:
        # The unique review/ledger constraints decide the first valid review.
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Submission already reviewed")

    from app.modules.game.realtime import publish_leaderboard

    publish_leaderboard()

    # Achievements are checked only after the review is committed. A failure
    # here must not undo an already-approved submission.
    try:
        from app.modules.game.services.achievement_service import check_and_unlock_achievements
        check_and_unlock_achievements(db, submission.user_id, "submission_approved")
    except Exception as exc:
        logger.error("Achievement check failed after review: %s", type(exc).__name__)

    return {
        "review_id": str(review.id),
        "submission_id": str(submission.id),
        "decision": decision,
        "comments": comments,
        "xp_awarded": xp_awarded,
    }
