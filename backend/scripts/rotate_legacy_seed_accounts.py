#!/usr/bin/env python
"""One-time, dry-run-by-default cleanup for legacy public seed credentials.

This script is intentionally narrow:
* it only changes rows whose password hash exactly matches the known legacy
  seed hash;
* it disables the five legacy demo users;
* it rotates the legacy administrator from ``NEW_ADMIN_PASSWORD``;
* every applied account change increments ``auth_revision``.

Run after the auth-revision migration:
    python scripts/rotate_legacy_seed_accounts.py
    NEW_ADMIN_PASSWORD='...' python scripts/rotate_legacy_seed_accounts.py --apply
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from pathlib import Path

# Exact bcrypt outputs shipped by the historical seed.  No plaintext password
# is retained or printed.
LEGACY_ADMIN_HASH = (
    "$2b$12$1/Df4BZbqf7Bh.Cj2Ux1GeonEHpftlPUWDiuaqRQO0XsssDqYCQEy"
)
LEGACY_DEMO_HASH = (
    "$2b$12$wgL.w7wufZjoKMY5NT/jJ.spCR4vrKzSVmT6Td9WBLBUyKxWw7AIa"
)
LEGACY_DEMO_USERS = ("zhangsan", "lisi", "wangwu", "zhaoliu", "sunqi")


def database_path() -> Path:
    url = os.environ.get(
        "DATABASE_URL",
        "sqlite+aiosqlite:///./career_platform.db",
    )
    if "sqlite" not in url or "///" not in url:
        raise RuntimeError("此一次性脚本仅支持当前部署使用的 SQLite DATABASE_URL")
    raw_path = url.split("///", 1)[1].split("?", 1)[0]
    path = Path(raw_path)
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[1] / path
    return path


def rotate_legacy_accounts(
    path: Path,
    *,
    apply: bool,
    admin_username: str,
    new_admin_password: str | None,
) -> dict[str, int]:
    if not path.is_file():
        raise RuntimeError(f"数据库不存在：{path}")
    if apply and len(new_admin_password or "") < 16:
        raise RuntimeError("应用变更必须通过 NEW_ADMIN_PASSWORD 提供至少 16 位的新管理员密码")

    new_hash = None
    if apply:
        from app.core.security import hash_password

        new_hash = hash_password(new_admin_password or "")

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "auth_revision" not in columns:
            raise RuntimeError("users.auth_revision 尚不存在，请先运行数据库迁移")

        connection.execute("BEGIN IMMEDIATE")
        admin = connection.execute(
            """
            SELECT id FROM users
            WHERE username = ? AND UPPER(role) = 'ADMIN' AND hashed_password = ?
            """,
            (admin_username, LEGACY_ADMIN_HASH),
        ).fetchone()
        legacy_demo_ids = [
            row["id"]
            for row in connection.execute(
                f"""
                SELECT id FROM users
                WHERE username IN ({','.join('?' for _ in LEGACY_DEMO_USERS)})
                  AND hashed_password = ?
                  AND UPPER(status) != 'DISABLED'
                """,
                (*LEGACY_DEMO_USERS, LEGACY_DEMO_HASH),
            ).fetchall()
        ]
        report = {
            "admin_to_rotate": 1 if admin else 0,
            "demo_users_to_disable": len(legacy_demo_ids),
        }

        if apply:
            if admin:
                connection.execute(
                    """
                    UPDATE users
                    SET hashed_password = ?,
                        auth_revision = COALESCE(auth_revision, 0) + 1,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND hashed_password = ?
                    """,
                    (new_hash, admin["id"], LEGACY_ADMIN_HASH),
                )
            if legacy_demo_ids:
                connection.execute(
                    f"""
                    UPDATE users
                    SET status = 'DISABLED',
                        auth_revision = COALESCE(auth_revision, 0) + 1,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id IN ({','.join('?' for _ in legacy_demo_ids)})
                      AND hashed_password = ?
                      AND UPPER(status) != 'DISABLED'
                    """,
                    (*legacy_demo_ids, LEGACY_DEMO_HASH),
                )
            connection.commit()
        else:
            connection.rollback()
        return report
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="清理历史公开 seed 凭据（默认仅 dry-run）"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="显式应用；省略时只检查，不写数据库",
    )
    args = parser.parse_args()
    report = rotate_legacy_accounts(
        database_path(),
        apply=args.apply,
        admin_username=os.environ.get("SEED_ADMIN_USERNAME", "admin").strip(),
        new_admin_password=os.environ.get("NEW_ADMIN_PASSWORD"),
    )
    mode = "已应用" if args.apply else "dry-run"
    print(
        f"{mode}：管理员待轮换 {report['admin_to_rotate']}，"
        f"演示账号待禁用 {report['demo_users_to_disable']}；未输出任何密码"
    )


if __name__ == "__main__":
    main()
