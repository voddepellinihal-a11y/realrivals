"""widen xp_transactions.source_id to a string

The XP ledger is keyed by (user_id, source_type, source_id).  Submissions use a
submission UUID as the source, but other sources (routine completions keyed by
routine + calendar day, streaks, achievements) need a composite key that is not
a UUID.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-10

"""
from alembic import op
import sqlalchemy as sa
import sqlalchemy.dialects.postgresql

# revision identifiers, used by Alembic.
revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "xp_transactions",
        "source_id",
        type_=sa.String(length=128),
        existing_type=sa.dialects.postgresql.UUID(as_uuid=True),
        postgresql_using="source_id::text",
    )


def downgrade() -> None:
    # Never delete XP history to make a downgrade fit. Non-UUID source ids are
    # legitimate ledger keys; archive them with the owner before rolling back.
    raise RuntimeError(
        "Cannot automatically downgrade 0016: xp_transactions contains composite "
        "source ids that do not fit a UUID column. Archive/migrate those rows "
        "with the owner first; no rows were deleted."
    )
