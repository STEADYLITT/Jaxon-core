"""Cancel from the monitor (City V3 part 6, ADR-117).

Clicking an agent's monitor in the City shows its live task; "Cancel this task" never
cancels directly. It files a real approval ("Cancel run ..."), a production change, which
Steady decides in the inbox like any other. Approve: the run stops (every unfinished task
is canceled) and the request is marked done. Reject: nothing changes on the target run.
No new agent or worker step: the request is a Jaxon Planner task that waits for the yes.
"""

import uuid

from sqlalchemy import select

from .models import Approval, Task, WorkflowRun
from .policy import Action, Category
from .runs import TERMINAL_TASK_STATES, CommandError, TaskState, create_run, transition

KEY = "cancel_run"


def action_for(target: WorkflowRun) -> Action:
    return Action(Category.PRODUCTION_CHANGE,
                  f"Cancel run \u201c{target.objective[:200]}\u201d ({target.command_type}, "
                  f"run {str(target.id)[:8]}): every unfinished task in it stops.")


def request(db, tenant_id, user_id, target: WorkflowRun) -> tuple[WorkflowRun, Approval]:
    """File the cancel request and its pending approval (caller commits)."""
    from . import city

    if TaskState(target.status) in TERMINAL_TASK_STATES:
        raise CommandError(409, "run_finished", f"run is already {target.status}")
    pending = db.scalar(select(Approval).join(Task, Task.id == Approval.task_id).where(
        Approval.tenant_id == tenant_id, Approval.status == "pending",
        Task.input[KEY].as_string() == str(target.id)))
    if pending is not None:
        raise CommandError(409, "already_requested", "a cancel request for this run is "
                           "already waiting in your inbox")
    run, _ = create_run(db, tenant_id, user_id, {
        "type": "PLAN", "objective": f"Cancel: {target.objective[:180]}",
        "idempotency_key": f"cancel-{target.id}-{uuid.uuid4().hex[:8]}"},
        first_task={"kind": "plan", "title": "Cancel request from the monitor",
                    "input": {KEY: str(target.id)}, "tool_scope": []})
    task = db.scalar(select(Task).where(Task.run_id == run.id))
    transition(db, run, TaskState.RUNNING)
    transition(db, run, TaskState.WAITING_APPROVAL)
    task.status = TaskState.WAITING_APPROVAL.value
    act = action_for(target)
    ap = Approval(tenant_id=tenant_id, run_id=run.id, task_id=task.id,
                  category=act.category.value, description=act.description, amount_cents=0,
                  fingerprint=act.fingerprint(task.id),
                  reason="you asked to cancel this from the agent's monitor; stopping work "
                         "is a production change, so it waits for your yes")
    db.add(ap)
    db.flush()
    a = city.agent_for_task(db, task)
    city.emit(db, tenant_id, "approval.requested", from_=city.address(a), to=("ceo", "steady"),
              run_id=run.id, task_id=task.id, agent_id=a.id,
              payload={"question": act.description, "category": act.category.value,
                       "reason": ap.reason, "approval_id": str(ap.id)})
    return run, ap


def on_approved(db, approval: Approval, task: Task, run: WorkflowRun, user_id) -> bool:
    """Called by decide_approval for an approved cancel request. True if handled."""
    from .runs import CommandType, control_run

    tid = (task.input or {}).get(KEY)
    if not tid:
        return False
    target = db.get(WorkflowRun, uuid.UUID(tid))
    note = "already finished"
    if target is not None and target.tenant_id == run.tenant_id and \
            TaskState(target.status) not in TERMINAL_TASK_STATES:
        control_run(db, target, CommandType.STOP, user_id)
        note = "canceled"
    task.status = TaskState.SUCCEEDED.value
    task.output = {"target_run": tid, "result": note}
    transition(db, run, TaskState.RUNNING)
    transition(db, run, TaskState.SUCCEEDED)
    return True
