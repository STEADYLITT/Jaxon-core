"""ADR-143: searchable run history with summaries from real rows (the Hermes pattern)."""

from conftest import auth
from sqlalchemy import select

from jackson_api.db import bind_tenant
from jackson_api.models import Business, Task, User, WorkflowRun


def run(owner_db, world, objective, status, tasks, business=None):
    bind_tenant(owner_db, world.tenant_a)
    uid = owner_db.scalar(select(User.id).where(User.auth_subject == world.alice))
    r = WorkflowRun(tenant_id=world.tenant_a, requested_by=uid, command_type="EXECUTE",
                    objective=objective, idempotency_key=objective, request_hash="h" * 64,
                    status=status, business_id=business)
    owner_db.add(r)
    owner_db.flush()
    for i, (title, st, out, err) in enumerate(tasks):
        owner_db.add(Task(tenant_id=world.tenant_a, run_id=r.id, sequence=i, kind="x",
                          title=title, status=st, output=out, error=err))
    owner_db.commit()
    return r.id


def hist(client, world, make_token, **params):
    return client.get(f"/tenants/{world.tenant_a}/app/history",
                      headers=auth(make_token, world.alice), params=params).json()


def test_summaries_come_from_the_real_rows(client, world, make_token, owner_db):
    run(owner_db, world, "Draft a week of STU posts", "succeeded",
        [("Draft posts", "succeeded", {"summary": "7 STU post drafts for the week"}, None)])
    run(owner_db, world, "Publish the landing page", "failed",
        [("Build", "succeeded", {"summary": "page built"}, None),
         ("Deploy", "failed", None, "Netlify refused: no token")])
    run(owner_db, world, "Buy grip samples", "waiting_approval",
        [("Buy", "waiting_approval", None, None)])
    h = hist(client, world, make_token)
    assert h["count"] == 3
    by = {r["objective"]: r for r in h["runs"]}
    assert by["Draft a week of STU posts"]["summary"] == (
        "Done. 1 of 1 step(s) done. Result: 7 STU post drafts for the week.")
    s = by["Publish the landing page"]["summary"]
    assert s.startswith("Failed. 1 of 2 step(s) done, 1 failed.")
    assert "Problem: Netlify refused: no token." in s
    assert "Needs your yes: Buy." in by["Buy grip samples"]["summary"]


def test_search_matches_every_word_across_objective_steps_results_errors_company(
        client, world, make_token, owner_db):
    bind_tenant(owner_db, world.tenant_a)
    b = Business(tenant_id=world.tenant_a, name="Steady Trades University", kind="education")
    owner_db.add(b)
    owner_db.commit()
    run(owner_db, world, "Weekly plan", "succeeded",
        [("Draft posts", "succeeded", {"summary": "7 post drafts"}, None)], business=b.id)
    run(owner_db, world, "Publish the landing page", "failed",
        [("Deploy", "failed", None, "Netlify refused: no token")])
    run(owner_db, world, "100% off coupon_test", "succeeded", [])
    assert [r["objective"] for r in hist(client, world, make_token, q="netlify")["runs"]] == [
        "Publish the landing page"]  # matched in an error
    assert [r["objective"] for r in hist(client, world, make_token, q="post drafts")["runs"]] \
        == ["Weekly plan"]  # matched in a result
    r = hist(client, world, make_token, q="trades weekly")["runs"]
    assert [x["objective"] for x in r] == ["Weekly plan"]  # company + objective, both words
    assert r[0]["company"] == "Steady Trades University"
    assert hist(client, world, make_token, q="netlify posts")["count"] == 0  # AND, not OR
    assert hist(client, world, make_token, q="%")["count"] == 3  # wildcards are literal...
    assert hist(client, world, make_token, q="100%")["count"] == 1
    assert hist(client, world, make_token, q="n_t")["count"] == 1  # coupo[n_t]est
    assert hist(client, world, make_token, q="e_t")["count"] == 0  # ..._ too (a literal _)
    assert hist(client, world, make_token, business_id=str(b.id))["count"] == 1


def test_history_is_per_tenant(client, world, make_token, owner_db):
    run(owner_db, world, "Secret plan of A", "succeeded", [])
    r = client.get(f"/tenants/{world.tenant_b}/app/history",
                   headers=auth(make_token, world.bob)).json()
    assert r["count"] == 0
    r = client.get(f"/tenants/{world.tenant_a}/app/history",
                   headers=auth(make_token, world.bob))
    assert r.status_code in (403, 404)
