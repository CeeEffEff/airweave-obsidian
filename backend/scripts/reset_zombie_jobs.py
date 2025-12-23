import asyncio
import sys

from sqlalchemy import text

from airweave.core.shared_models import SyncJobStatus
from airweave.db.session import get_db_context


async def reset_jobs(job_id: str = None):
    async with get_db_context() as session:
        if job_id:
            query = f"SELECT id, status FROM sync_job WHERE id = '{job_id}'"
        else:
            query = f"SELECT id, status FROM sync_job WHERE status = '{SyncJobStatus.RUNNING.value}'"

        print("Checking for zombie jobs...")
        result = await session.execute(text(query))
        jobs = result.all()

        if not jobs:
            print("No jobs found to reset.")
            return

        for job in jobs:
            jid, status = job
            print(f"Resetting job {jid} (current status: {status}) to FAILED...")
            await session.execute(
                text(
                    f"UPDATE sync_job SET status = '{SyncJobStatus.FAILED.value}', error = 'Reset by cleanup script' WHERE id = '{jid}'"
                )
            )

        await session.commit()
        print("Done.")


if __name__ == "__main__":
    jid = sys.argv[1] if len(sys.argv) > 1 else None
    if jid == "--all":
        jid = None
    asyncio.run(reset_jobs(jid))
