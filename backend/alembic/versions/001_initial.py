"""Initial schema from SQLAlchemy models."""
revision = "001"
down_revision = None
branch_labels = None
depends_on = None

from alembic import op

from app.db.database import Base
from app.models import models  # noqa: F401 - register model metadata


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
