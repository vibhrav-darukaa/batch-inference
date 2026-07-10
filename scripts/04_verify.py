"""Show that the three outputs landed for the most recent inference rows.

Run (from the service dir):
  DATABASE_URL=postgresql+asyncpg://postgres:admin@localhost:5432/mrv_database_local \
  /path/to/Product_backend/venv/bin/python scripts/04_verify.py
"""

import asyncio

from sqlalchemy import text

from app.db import session_scope


async def main():
    async with session_scope() as db:
        rows = (
            await db.execute(
                text(
                    "select f.name, f.status, "
                    "(i.data is not null) as has_data, "
                    "(i.acoustic_indices is not null) as has_indices, "
                    "(i.spectrogram_url is not null) as has_spectro, "
                    "i.spectrogram_url "
                    "from inference i join files f on f.file_id = i.file_id "
                    "order by i.created_at desc limit 30"
                )
            )
        ).all()

    if not rows:
        print("No inference rows yet.")
        return

    print(f"{'file':<26} {'status':<11} data  indices  spectro  spectrogram_url")
    print("-" * 100)
    for name, status, has_data, has_idx, has_sp, url in rows:
        print(
            f"{name:<26} {status:<11} "
            f"{str(has_data):<5} {str(has_idx):<8} {str(has_sp):<8} {url or ''}"
        )
    ok = sum(1 for r in rows if r[2] and r[3] and r[4])
    print(f"\n{ok}/{len(rows)} rows have all three outputs (data + acoustic_indices + spectrogram_url).")


if __name__ == "__main__":
    asyncio.run(main())
