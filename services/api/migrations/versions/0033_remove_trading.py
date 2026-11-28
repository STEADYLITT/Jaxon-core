"""Trading leaves Jackson OS (ADR-072): the trading bots (APEX-7, other bots, indicators,
broker/market-data execution) are a separate project. This removes trading's own data
cleanly and keeps the audit trail intact:

- the Trading department, its floors and its City agents (City events keep their text;
  their link to a removed agent is cleared so nothing dangles);
- Finance & Ops takes the freed lot (slot 11), so the street has no gap;
- trading report artifacts (backtests, paper-account snapshots, futures bars);
- queued/running trading tasks are canceled (finished history stays as history);
- trading AgentSpecs are retired (tasks that ran under them still point at them);
- the trading playbook row; businesses on the trading line are archived (line cleared);
- `trading` is no longer an allowed business line.
Approvals, the ledger, run events and the audit log are never touched.

Revision ID: 0033_remove_trading
Revises: 0032_weekly_plans
Create Date: 2026-11-28
"""

from alembic import op

revision = "0033_remove_trading"
down_revision = "0032_weekly_plans"
branch_labels = None
depends_on = None

KINDS = "('apex7_import','futures_bars','paper_snapshot','paper_order')"
TABLES = ("departments", "floors", "agents", "events", "artifacts", "tasks", "agent_specs",
          "line_playbooks", "businesses")
LINES = ("'rnd','courses','marketing','agency','sales','factory','clips','creators',"
         "'influencers','ecommerce','community','realestate','legal','finance'")


def upgrade() -> None:
    # The owner role is subject to FORCE ROW LEVEL SECURITY: lift it for this cleanup only.
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY")
    op.execute("""
        UPDATE events SET agent_id = NULL WHERE agent_id IN (
          SELECT a.id FROM agents a JOIN departments d ON d.id = a.department_id
          WHERE d.key = 'trading')""")
    op.execute("""
        DELETE FROM agents WHERE department_id IN (
          SELECT id FROM departments WHERE key = 'trading')""")
    op.execute("""
        DELETE FROM floors WHERE department_id IN (
          SELECT id FROM departments WHERE key = 'trading')""")
    op.execute("DELETE FROM departments WHERE key = 'trading'")
    op.execute("UPDATE departments SET slot = 11 WHERE key = 'finance'")
    op.execute("""
        DELETE FROM artifacts WHERE meta->>'type' IN ('backtest','paper_account','futures_bars')
          OR task_id IN (SELECT id FROM tasks WHERE kind IN """ + KINDS + ")")
    op.execute("""
        UPDATE tasks SET status = 'canceled', finished_at = now(),
          error = 'trading moved to its own project'
        WHERE kind IN """ + KINDS + " AND status NOT IN ('succeeded','failed','canceled')")
    op.execute("""
        UPDATE agent_specs SET status = 'retired'
        WHERE role ILIKE 'trading%' OR name IN ('backtest-runner')""")
    op.execute("DELETE FROM line_playbooks WHERE line = 'trading'")
    op.execute("UPDATE businesses SET line = NULL, status = 'archived' WHERE line = 'trading'")
    for t in TABLES:
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    op.drop_constraint("ck_business_line", "businesses")
    op.create_check_constraint("ck_business_line", "businesses",
                               f"line IS NULL OR line IN ({LINES})")


def downgrade() -> None:
    op.drop_constraint("ck_business_line", "businesses")
    op.create_check_constraint("ck_business_line", "businesses",
                               f"line IS NULL OR line IN ({LINES},'trading')")
