"""Alembic migration script template"""
revision = "001"
down_revision = None
branch_labels = None
depends_on = None

from alembic import op
import sqlalchemy as sa


def upgrade() -> None:
    # Initial schema - tables are created by SQLAlchemy models
    # This is a placeholder; actual tables are auto-created by init_db()
    pass


def downgrade() -> None:
    pass
