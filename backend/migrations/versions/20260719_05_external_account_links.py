"""Create the non-destructive website-to-CareerLoop account mapping."""

from sqlalchemy import text

REVISION = "20260719_05_external_account_links"
DESCRIPTION = "Add external_account_links for server-verified CareerLoop account binding"


def upgrade(conn):
    conn.execute(text(
        """
        CREATE TABLE IF NOT EXISTS external_account_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_user_id INTEGER NOT NULL,
            provider VARCHAR(40) NOT NULL DEFAULT 'careerloop',
            external_user_id VARCHAR(120) NOT NULL,
            external_display_name VARCHAR(100) DEFAULT '',
            linked_at DATETIME NOT NULL,
            verified_at DATETIME NOT NULL,
            last_sync_at DATETIME,
            updated_at DATETIME NOT NULL,
            CONSTRAINT fk_external_link_website_user
                FOREIGN KEY (website_user_id) REFERENCES users(id) ON DELETE CASCADE,
            CONSTRAINT uq_external_link_website_provider
                UNIQUE (website_user_id, provider),
            CONSTRAINT uq_external_link_provider_user
                UNIQUE (provider, external_user_id)
        )
        """
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS idx_external_link_website_user "
        "ON external_account_links(website_user_id)"
    ))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS idx_external_link_provider_user "
        "ON external_account_links(provider, external_user_id)"
    ))
