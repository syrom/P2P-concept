"""The same business rules driven by a real Flowable server. Needs an empty engine that belongs to the tests alone:
FLOWABLE_TEST_URL=http://localhost:8090/flowable-rest python -m pytest tests/test_flowable.py"""

import os
import time
from collections import Counter

import pytest
from app import einvoice, flowable, scenarios, seed
from app.db import DB
from app.engine import Engine

URL = os.environ.get("FLOWABLE_TEST_URL")
pytestmark = pytest.mark.skipif(not URL, reason="FLOWABLE_TEST_URL is not set")
LOG = "SELECT txn_id, process_id, node_id, action, actor_id, doc_id FROM event_log ORDER BY txn_id, doc_id, CASE WHEN txn_id IS NULL THEN process_id END, seq"  # parallel documents, and supervision and seal, may overtake each other


def server():
    return flowable.Rest(URL, os.environ.get("FLOWABLE_TEST_USER", "rest-admin"), os.environ.get("FLOWABLE_TEST_PASSWORD", "test"))


def world(rest=None, full=True):
    db = DB()
    seed.load(db)
    e = Engine(db, rest and (lambda x: flowable.Flowable(x, rest)))
    if rest:
        plain = server()
        for kind in ("runtime/process-instances", "history/historic-process-instances"):
            while found := plain("GET", f"/service/{kind}?size=200")["data"]:
                for p in found:
                    plain("DELETE", f"/service/{kind}/{p['id']}")
        e.flow.prepare(fresh=True)
    scenarios.load_demo(e, full)
    return e


def in_step(e, limit=5):
    """Flowable finishes a step shortly after its answer, so the comparison may need a moment."""
    end = time.monotonic() + limit
    while e.flow.snapshot()[1] != e.open_steps() and time.monotonic() < end:
        time.sleep(0.05)
    assert e.flow.snapshot()[1] == e.open_steps()


def same(a, b):
    """Equal steps per purchase, equal amounts and, in Flowable, exactly the open steps of the documents."""
    for x, y in zip(a.db.q(LOG), b.db.q(LOG), strict=True):
        assert x == y
    for q in (
        "SELECT invoice_id, status, payable_amount FROM invoice ORDER BY 1",
        "SELECT * FROM posting_line ORDER BY ALL",
        "SELECT budget_id, kind, doc_type, doc_id, amount_eur FROM commitment ORDER BY ALL",
        "SELECT rule, txn_id FROM control_alert ORDER BY ALL",
        "SELECT target, message_type, txn_id, ref_id FROM outbound_message ORDER BY ALL",
    ):
        assert a.db.q(q) == b.db.q(q), q
    in_step(b)
    assert not b.db.q("SELECT * FROM process_command WHERE status <> 'DONE'")


@pytest.fixture(scope="module")
def pair():
    return world(), world(server())


def test_all_scenarios_equal_the_built_in_mode(pair):
    same(*pair)


def test_early_and_second_contract_invoice(pair):
    """The first invoice brings the due date forward. The second one arrives meanwhile and may not take the next instalment."""
    for e in pair:
        i = e.db.one(
            "SELECT * FROM invoice JOIN txn USING (txn_id) WHERE scenario = 'S05' AND status = 'POSTED' ORDER BY invoice_id LIMIT 1"
        )
        doc = dict(einvoice.read(i["source_file"]), period=None)  # with its past period it would count as a correction

        def both(e, doc=doc, i=i):
            for n in (1, 2):
                e.intake(einvoice.write(dict(doc, number=f"EARLY-{n}")), i["intake_channel"])

        scenarios.one(e, both)
        first, second = e.db.q(
            "SELECT contract_seq, status FROM invoice WHERE supplier_invoice_no LIKE 'EARLY-%' ORDER BY supplier_invoice_no"
        )
        assert first["contract_seq"] and first["status"] != "RECEIVED"
        assert second["contract_seq"] is None and second["status"] == "EXCEPTION"
    same(*pair)


def test_substitute_takes_over_and_gives_back(pair):
    """The open approval moves to another person and back; the engine follows, also for the approver after that."""
    for e in pair:

        def steps(txn, e=e):
            return [
                r["acting_id"]
                for r in e.db.q("SELECT acting_id FROM approval_step JOIN requisition USING (pr_id) WHERE txn_id = ? ORDER BY seq", txn)
            ]

        t = scenarios.one(
            e,
            Engine.submit,
            "camille",
            dict(title="Helmets", justification="Test", supplier_id="S-SECUR", lines=[scenarios.line("Helmets", "SAFETY", 1, 30000)]),
        )
        assert steps(t) == ["hugo", "isabelle"]
        day = e.now.date()
        name = dict(task="APPROVAL", delegate_id="isabelle", valid_from=day, valid_to=day)
        first = scenarios.one(e, Engine.name_substitute, "hugo", name)
        scenarios.one(e, Engine.answer_substitute, "isabelle", first, True)
        assert steps(t) == ["isabelle", "philippe"]
        scenarios.one(e, Engine.end_substitute, "hugo", first)
        assert steps(t) == ["hugo", "philippe"]
        second = scenarios.one(e, Engine.name_substitute, "hugo", dict(name, delegate_id="luc"))
        scenarios.one(e, Engine.answer_substitute, "luc", second, True)
        scenarios.one(e, Engine.perform, t, "luc", "approve", dict(approve=True))
        scenarios.one(e, Engine.perform, t, "philippe", "approve", dict(approve=True))
        third = scenarios.one(e, Engine.name_substitute, "karl", name)
        scenarios.one(e, Engine.end_substitute, "karl", third)
    same(*pair)


def test_lost_process_becomes_a_finding(pair):
    e = pair[1]
    t = scenarios.one(e, scenarios.start, "S01")
    in_step(e)  # Flowable refuses to delete a process that is still moving
    p = server()("GET", f"/service/runtime/process-instances?businessKey={t}")["data"][0]
    server()("DELETE", f"/service/runtime/process-instances/{p['id']}")
    scenarios.one(e, Engine.run_controls)
    assert e.db.one("SELECT 1 FROM control_alert WHERE rule = 'Process out of step' AND txn_id = ?", t)


class Flaky:
    """Breaks the connection at every third change, in turn before and after the server has done it."""

    def __init__(self):
        self.rest, self.n, self.broken = server(), 0, Counter()

    def __call__(self, method, path, body=None, **k):
        if method == "GET" or "/query/" in path or path.endswith("/acquire/jobs") or "deployments" in path:
            return self.rest(method, path, body, **k)
        self.n += 1
        if self.n % 3:
            return self.rest(method, path, body, **k)
        after = self.n % 6 == 0
        if after:
            self.rest(method, path, body, **k)
        self.broken[after] += 1
        raise ConnectionError("test")


def test_broken_connections_change_nothing(monkeypatch):
    monkeypatch.setattr(flowable, "JOB_LOCK", 2)
    rest = Flaky()
    b = world(rest, full=False)
    same(world(full=False), b)
    assert min(rest.broken[True], rest.broken[False]) > 20
