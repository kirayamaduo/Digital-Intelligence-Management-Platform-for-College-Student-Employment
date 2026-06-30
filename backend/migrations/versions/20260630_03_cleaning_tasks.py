"""Create cleaning task queue."""

from sqlalchemy import text

REVISION = "20260630_03_cleaning_tasks"
DESCRIPTION = "Create cleaning task queue"


def upgrade(conn):
    conn.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS cleaning_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id INTEGER NULL,
                task_id INTEGER NULL,
                data_type VARCHAR(40) DEFAULT 'unknown',
                title VARCHAR(200) NOT NULL,
                reason TEXT DEFAULT '',
                status VARCHAR(30) DEFAULT 'pending',
                priority VARCHAR(20) DEFAULT 'normal',
                sample_count INTEGER DEFAULT 0,
                samples JSON DEFAULT '[]',
                recommended_workflow VARCHAR(100) DEFAULT '',
                created_at DATETIME,
                updated_at DATETIME,
                FOREIGN KEY(source_id) REFERENCES data_sources(id),
                FOREIGN KEY(task_id) REFERENCES collection_tasks(id)
            )
            """
        )
    )
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_cleaning_tasks_status ON cleaning_tasks(status)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS idx_cleaning_tasks_type ON cleaning_tasks(data_type)"))
