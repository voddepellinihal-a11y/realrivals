"""one streak row per user and group

Revision ID: 0019
Revises: 0018

Note: PostgreSQL treats NULLs as distinct in a unique constraint, so multiple
rows with group_id NULL are still possible. Group streaks (the rows written by
proof approval) always have a group_id; aggregate streaks live on the users row.
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        bind = op.get_bind()
        duplicates = bind.execute(sa.text(
            "SELECT user_id, group_id, COUNT(*) AS n FROM streaks "
            "GROUP BY user_id, group_id HAVING COUNT(*) > 1"
        )).fetchall()
        if duplicates:
            raise RuntimeError(
                "Cannot add uq_streak_user_group: duplicate streak rows found for "
                f"{len(duplicates)} user/group pairs. Reconcile with the owner first; "
                "no rows were deleted."
            )
    op.create_unique_constraint("uq_streak_user_group", "streaks", ["user_id", "group_id"])


def downgrade() -> None:
    op.drop_constraint("uq_streak_user_group", "streaks", type_="unique")
