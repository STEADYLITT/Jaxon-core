"""ADR-261: every worker with a matching playbook reads it before its job. The playbooks are
files in the app (nothing is fetched), and the worker's own rules come first and win."""

from types import SimpleNamespace

import pytest
from conftest import auth
from test_org_chart import _offer, marketing, t  # noqa: F401 - fixture

from jackson_api import org_chart as oc
from jackson_api import org_work as ow
from jackson_api import playbooks as pb


def test_every_mapping_points_at_a_real_playbook_and_worker():
    depts = {f"{lg['key']}.{d['key']}" for lg in oc.LEGS for d in lg["depts"]}
    keys = {x["key"] for _lg, _d, x in oc.workers()}
    assert set(pb.DEPTS) <= depts and set(pb.WORKERS) <= keys
    used = set(pb.DEPTS.values()) | set(pb.WORKERS.values())
    assert used == set(pb.names())  # none missing, none unused
    for n in used:
        assert 1000 < len(pb.read(n)) <= 9000, n
    lic = (pb.DIR / "LICENSE.md").read_text()
    assert "MIT License" in lic and "Corey Haines" in lic


def test_playbooks_carry_no_links_commands_or_file_steps():
    for n in pb.names():
        text = pb.read(n).lower()
        for bad in ("http://", "https://", "npx ", "```", "references/", ".agents/",
                    "ask the user"):
            assert bad not in text, (n, bad)


def test_the_workers_own_rules_come_first_and_it_can_be_switched_off(monkeypatch):
    got = pb.for_worker("page_writer", "marketing.page")
    assert got.startswith("PLAYBOOK (copywriting") and "always win" in got
    assert pb.for_worker("cap_keeper", "budget.caps") == ""
    assert pb.block("../LICENSE") == "" and pb.block("LICENSE") == ""
    monkeypatch.setenv("PLAYBOOKS", "off")
    assert pb.for_worker("page_writer", "marketing.page") == ""


class Fake:
    name = "fake"

    def __init__(self):
        self.asked = []

    def complete(self, req, model):
        self.asked.append(req)
        return SimpleNamespace(text=f"Draft {len(self.asked)}. Unsubscribe here.",
                               model="fake-1", input_tokens=10, output_tokens=5,
                               cost_usd_micros=100)


@pytest.fixture()
def fake(monkeypatch):
    from jackson_api import routes_jarvis

    f = Fake()
    route = SimpleNamespace(provider=f, model="fake-1", effort=None)
    monkeypatch.setattr(routes_jarvis, "make_router",
                        lambda: SimpleNamespace(select=lambda _p: route))
    return f


def test_a_worker_gets_its_playbook_and_what_the_offer_team_found(
        client, world, make_token, owner_db, marketing, fake):  # noqa: F811
    oid = _offer(client, world, make_token, owner_db, trading=False)
    h = auth(make_token, world.alice)

    def run(key):
        r = client.post(t(world, f"/app/org/workers/{key}/run"), json={"offer_id": oid},
                        headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    assert run("buyer_profile_writer")["source"] == "model"
    run("page_writer")
    first, page = fake.asked
    assert page.system.startswith(ow.SYSTEM) and "PLAYBOOK (copywriting" in page.system
    assert "PLAYBOOK (customer-research" in first.system
    assert "WHAT WE KNOW ABOUT THE OFFER" not in first.user
    assert "WHAT WE KNOW ABOUT THE OFFER" in page.user and "Draft 1." in page.user
    view = client.get(t(world, "/app/org"), headers=h).json()
    by = {x["key"]: x for lg in view["legs"] for d in lg["depts"] for x in d["workers"]}
    assert by["page_writer"]["playbook"] == "copywriting"
    assert by["page_approver"]["playbook"] is None  # checks are fixed rules, not a playbook
