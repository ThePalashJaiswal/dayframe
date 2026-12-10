"""Sample tasks for demo mode. Loaded only when the user clicks 'Load sample data'."""
from datetime import date, timedelta

from dayframe.db.repository import Repository
from dayframe.models import Task


def load(repo: Repository, today: date) -> int:
    d = lambda n: today + timedelta(days=n)  # noqa: E731
    samples = [
        Task("Prepare board meeting deck", priority="Critical", category="Meetings", estimated_minutes=180,
             deadline=d(4), description="Quarterly numbers, centre-wise P&L, hiring plan.", source="Manual"),
        Task("Review Lucknow centre performance", priority="High", category="Review", estimated_minutes=60,
             planned_date=d(1), planned_locked=True, source="Manual"),
        Task("Marketing review with agency", priority="Medium", category="Meetings", estimated_minutes=60,
             source="Manual", group_key="marketing"),
        Task("Finalise university partnership proposal", priority="High", category="Planning",
             estimated_minutes=120, deadline=d(6), source="Manual"),
        Task("Follow up with HR on pending hiring", priority="Medium", category="People / HR",
             estimated_minutes=20, needs_followup=True, source="Manual"),
        Task("Approve December marketing spend", priority="Medium", category="Finance", estimated_minutes=20,
             source="Manual", group_key="marketing"),
        Task("Weekly MIS review", priority="Medium", category="Reporting", estimated_minutes=45,
             is_recurring=True, recurrence_rule="weekly", source="Manual"),
        Task("Clean up shared drive folders", priority="Low", category="Admin", estimated_minutes=30,
             delegable=True, source="Manual"),
    ]
    ids = [repo.add_task(t, actor="system", batch_id="sample") for t in samples]
    # board deck depends on the Lucknow review numbers
    repo.update(ids[0], {"dependencies": [ids[1]]}, actor="system", batch_id="sample")
    return len(ids)
