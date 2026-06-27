"""为已有岗位回填区县字段（幂等，可重复执行）。"""
import sqlite3
from pathlib import Path

from app.data.china_regions import CITY_DISTRICTS

DB = Path(__file__).resolve().parent / "career_platform.db"


def main():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    updated = 0
    for city, districts in CITY_DISTRICTS.items():
        rows = cur.execute(
            "SELECT id FROM dwd_job_posts WHERE city=? AND (district IS NULL OR district='')",
            (city,),
        ).fetchall()
        for i, (jid,) in enumerate(rows):
            d = districts[i % len(districts)]
            cur.execute("UPDATE dwd_job_posts SET district=? WHERE id=?", (d, jid))
            updated += 1
    conn.commit()
    conn.close()
    print(f"✅ 已回填区县 {updated} 条")


if __name__ == "__main__":
    main()
