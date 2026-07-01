"""Add backend column to vector_records + support room-type vectors."""

from sqlalchemy import text

REVISION = "20260701_04_vector_backend"
DESCRIPTION = "Add vector_records.backend column (hash vs real embedding source)"


def upgrade(conn):
    cols = [row[1] for row in conn.execute(text("PRAGMA table_info(vector_records)")).fetchall()]
    if "backend" not in cols:
        conn.execute(text("ALTER TABLE vector_records ADD COLUMN backend VARCHAR(50) DEFAULT 'hash'"))
        conn.execute(text("UPDATE vector_records SET backend = 'hash' WHERE backend IS NULL"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_vector_records_backend ON vector_records(ref_type, backend)"))
