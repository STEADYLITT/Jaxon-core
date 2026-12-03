"""ADR-072: migration 0033 removes trading's own data cleanly (no orphans) and leaves the
audit trail (runs, finished tasks, approvals, ledger, audit log) alone. Run on its own
database: upgrade to 0032, add trading rows the old code wrote, upgrade to head."""

import os
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from jackson_api.models import Agent as CityAgent
from jackson_api.models import (
    AgentSpec,
    Artifact,
    Business,
    Department,
    Event,
    Floor,
    LinePlaybook,
    Task,
    Tenant,
    User,
    WorkflowRun,
)

API_DIR = Path(__file__).resolve().parents[1]


def test_trading_rows_are_removed_and_history_stays():
    admin_url = os.environ["JACKSON_TEST_ADMIN_URL"]
    name = f"jackson_mig_{uuid.uuid4().hex[:8]}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(admin_url).set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.attributes["url"] = url
    try:
        command.upgrade(cfg, "0032_weekly_plans")
        eng = create_engine(url)
        with Session(eng) as db:
            t = Tenant(name="T")
            u = User(auth_subject="owner-x", email="o@x.example", display_name="O")
            db.add_all([t, u])
            db.flush()
            # Core insert of only the columns 0032 had (businesses.sells_on came in 0037).
            apex_id, keep_id = uuid.uuid4(), uuid.uuid4()
            db.execute(insert(Business.__table__).values([
                {"id": apex_id, "tenant_id": t.id, "name": "APEX-7", "kind": "trading_research",
                 "line": "trading", "status": "active", "autonomy_level": 1},
                {"id": keep_id, "tenant_id": t.id, "name": "Replay Trainer", "kind": "x",
                 "line": "courses", "status": "active", "autonomy_level": 1}]))
            dep = Department(tenant_id=t.id, key="trading", name="Trading", color="#fff",
                             slot=11)
            fin = Department(tenant_id=t.id, key="finance", name="Finance", color="#fff",
                             slot=14)
            db.add_all([dep, fin])
            db.flush()
            fl = Floor(tenant_id=t.id, department_id=dep.id, key="backtests", name="B", level=1)
            db.add(fl)
            db.flush()
            ag = CityAgent(tenant_id=t.id, key="paper_order", name="Paper Trader", role="x",
                           task_kind="paper_order", department_id=dep.id, floor_id=fl.id)
            db.add(ag)
            # Core insert of only the columns 0032 had (the ORM would also write newer ones).
            run_id = uuid.uuid4()
            db.execute(insert(WorkflowRun.__table__).values(
                id=run_id, tenant_id=t.id, business_id=apex_id, requested_by=u.id,
                command_type="EXECUTE", objective="bt", idempotency_key="k1",
                request_hash="h", status="running"))
            done = Task(tenant_id=t.id, run_id=run_id, sequence=0, kind="apex7_import",
                        title="import", status="succeeded", input={})
            queued = Task(tenant_id=t.id, run_id=run_id, sequence=1, kind="paper_order",
                          title="order", status="queued", input={})
            db.add_all([done, queued])
            db.flush()
            db.add(Event(tenant_id=t.id, type="task.completed", agent_id=ag.id,
                         task_id=done.id, run_id=run_id, payload={"title": "import"}))
            db.add(Artifact(tenant_id=t.id, run_id=run_id, task_id=done.id, kind="report",
                            content_type="application/json", size_bytes=1, sha256="0" * 64,
                            storage_key="k", meta={"type": "backtest"}))
            db.add(AgentSpec(tenant_id=t.id, name="backtest-runner", version=1,
                             role="trading: backtests", objective="o", instructions="i",
                             model_profile="standard", allowed_tools=[],
                             budget_cents_per_run=0, status="draft", created_by="jackson"))
            db.add(LinePlaybook(tenant_id=t.id, line="trading", version=1, body={},
                                budget_monthly_cents=0))
            db.commit()
            tid = t.id

        command.upgrade(cfg, "head")
        with Session(eng) as db:
            n = lambda q: db.scalar(q)  # noqa: E731
            assert n(select(func.count()).select_from(Department).where(
                Department.key == "trading")) == 0
            assert n(select(func.count()).select_from(Floor)) == 0
            assert n(select(func.count()).select_from(CityAgent)) == 0
            assert n(select(Department.slot).where(Department.key == "finance")) == 11
            ev = db.scalar(select(Event))
            assert ev is not None and ev.agent_id is None  # the feed line stays, unlinked
            assert n(select(func.count()).select_from(Artifact)) == 0
            kinds = dict(db.execute(select(Task.kind, Task.status)).all())
            assert kinds == {"apex7_import": "succeeded", "paper_order": "canceled"}
            assert n(select(AgentSpec.status)) == "retired"
            assert n(select(func.count()).select_from(LinePlaybook)) == 0
            biz = dict(db.execute(select(Business.name, Business.line)).all())
            assert biz == {"APEX-7": None, "Replay Trainer": "courses"}
            assert n(select(Business.status).where(Business.name == "APEX-7")) == "archived"
            assert n(select(func.count()).select_from(WorkflowRun)) == 1  # history stays
            assert tid
        eng.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
