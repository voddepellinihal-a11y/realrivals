import hashlib
from datetime import datetime, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.xp_transaction import XpTransaction
from app.modules.game.realtime import publish_leaderboard
from .level_service import calculate_level


def bonus_amount_for(submission_id, base_xp: int) -> int:
    """Deterministic crit bonus: same submission always rolls the same way."""
    digest = hashlib.sha256(str(submission_id).encode("utf-8")).hexdigest()
    if int(digest[:8], 16) % 100 < 15:
        return max(1, int(base_xp) // 2)
    return 0


def maybe_bonus_drop(db: Session, user_id, submission_id, base_xp: int, commit: bool = False) -> int:
    """Pay the crit bonus (if rolled) as its own auditable ledger entry."""
    bonus = bonus_amount_for(submission_id, base_xp)
    if bonus <= 0:
        return 0
    result = award_xp(db, user_id, bonus, "BONUS_CRIT", f"{submission_id}:crit", commit=commit)
    return bonus if result.get("awarded") else 0


def award_xp(db: Session, user_id, amount: int, source_type: str, source_id, commit: bool = True) -> dict:
    """Award XP once for a ledger key.

    The balance is incremented with a SQL expression, never with an unlocked
    ORM read-modify-write, so two concurrent awards cannot overwrite each
    other. The unique ledger constraint makes a repeated award a no-op.
    ``commit=False`` lets a caller keep the ledger write in a larger
    transaction; the caller then owns the commit.
    """
    source_id = str(source_id)

    existing = db.execute(
        select(XpTransaction).where(
            XpTransaction.user_id == user_id,
            XpTransaction.source_type == source_type,
            XpTransaction.source_id == source_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return {
            "awarded": False,
            "reason": "already_awarded",
            "transaction_id": str(existing.id),
            "amount": existing.amount,
        }

    user = db.get(User, user_id)
    if user is None:
        return {"awarded": False, "reason": "user_not_found"}

    old_level = user.level
    projected_xp = (user.lifetime_xp or 0) + amount
    projected_season = (user.season_xp or 0) + amount

    txn = XpTransaction(
        id=uuid.uuid4(),
        user_id=user_id,
        amount=amount,
        source_type=source_type,
        source_id=source_id,
        created_at=datetime.now(timezone.utc),
    )
    db.add(txn)
    # Database-side increment: no lost update when two reviewers award at once.
    user.lifetime_xp = User.lifetime_xp + amount
    user.season_xp = User.season_xp + amount
    user.level = calculate_level(projected_xp)

    try:
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        if commit:
            db.rollback()
        existing = db.execute(
            select(XpTransaction).where(
                XpTransaction.user_id == user_id,
                XpTransaction.source_type == source_type,
                XpTransaction.source_id == source_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return {
                "awarded": False,
                "reason": "already_awarded",
                "transaction_id": str(existing.id),
                "amount": existing.amount,
            }
        raise

    new_level = user.level
    if commit:
        publish_leaderboard()
    return {
        "awarded": True,
        "amount": amount,
        "transaction_id": str(txn.id),
        "old_level": old_level,
        "new_level": new_level,
        "leveled_up": new_level > old_level,
        "lifetime_xp": projected_xp,
        "season_xp": projected_season,
    }
