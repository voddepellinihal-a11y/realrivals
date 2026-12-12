"""one submission row per assignment attempt

Attempts are explicit: a user may submit more than once for an assignment, but
each (assignment_id, attempt_number) pair is unique. Existing rows are
renumbered by submission time; no rows are deleted. XP is still paid at most
once per assignment by the review endpoint.

Revision ID: 0017
Revises: 0016
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE submissions AS s SET attempt_number = ranked.rn "
        "FROM (SELECT id, ROW_NUMBER() OVER ("
        "PARTITION BY assignment_id ORDER BY submitted_at ASC, id ASC"
        ") AS rn FROM submissions) AS ranked "
        "WHERE s.id = ranked.id"
    )
    op.create_unique_constraint(
        "uq_submission_assignment_attempt", "submissions",
        ["assignment_id", "attempt_number"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_submission_assignment_attempt", "submissions", type_="unique")
