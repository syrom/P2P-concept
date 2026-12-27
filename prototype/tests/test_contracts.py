"""Long-term contracts by use and with an index: price terms, approved maximum, budget, corrections, changes."""

from datetime import date
from decimal import Decimal as D

import pytest
from app import einvoice
from app.contracts import revisions
from app.engine import Engine
from app.errors import Denied, Invalid
from app.scenarios import line, one, play

USE = dict(model="VARIABLE", range_pct=20)
INDEX = dict(model="INDEXED", index_code="ILAT", base_period="2025-Q2", first_revision="2026-11-01", max_increase_pct=3)


def need(e, amount=1000, count=2, price=USE, months=1, start=date(2026, 11, 1), **kw):
    return (
        dict(
            title="Contract",
            justification="Test",
            supplier_id="S-ENERGIE",
            dptmt_code="FR-OPS",
            payment_type="RECURRING",
            price=price,
            schedule=e.schedule(start, months, count, amount),
            lines=[line("Contract", "ENERGY", count, amount)],
        )
        | kw
    )


def december(e):
    e.tick(days=(date(2026, 12, 20) - e.now.date()).days)


def run(e, **kw):
    """An approved, running contract: (transaction, contract number)."""
    txn = one(e, Engine.submit, "marc", need(e, **kw))
    play(e, txn, "invoice")
    return txn, contract(e, txn)["contract_id"]


def contract(e, txn):
    return e.db.one("SELECT k.* FROM contract k JOIN requisition USING (contract_id) WHERE txn_id = ?", txn)


def state(e, txn):
    return e.status(txn, e.next_action(txn))


def invoice(e, txn, factor=1):
    """The next instalment. For a contract by use, its owner confirms service and quantity."""
    one(e, Engine.perform, txn, "SUPPLIER", "invoice", dict(price_factor=factor))
    confirm(e, txn)
    return e.db.one("SELECT * FROM invoice WHERE txn_id = ? ORDER BY received_at DESC, invoice_id DESC LIMIT 1", txn)


def confirm(e, txn):
    if (e.next_action(txn) or {}).get("action") == "confirm_use":
        one(e, Engine.perform, txn, "marc", "confirm_use", dict(ok=True))


def kinds(e, i):
    return {r["kind"] for r in e.db.q("SELECT kind FROM invoice_exception WHERE invoice_id = ? AND status = 'OPEN'", i["invoice_id"])}


def people(e, txn):
    return e.people_for(e.next_action(txn), "FR01", txn)


def decide(e, txn, accept):
    """Another purchaser than the one who asked for the contract."""
    one(e, Engine.perform, txn, people(e, txn)[0], "resolve", dict(accept=accept, reason="Checked"))


def post(e, txn):
    if (n := e.next_action(txn)) and n["action"] == "post":
        one(e, Engine.perform, txn, people(e, txn)[0], "post", {})


def ordered(e, cid):
    """Open budget commitment per year."""
    return {
        r["y"]: r["s"]
        for r in e.db.q(
            "SELECT fiscal_year AS y, SUM(commitment.amount_eur) AS s FROM commitment JOIN budget USING (budget_id) WHERE kind = 'ENCUMBRANCE' AND doc_id = ? GROUP BY 1",
            cid,
        )
    }


def plan(e, cid):
    return [r["net_amount"] for r in e.db.q("SELECT net_amount FROM contract_schedule WHERE contract_id = ? ORDER BY seq", cid)]


# ---- terms ---------------------------------------------------------------------
@pytest.mark.parametrize(
    "price,text",
    [
        (dict(model="VARIABLE"), "accepted difference"),
        (dict(USE, range_pct=51), "at most 50"),
        (dict(USE, range_pct="NaN"), "accepted difference"),
        (dict(USE, ceiling=1999), "below the expected total"),
        (dict(INDEX, index_code="X"), "Choose an index"),
        (dict(INDEX, base_period="2020-Q1"), "base quarter"),
        (dict(INDEX, max_increase_pct=11), "between 0 and 10"),
        (dict(INDEX, first_revision="2026-10-01"), "before the first instalment"),
        (dict(INDEX, first_revision="soon"), "first adjustment"),
        (dict(INDEX, max_increase_pct=0), "below the expected total"),
        (dict(model="X"), "how the price is set"),
    ],
)
def test_price_terms_are_checked(fresh, price, text):
    with pytest.raises(Invalid, match=text):
        one(fresh, Engine.submit, "marc", need(fresh, price=price))


def test_the_maximum_decides_on_the_levels(fresh):
    p = fresh.prepare("marc", need(fresh, 1900, 12, dict(USE, ceiling=30000)))
    assert (p["head"]["total_net"], p["head"]["total_eur"]) == (22800, 30000) and [s[0] for s in p["steps"]] == ["hugo", "isabelle"]
    p = fresh.prepare("marc", need(fresh, 1900, 12))
    assert p["terms"]["ceiling_amount"] == D("27360.00")
    p = fresh.prepare("marc", need(fresh, 1900, 12, dict(model="FIXED")))
    assert p["head"]["total_eur"] == 22800 and len(p["steps"]) == 1


# ---- by use ----------------------------------------------------------------------
@pytest.mark.parametrize("factor,want", [(D("1.2"), set()), (D("0.8"), set()), (D("1.21"), {"AMOUNT"}), (D("0.79"), {"AMOUNT"})])
def test_range(fresh, factor, want):
    txn, _ = run(fresh, price=dict(USE, ceiling=5000))
    assert kinds(fresh, invoice(fresh, txn, factor)) == want


def test_budget_follows_the_plan_not_the_invoice(fresh):
    txn, cid = run(fresh, count=3, price=dict(USE, ceiling=5000))
    assert ordered(fresh, cid) == {2026: 2000, 2027: 1000}
    invoice(fresh, txn, D("1.1"))
    post(fresh, txn)
    assert ordered(fresh, cid) == {2026: 1000, 2027: 1000}
    invoice(fresh, txn, D("0.9"))
    post(fresh, txn)
    assert ordered(fresh, cid) == {2026: 0, 2027: 1000}
    assert fresh.used(cid) == 2000


def test_above_the_maximum_only_a_new_approval_helps(fresh):
    txn, cid = run(fresh, price=dict(USE, ceiling=2100))
    invoice(fresh, txn, D("1.15"))
    post(fresh, txn)
    assert fresh.db.val("SELECT COUNT(*) FROM control_alert WHERE rule = 'Contract will exceed its maximum'") == 1
    assert kinds(fresh, invoice(fresh, txn)) == {"CEILING"}
    with pytest.raises(Invalid, match="higher maximum first"):
        decide(fresh, txn, True)
    new = one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=2500, reason="Cold winter"))
    with pytest.raises(Invalid, match="higher maximum first"):
        decide(fresh, txn, True)
    with pytest.raises(Invalid, match="still open"):
        one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=2600, reason="Again"))
    one(fresh, Engine.perform, new, "hugo", "approve", dict(approve=True))
    assert state(fresh, new) == "Complete" and contract(fresh, txn)["ceiling_amount"] == 2500
    decide(fresh, txn, True)
    post(fresh, txn)
    assert fresh.used(cid) == 2150 and ordered(fresh, cid) == {2026: 0}


def test_two_open_invoices_count_together(fresh):
    """An instalment that only waits for its release already uses up the maximum."""
    txn, cid = run(fresh, amount=3000, count=2, price=dict(USE, ceiling=6500))
    invoice(fresh, txn)
    post(fresh, txn)
    invoice(fresh, txn)  # above EUR 2,000 gross, so it waits for an accountant
    assert fresh.next_action(txn)["action"] == "post"
    raw = fresh.db.val("SELECT source_file FROM invoice WHERE txn_id = ? ORDER BY received_at LIMIT 1", txn)
    i = one(fresh, Engine.intake, einvoice.write(dict(einvoice.read(raw), number="LATE-1")), txn)
    row = fresh.db.one("SELECT * FROM invoice WHERE supplier_invoice_no = 'LATE-1'")
    assert kinds(fresh, row) == {"CEILING", "SETTLEMENT"}, f"{i}: over the maximum, and for a month that is already paid"


# ---- change ------------------------------------------------------------------------
def test_change_needs_the_levels_of_the_new_maximum(fresh):
    txn, cid = run(fresh, amount=1900, count=12)
    new = one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=101000, amount=2000, reason="Second line"))
    assert [
        r["level"]
        for r in fresh.db.q("SELECT s.level FROM approval_step s JOIN requisition USING (pr_id) WHERE txn_id = ? ORDER BY seq", new)
    ] == [1, 2, 3]
    assert contract(fresh, txn)["base_amount"] == 1900, "nothing changes before the approval"
    play(fresh, new)
    assert plan(fresh, cid) == [2000] * 12 and ordered(fresh, cid) == {2026: 4000, 2027: 20000}
    assert (
        fresh.db.val(
            "SELECT COALESCE(SUM(amount_eur), 0) FROM commitment WHERE kind = 'PRE_ENCUMBRANCE' AND doc_id = (SELECT pr_id FROM requisition WHERE txn_id = ?)",
            new,
        )
        == 0
    )


def test_a_declined_change_leaves_the_contract_alone(fresh):
    txn, cid = run(fresh)
    new = one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=9000, amount=1100, reason="More"))
    one(fresh, Engine.perform, new, "hugo", "approve", dict(approve=False, comment="No"))
    assert contract(fresh, txn)["ceiling_amount"] == 2400 and plan(fresh, cid) == [1000, 1000] and state(fresh, new) == "Rejected"
    one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=9000, reason="Asked again"))


@pytest.mark.parametrize(
    "who,p,error,text",
    [
        ("camille", dict(ceiling=9000, reason="x"), Denied, "."),
        ("marc", dict(ceiling=2400, reason="x"), Invalid, "must be above"),
        ("marc", dict(ceiling=9000), Invalid, "reason"),
        ("marc", dict(ceiling="Infinity", reason="x"), Invalid, "new maximum"),
        ("marc", dict(ceiling=3000, amount=2000, reason="x"), Invalid, "does not cover"),
    ],
)
def test_who_may_ask_for_a_change(fresh, who, p, error, text):
    _, cid = run(fresh)
    with pytest.raises(error, match=text):
        one(fresh, Engine.raise_ceiling, who, cid, p)


def test_fixed_contracts_have_no_higher_maximum(fresh):
    _, cid = run(fresh, price=dict(model="FIXED"))
    with pytest.raises(Invalid, match="by use or with an index"):
        one(fresh, Engine.raise_ceiling, "marc", cid, dict(ceiling=9000, reason="x"))


# ---- corrections -------------------------------------------------------------------
@pytest.mark.parametrize("amount,used", [(-100, 900), (150, 1150)])
def test_correction_keeps_the_plan(fresh, amount, used):
    txn, cid = run(fresh, price=dict(USE, ceiling=5000), count=3)
    invoice(fresh, txn)
    post(fresh, txn)
    before = ordered(fresh, cid)
    one(fresh, Engine.perform, txn, "SUPPLIER", "settlement", dict(amount=amount))
    confirm(fresh, txn)
    n = fresh.next_action(txn)
    assert n["action"] == "resolve" and n["role"] == "PURCHASER" and "marc" not in people(fresh, txn)
    decide(fresh, txn, True)
    post(fresh, txn)
    assert fresh.used(cid) == used and ordered(fresh, cid) == before and fresh.planned(cid)["seq"] == 2


# ---- index ---------------------------------------------------------------------------
@pytest.mark.parametrize("day,n", [(date(2026, 10, 31), 0), (date(2026, 11, 1), 1), (date(2027, 10, 31), 1), (date(2027, 11, 1), 2)])
def test_revisions(day, n):
    assert revisions(day, date(2026, 11, 1)) == n


def test_index_moves_plan_and_budget_both_ways(fresh):
    txn, cid = run(fresh, amount=12000, count=8, months=3, price=dict(INDEX, base_period="2025-Q3"))
    # Third quarter 2026 is not published at the start of the demo, so the base amount stays.
    assert plan(fresh, cid) == [12000] * 8
    december(fresh)
    assert (
        one(fresh, Engine.record_index, "claire", dict(index_code="ILAT", period="2026-Q3", value="138.82", published_on="2026-12-16")) >= 1
    )
    first = D("12153.21")  # 12,000 x 138.82 / 137.07
    assert plan(fresh, cid) == [first] * 8
    assert ordered(fresh, cid) == {2026: first, 2027: first * 4}, "2028 has no budget in the demo data"
    assert one(fresh, Engine.apply_index) == 0, "a repeat changes nothing"


def test_index_can_fall(fresh):
    _, cid = run(fresh, amount=12000, count=2, months=3, price=dict(INDEX, index_code="ILC", base_period="2025-Q1"))
    assert plan(fresh, cid) == [D("11946.12")] * 2  # 12,000 x 135.26 / 135.87


def test_index_invoice_and_missing_value(fresh):
    txn, _ = run(fresh, amount=12000, count=2, months=3, price=dict(INDEX, base_period="2025-Q3"))
    i = invoice(fresh, txn, D("1.0127675"))  # the supplier already knows the new value
    text = fresh.db.val("SELECT detail FROM invoice_exception WHERE invoice_id = ?", i["invoice_id"])
    assert "2026-Q3 is not recorded yet" in text
    december(fresh)
    one(fresh, Engine.record_index, "claire", dict(index_code="ILAT", period="2026-Q3", value="138.82", published_on="2026-12-16"))
    decide(fresh, txn, True)
    assert not kinds(fresh, i)


GOOD = dict(index_code="ILAT", period="2026-Q3", value="138.82", published_on="2026-12-16")


@pytest.mark.parametrize(
    "who,change,error,text",
    [
        ("marc", {}, Denied, "Only accountants"),
        ("claire", dict(period="2026-Q2"), Invalid, "already recorded"),
        ("claire", dict(period="2026-Q5"), Invalid, "quarter"),
        ("claire", dict(value="1388.2"), Invalid, "previous quarter"),
        ("claire", dict(value="-1"), Invalid, "previous quarter"),
        ("claire", dict(published_on="2026-12-24"), Invalid, "future"),
        ("claire", dict(published_on="2026-09-01"), Invalid, "after the quarter"),
    ],
)
def test_index_values_are_protected(fresh, who, change, error, text):
    december(fresh)
    with pytest.raises(error, match=text):
        one(fresh, Engine.record_index, who, GOOD | change)
