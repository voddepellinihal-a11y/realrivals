"""one final review per submission

Revision ID: 0018
Revises: 0017
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        bind = op.get_bind()
        duplicates = bind.execute(sa.text(
            "SELECT submission_id, COUNT(*) AS n FROM verification_reviews "
            "GROUP BY submission_id HAVING COUNT(*) > 1"
        )).fetchall()
        if duplicates:
            raise RuntimeError(
                "Cannot add uq_review_submission: existing duplicate reviews found "
                f"for {len(duplicates)} submissions. Reconcile with the owner first; "
                "no rows were deleted."
            )
    op.create_unique_constraint("uq_review_submission", "verification_reviews", ["submission_id"])


def downgrade() -> None:
    op.drop_constraint("uq_review_submission", "verification_reviews", type_="unique")
