"""Hotel identity verification v2 initial schema.

Revision ID: 20261001_0001
Revises:
Create Date: 2026-10-01
"""
from alembic import op

from src.db.models import Base

revision = "20261001_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    raise RuntimeError("Destructive downgrade is intentionally disabled for the production identity schema")
