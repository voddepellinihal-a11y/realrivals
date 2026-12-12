"""add users.avatar_image for phone-uploaded profile pictures

Revision ID: 0021
Revises: 0020
"""
from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("avatar_image", sa.LargeBinary, nullable=True))
    op.add_column("users", sa.Column("avatar_content_type", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "avatar_content_type")
    op.drop_column("users", "avatar_image")
