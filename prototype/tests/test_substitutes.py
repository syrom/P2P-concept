"""Substitutes for approvals and receipts: who may be named, the second person, open steps, receipts, supervision."""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.engine import Engine
from app.errors import Denied, Invalid
from app.scenarios import line, one, play


def who(e, amount, requester="camille", dptmt="FR-OPS", ent="FR01", **kw):
    p = dict(basis="DPTMT", proj=None, runtime=None, over=False) | kw
    return [(a, n) for _, a, _, n in e.route(ent, p["basis"], dptmt, p["proj"], p["runtime"], D(str(amount)), requester, p["over"])]


def name(e, away, sub, task="APPROVAL", first=0, last=10, by=None):
    day = e.now.date()
    return one(
        e,
        Engine.name_substitute,
        by or away,
        dict(task=task, delegator_id=away, delegate_id=sub, valid_from=day + timedelta(days=first), valid_to=day + timedelta(days=last)),
    )


def appoint(e, away, sub, task="APPROVAL", **kw):
    did = name(e, away, sub, task, **kw)
    one(e, Engine.answer_substitute, sub, did, True)
    return did


def buy(e, amount, requester="camille"):
    sup = dict(jonas="S-FORDER", lena="S-FORDER", mia="S-LONESTAR").get(requester, "S-SECUR")
    return one(
        e,
        Engine.submit,
        requester,
        dict(title="Helmets", justification="Test", supplier_id=sup, lines=[line("Helmets", "SAFETY", 1, amount)]),
    )


def steps(e, txn):
    return [
        (r["approver_id"], r["acting_id"], r["status"])
        for r in e.db.q("SELECT s.* FROM approval_step s JOIN requisition USING (pr_id) WHERE txn_id = ? ORDER BY round, seq", txn)
    ]


def approve(e, txn, person):
    one(e, Engine.perform, txn, person, "approve", dict(approve=True))


# ---- the second person ---------------------------------------------------------
@pytest.mark.parametrize(
    "amount,want", [(900, [("karen", 1)]), (30000, [("karen", 1), ("philippe", 2)]), (120000, [("karen", 1), ("philippe", 3)])]
)
def test_a_substitute_never_decides_for_two_levels(fresh, amount, want):
    """David is away, Karen stands in and is also his manager."""
    assert who(fresh, amount, "mia", "US-OPS", "US01") == want


def test_without_a_second_person_the_absent_approver_decides(fresh):
    """Philippe has no manager, so nobody could replace him at level 2."""
    appoint(fresh, "javier", "philippe")
    assert who(fresh, 900, "lucia", "ES-OPS", "ES01") == [("philippe", 1)]
    assert who(fresh, 42000, "lucia", "ES-OPS", "ES01") == [("javier", 1), ("philippe", 2)]


def test_top_manager_as_substitute_in_a_full_line(fresh):
    appoint(fresh, "hugo", "philippe")
    assert who(fresh, 30000) == [("philippe", 1), ("isabelle", 2)]
    assert who(fresh, 120000) == [("hugo", 1), ("isabelle", 2), ("philippe", 3)]


def test_budget_overrun_also_needs_a_second_person(fresh):
    assert who(fresh, 900, over=True) == [("hugo", 1), ("luc", None)]
    appoint(fresh, "hugo", "luc")
    assert who(fresh, 900, over=True) == [("luc", 1), ("philippe", None)]


def test_requester_and_own_staff_never_stand_in(fresh):
    appoint(fresh, "isabelle", "hugo")
    assert who(fresh, 900, "hugo") == [("isabelle", 1)]
    assert who(fresh, 30000) == [("hugo", 1), ("philippe", 2)]


@pytest.mark.parametrize("away", ["hugo", "isabelle", "luc", "karl", "olivier", "priya", "javier", "anna"])
@pytest.mark.parametrize("sub", ["philippe", "isabelle", "luc", "karen", "karl"])
def test_no_person_twice_and_never_the_requester(fresh, away, sub):
    if away == sub:
        return
    appoint(fresh, away, sub)
    for amount in (900, 26000, 101000):
        for kw in (dict(), dict(over=True), dict(basis="PROJ", proj="P-ATLAS", runtime=["karl", "luc"])):
            got = fresh.route(
                "FR01", kw.get("basis", "DPTMT"), "FR-OPS", kw.get("proj"), kw.get("runtime"), D(amount), "camille", kw.get("over", False)
            )
            acting = [a for _, a, _, _ in got]
            doubles = {a for a in acting if acting.count(a) > 1}
            assert not any(a in doubles and p != a for p, a, _, _ in got), got
            assert "camille" not in acting and got


# ---- naming ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "args,text",
    [
        (dict(away="hugo", sub="hugo"), "another active person"),
        (dict(away="hugo", sub="camille"), "not an approver"),
        (dict(away="camille", sub="hugo"), "not an approver"),
        (dict(away="hugo", sub="luc", first=-3, last=-1), "end today or later"),
        (dict(away="hugo", sub="luc", first=5, last=4), "not before it starts"),
        (dict(away="hugo", sub="luc", last=60), "at most 60 days"),
        (dict(away="hugo", sub="david"), "is away in this period"),
        (dict(away="karen", sub="philippe"), "stands in for"),
        (dict(away="david", sub="philippe"), "already has a substitute"),
        (dict(away="jonas", sub="camille", task="RECEIPT"), "from DE01"),
        (dict(away="jonas", sub="anna", task="RECEIPT"), "can therefore never"),
        (dict(away="jonas", sub="karl", task="RECEIPT"), "can therefore never"),
    ],
)
def test_refused_names(fresh, args, text):
    with pytest.raises(Invalid, match=text):
        name(fresh, **args)


def test_who_may_name_answer_and_end(fresh):
    e = fresh
    with pytest.raises(Denied):
        name(e, "hugo", "luc", by="camille")
    with pytest.raises(Denied):
        name(e, "hugo", "luc", by="philippe")  # not the direct manager
    did = name(e, "hugo", "luc", by="isabelle", last=59)
    with pytest.raises(Denied):
        one(e, Engine.answer_substitute, "hugo", did, True)
    assert who(e, 900) == [("hugo", 1)]  # nothing changes before the answer
    with pytest.raises(Denied):
        one(e, Engine.end_substitute, "nadia", did)
    one(e, Engine.answer_substitute, "luc", did, True)
    assert who(e, 900) == [("luc", 1)]
    with pytest.raises(Invalid):
        one(e, Engine.answer_substitute, "luc", did, False)
    one(e, Engine.end_substitute, "luc", did)
    assert who(e, 900) == [("hugo", 1)]


def test_acceptance_checks_the_rules_again(fresh):
    did = name(fresh, "hugo", "luc")
    fresh.db.upd("person", dict(person_id="luc"), active=False)
    with pytest.raises(Invalid, match="another active person"):
        one(fresh, Engine.answer_substitute, "luc", did, True)


def test_declined_and_withdrawn(fresh):
    e = fresh
    a, b = name(e, "hugo", "luc"), name(e, "anna", "karl")
    one(e, Engine.answer_substitute, "luc", a, False)
    one(e, Engine.end_substitute, "anna", b)
    assert [e.row("delegation", "delegation_id", d)["status"] for d in (a, b)] == ["DECLINED", "ENDED"]
    assert not [s for s in e.open_steps() if s[0] == "substitution"]


# ---- requisitions that are already on their way ------------------------------------
def test_open_approvals_move_and_come_back(fresh):
    e = fresh
    t = buy(e, 30000)
    assert steps(e, t) == [("hugo", "hugo", "PENDING"), ("isabelle", "isabelle", "WAITING")]
    did = appoint(e, "hugo", "isabelle")
    assert steps(e, t) == [("hugo", "isabelle", "PENDING"), ("philippe", "philippe", "WAITING")]
    with pytest.raises(Denied):
        approve(e, t, "hugo")
    one(e, Engine.end_substitute, "hugo", did)
    assert steps(e, t)[0] == ("hugo", "hugo", "PENDING")
    assert e.db.val("SELECT COUNT(*) FROM event_log WHERE action = 'Open approvals handed over' AND txn_id = ?", t) == 2


def test_decided_steps_count(fresh):
    """Hugo has approved. He cannot decide again when he stands in for Isabelle."""
    e = fresh
    t = buy(e, 30000)
    approve(e, t, "hugo")
    appoint(e, "isabelle", "hugo")
    assert steps(e, t)[1] == ("philippe", "philippe", "PENDING")
    with pytest.raises(Denied):
        approve(e, t, "hugo")
    approve(e, t, "philippe")
    assert e.next_action(t)["action"] == "order"


def test_future_period_starts_and_ends_with_the_daily_run(fresh):
    e = fresh
    t = buy(e, 900)
    did = appoint(e, "hugo", "luc", first=3, last=5)
    assert steps(e, t)[0][1] == "hugo"
    with e.db.tx():
        e.tick(days=3)
    assert e.next_action(t)["person"] == "luc"  # also without the daily run
    one(e, Engine.run_controls)
    assert steps(e, t)[0][1] == "luc"
    with e.db.tx():
        e.tick(days=3)
    one(e, Engine.run_controls)
    assert steps(e, t)[0][1] == "hugo" and e.row("delegation", "delegation_id", did)["status"] == "ENDED"


def test_unanswered_request_expires(fresh):
    did = name(fresh, "hugo", "luc", last=1)
    with fresh.db.tx():
        fresh.tick(days=3)
    one(fresh, Engine.run_controls)
    assert fresh.row("delegation", "delegation_id", did)["status"] == "ENDED"
    assert not [s for s in fresh.open_steps() if s[0] == "substitution"]


def test_large_approval_by_a_substitute_is_reported(fresh):
    e = fresh
    small, large = buy(e, 900, "mia"), buy(e, 32000, "mia")
    for t in (small, large):
        approve(e, t, "karen")
    one(e, Engine.run_controls)
    one(e, Engine.run_controls)
    assert [r["txn_id"] for r in e.db.q("SELECT txn_id FROM control_alert WHERE rule = 'Large approval by a substitute'")] == [large]


# ---- receipts ------------------------------------------------------------------------
def test_receipt_by_the_substitute(fresh):
    e = fresh
    t = buy(e, 900, "lena")
    play(e, t, "receive")
    for p in ("jonas", "anna", "claire"):
        with pytest.raises(Denied):
            one(e, Engine.perform, t, p, "receive", {})
    appoint(e, "lena", "jonas", "RECEIPT")
    nxt = e.next_action(t)
    assert e.people_for(nxt, "DE01", t) == ["jonas", "lena"]
    one(e, Engine.perform, t, "jonas", "receive", {})
    r = e.db.one("SELECT * FROM receipt JOIN purchase_order USING (po_id) WHERE txn_id = ?", t)
    assert (r["received_by"], r["on_behalf_of"]) == ("jonas", "lena")
    assert f'"substitute_for": "{e.pseudonym("lena")}"' in e.db.val(
        "SELECT detail FROM event_log WHERE txn_id = ? AND action = 'Receipt confirmed'", t
    )
    assert e.substitutions()[0]["decisions"] == 1


def test_requester_may_still_confirm(fresh):
    t = buy(fresh, 900, "lena")
    play(fresh, t, "receive")
    appoint(fresh, "lena", "jonas", "RECEIPT")
    one(fresh, Engine.perform, t, "lena", "receive", {})
    assert fresh.db.val("SELECT on_behalf_of FROM receipt") is None


def test_approver_of_the_purchase_never_confirms_as_substitute(fresh):
    """Isabelle's purchase is approved by Philippe with Luc as his substitute. Luc is also her substitute for receipts."""
    e = fresh
    appoint(e, "philippe", "luc")
    t = buy(e, 900, "isabelle")
    assert steps(e, t)[0][:2] == ("philippe", "luc")
    play(e, t, "receive")
    appoint(e, "isabelle", "luc", "RECEIPT")
    assert e.people_for(e.next_action(t), "FR01", t) == ["isabelle"]
    with pytest.raises(Denied, match="never confirm"):
        one(e, Engine.perform, t, "luc", "receive", {})


def test_buyer_and_accountant_never_confirm_what_they_handled(fresh):
    e = fresh
    t = buy(e, 900, "camille")
    play(e, t, "receive")
    buyer = e.db.val("SELECT buyer_id FROM purchase_order WHERE txn_id = ?", t)
    appoint(e, "camille", buyer, "RECEIPT")
    with pytest.raises(Denied, match="placed the order"):
        one(e, Engine.perform, t, buyer, "receive", {})


def test_accountant_who_confirmed_cannot_release_the_invoice(fresh):
    e = fresh
    appoint(e, "camille", "claire", "RECEIPT")
    t = buy(e, 9000, "camille")
    play(e, t, "receive")
    one(e, Engine.perform, t, "claire", "receive", {})
    play(e, t, "post")
    nxt = e.next_action(t)
    assert nxt["action"] == "post" and "claire" not in e.people_for(nxt, "FR01", t)
    with pytest.raises(Denied, match="confirmed the receipt"):
        one(e, Engine.perform, t, "claire", "post", {})
