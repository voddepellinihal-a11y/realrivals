"""one submission per assignment and user

Revision ID: 0017
Revises: 0016
"""
from alembic import context, op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode():
        bind = op.get_bind()
        duplicates = bind.execute(sa.text(
            "SELECT assignment_id, user_id, COUNT(*) AS n FROM submissions "
            "GROUP BY assignment_id, user_id HAVING COUNT(*) > 1"
        )).fetchall()
        if duplicates:
            raise RuntimeError(
                "Cannot add uq_submission_assignment_user: existing duplicate rows "
                f"found for {len(duplicates)} assignment/user pairs. Reconcile them "
                "with the owner before applying this migration; no rows were deleted."
            )
    op.create_unique_constraint(
        "uq_submission_assignment_user", "submissions", ["assignment_id", "user_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_submission_assignment_user", "submissions", type_="unique")
