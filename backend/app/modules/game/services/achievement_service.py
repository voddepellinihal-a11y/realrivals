import uuid
from datetime import datetime, timezone

from sqlalchemy import distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.achievement import Achievement, UserAchievement
from app.models.submission import Submission
from app.models.user import User
from app.models.verification_review import VerificationReview
from app.models.xp_transaction import XpTransaction
from .xp_service import award_xp


DEFAULT_ACHIEVEMENTS = [
    {"slug": "first_submission", "title": "First Step", "description": "Complete your first challenge", "category": "milestone", "condition_type": "FIRST_SUBMISSION", "condition_value": 1, "xp_reward": 50},
    {"slug": "streak_3", "title": "Getting Started", "description": "Reach a 3-day streak", "category": "streak", "condition_type": "STREAK_X", "condition_value": 3, "xp_reward": 30},
    {"slug": "streak_7", "title": "Week Warrior", "description": "Reach a 7-day streak", "category": "streak", "condition_type": "STREAK_X", "condition_value": 7, "xp_reward": 100},
    {"slug": "streak_30", "title": "Monthly Master", "description": "Reach a 30-day streak", "category": "streak", "condition_type": "STREAK_X", "condition_value": 30, "xp_reward": 500},
    {"slug": "xp_1000", "title": "Rising Star", "description": "Earn 1,000 lifetime XP", "category": "xp", "condition_type": "XP_MILESTONE", "condition_value": 1000, "xp_reward": 100},
    {"slug": "xp_5000", "title": "Champion", "description": "Earn 5,000 lifetime XP", "category": "xp", "condition_type": "XP_MILESTONE", "condition_value": 5000, "xp_reward": 250},
    {"slug": "xp_10000", "title": "Legend", "description": "Earn 10,000 lifetime XP", "category": "xp", "condition_type": "XP_MILESTONE", "condition_value": 10000, "xp_reward": 500},
    {"slug": "routine_master", "title": "Routine Master", "description": "Complete 50 routines", "category": "routine", "condition_type": "ROUTINE_MASTER", "condition_value": 50, "xp_reward": 200},
    {"slug": "syllabus_week_starter", "title": "Syllabus Week Starter", "description": "Earn 100 lifetime XP", "category": "campus", "condition_type": "XP_MILESTONE", "condition_value": 100, "xp_reward": 25},
    {"slug": "midterm_survivor", "title": "Midterm Survivor", "description": "Earn 1,000 lifetime XP", "category": "campus", "condition_type": "XP_MILESTONE", "condition_value": 1000, "xp_reward": 100},
    {"slug": "finals_finisher", "title": "Finals Finisher", "description": "Earn 5,000 lifetime XP", "category": "campus", "condition_type": "XP_MILESTONE", "condition_value": 5000, "xp_reward": 250},
]


def seed_achievements(db: Session):
    """Seed default achievements if they don't exist."""
    for ach in DEFAULT_ACHIEVEMENTS:
        existing = db.execute(
            select(Achievement).where(Achievement.slug == ach["slug"])
        ).scalar_one_or_none()
        if existing is None:
            db.add(Achievement(
                id=uuid.uuid4(),
                slug=ach["slug"],
                name=ach["title"],
                title=ach["title"],
                description=ach["description"],
                category=ach["category"],
                condition_type=ach["condition_type"],
                condition_value=ach["condition_value"],
                xp_reward=ach["xp_reward"],
                icon_url="",
                condition_config={},
                asset_url="",
            ))
    db.commit()


def should_unlock(achievement, user, trigger_event: str, approved_count, routine_days) -> bool:
    """Pure condition check over authoritative state.

    ``trigger_event`` is kept for callers and logs; a condition is re-evaluated
    on every event so a late XP/streak update can still unlock an achievement.
    """
    condition = achievement.condition_type
    target = achievement.condition_value or 0
    if condition == "FIRST_SUBMISSION":
        return (approved_count or 0) >= max(1, target)
    if condition == "STREAK_X":
        return (user.current_streak or 0) >= target
    if condition == "XP_MILESTONE":
        return (user.lifetime_xp or 0) >= target
    if condition == "ROUTINE_MASTER":
        return (routine_days or 0) >= target
    return False


def _approved_count(db: Session, user_id) -> int:
    return db.execute(
        select(func.count())
        .select_from(Submission)
        .join(VerificationReview, VerificationReview.submission_id == Submission.id)
        .where(Submission.user_id == user_id, VerificationReview.decision == "approved")
    ).scalar() or 0


def _routine_days(db: Session, user_id) -> int:
    return db.execute(
        select(func.count(distinct(XpTransaction.source_id)))
        .where(XpTransaction.user_id == user_id,
               XpTransaction.source_type == "ROUTINE_COMPLETE")
    ).scalar() or 0


def check_and_unlock_achievements(db: Session, user_id, trigger_event: str) -> list:
    """Unlock any newly earned achievements and pay their reward once."""
    user = db.get(User, user_id)
    if user is None:
        return []

    achievements = db.execute(select(Achievement)).scalars().all()
    unlocked_ids = set(
        db.execute(
            select(UserAchievement.achievement_id).where(UserAchievement.user_id == user_id)
        ).scalars().all()
    )

    approved_count = None
    routine_days = None
    unlocked = []
    for ach in achievements:
        if ach.id in unlocked_ids:
            continue
        if ach.condition_type == "FIRST_SUBMISSION" and approved_count is None:
            approved_count = _approved_count(db, user_id)
        if ach.condition_type == "ROUTINE_MASTER" and routine_days is None:
            routine_days = _routine_days(db, user_id)

        if not should_unlock(ach, user, trigger_event, approved_count, routine_days):
            continue

        db.add(UserAchievement(
            id=uuid.uuid4(),
            user_id=user_id,
            achievement_id=ach.id,
            unlocked_at=datetime.now(timezone.utc),
        ))
        try:
            db.flush()  # unique (user_id, achievement_id) decides a concurrent unlock
        except IntegrityError:
            db.rollback()
            continue
        unlocked_ids.add(ach.id)
        if ach.xp_reward > 0:
            award_xp(db, user_id, ach.xp_reward, "ACHIEVEMENT_UNLOCK", str(ach.id), commit=False)
        unlocked.append({"slug": ach.slug, "title": ach.title, "xp_reward": ach.xp_reward})

    db.commit()
    return unlocked
