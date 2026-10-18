"""Weekly application cap, counted from what the agent has actually committed to.

A job counts once it has an approved approval or any non-failed action in the last
7 days, so in-flight and retried applications can never exceed the cap.
"""
from . import db


def used(profile_id: str, exclude_job: str | None = None) -> int:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT job_id FROM actions
               WHERE profile_id = ? AND state != 'failed' AND julianday(created_at) >= julianday('now', '-7 days')
               UNION
               SELECT job_id FROM approvals
               WHERE profile_id = ? AND status = 'approved' AND julianday(decided_at) >= julianday('now', '-7 days')
                 AND approval_id NOT IN (SELECT approval_id FROM actions WHERE state = 'failed')""",
            (profile_id, profile_id),
        ).fetchall()
    return len({r["job_id"] for r in rows} - {exclude_job})


def remaining(profile_id: str, weekly_cap: int, exclude_job: str | None = None) -> int:
    return max(weekly_cap - used(profile_id, exclude_job), 0)
