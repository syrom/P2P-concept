"""Early endings, new versions, split coding, reminders, confirmation of services, controllers and the top manager."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from app.contracts import Invalid
from app.costs import spread
from app.engine import Engine
from app.errors import Denied
from app.follow_up import working_days
from app.scenarios import line, one, play

REASON = dict(reason="No longer needed")
SHARES = [dict(dptmt_code="FR-OPS", pct="70"), dict(dptmt_code="FR-FIN", pct="30")]


def need(amount=1000, qty=1, **kw):
    lines = kw.pop("lines", None) or [line("Helmets", "SAFETY", qty, amount, local_acct="606330")]
    return dict(title="Helmets", justification="Test", supplier_id="S-SECUR", lines=lines) | kw


def buy(e, who="camille", stop=None, **kw):
    txn = one(e, Engine.submit, who, need(**kw))
    if stop:
        play(e, txn, stop)
    return txn


def rent(e, stop=None, months=12, **kw):
    n = dict(
        title="Hall",
        justification="Test",
        supplier_id="S-IMMO",
        dptmt_code="FR-OPS",
        payment_type="RECURRING",
        notice_days=60,
        schedule=e.schedule(date(2026, 11, 1), 1, months, 1000),
        lines=[line("Hall", "RENT", months, 1000)],
    )
    txn = one(e, Engine.submit, "sofia", n | kw)
    if stop:
        play(e, txn, stop)
    return txn


def move_to(e, day):
    e.db.set_state("now", e.now.replace(year=day.year, month=day.month, day=day.day).isoformat())


def do(e, txn, who, action, **p):
    return one(e, Engine.perform, txn, who, action, p)


def end(e, txn, who, action, **p):
    return do(e, txn, who, action, **REASON | p)


def pr(e, txn):
    return e.db.one("SELECT * FROM requisition WHERE txn_id = ?", txn)


def held(e, *kinds):
    """What budgets still hold: {(budget, kind): EUR}."""
    rows = e.db.q("SELECT budget_id b, kind k, SUM(amount_eur) s FROM commitment GROUP BY 1, 2")
    return {(r["b"], r["k"]): r["s"] for r in rows if r["s"] and (not kinds or r["k"] in kinds)}


def cost(e):
    """Expenses per department after all postings."""
    rows = e.db.q(
        "SELECT dptmt_code d, SUM(CASE side WHEN 'D' THEN amount ELSE -amount END) s FROM posting_line WHERE group_acct LIKE '6%' GROUP BY 1"
    )
    return {r["d"]: r["s"] for r in rows}


def state(e, txn):
    return e.status(txn, e.next_action(txn))


def sent(e, txn, kind):
    return e.db.val("SELECT COUNT(*) FROM outbound_message WHERE txn_id = ? AND message_type = ?", txn, kind)


# ---- withdraw, send back, change ---------------------------------------------------
@pytest.mark.parametrize("stop,amount", [("approve", 1000), ("approve:2", 30000), ("order", 1000)])
def test_the_requester_withdraws_until_the_order_goes_out(fresh, stop, amount):
    txn = buy(fresh, amount=amount, stop=stop)
    assert held(fresh)
    with pytest.raises(Denied):
        end(fresh, txn, "hugo", "withdraw")
    with pytest.raises(Invalid):
        do(fresh, txn, "camille", "withdraw", reason=" ")
    end(fresh, txn, "camille", "withdraw")
    assert state(fresh, txn) == "Withdrawn" and not held(fresh) and not fresh.next_action(txn)
    assert not fresh.db.val("SELECT COUNT(*) FROM approval_step WHERE status = 'PENDING'")
    with pytest.raises(Invalid):
        end(fresh, txn, "camille", "withdraw")


def test_a_withdrawn_sourcing_event_tells_every_bidder(fresh):
    txn = buy(fresh, amount=60000, supplier_id=None, stop="rfq_award")
    assert pr(fresh, txn)["status"] == "SOURCING"
    end(fresh, txn, "camille", "withdraw")
    assert fresh.db.val("SELECT status FROM rfq") == "CANCELLED" and not held(fresh)
    assert sent(fresh, txn, "RFQ_CANCELLED") == fresh.db.val("SELECT COUNT(*) FROM rfq_bid") > 0


def test_a_contract_request_can_be_withdrawn_but_not_sent_back(fresh):
    txn = rent(fresh, "approve")
    with pytest.raises(Invalid):
        do(fresh, txn, fresh.next_action(txn)["person"], "approve", back=True, comment="Shorter")
    end(fresh, txn, "sofia", "withdraw")
    assert fresh.db.val("SELECT status FROM contract WHERE contract_type = 'LONG_TERM'") == "ENDED" and not held(fresh)


def test_sent_back_and_submitted_again(fresh):
    txn = buy(fresh, stop="approve")
    with pytest.raises(Invalid):
        do(fresh, txn, "hugo", "approve", back=True)
    with pytest.raises(Invalid):  # the first version is still open
        buy(fresh, replaces_pr_id=pr(fresh, txn)["pr_id"])
    do(fresh, txn, "hugo", "approve", back=True, comment="Take fewer")
    old = pr(fresh, txn)["pr_id"]
    assert state(fresh, txn) == "Sent back" and not held(fresh)
    with pytest.raises(Denied):
        buy(fresh, "sofia", replaces_pr_id=old)
    new = buy(fresh, amount=500, replaces_pr_id=old)
    assert pr(fresh, new)["replaces_pr_id"] == old
    with pytest.raises(Invalid):  # one successor each
        buy(fresh, replaces_pr_id=old)
    assert fresh.db.val("SELECT COUNT(*) FROM approval_step WHERE pr_id = ? AND status = 'PENDING'", pr(fresh, new)["pr_id"]) == 1


# ---- close an order --------------------------------------------------------------------
def test_a_closed_order_keeps_only_what_arrived(fresh):
    txn = buy(fresh, amount=100, qty=10, stop="receive")
    line_no = str(fresh.db.val("SELECT line_no FROM po_line"))
    do(fresh, txn, "camille", "receive", qtys={line_no: 4})
    with pytest.raises(Denied):
        end(fresh, txn, "hugo", "close_order")
    end(fresh, txn, "camille", "close_order")
    assert held(fresh, "ENCUMBRANCE") == {("B-FR-OPS-2026", "ENCUMBRANCE"): 400}
    play(fresh, txn)
    assert state(fresh, txn) == "Complete" and held(fresh) == {("B-FR-OPS-2026", "ACTUAL"): 400}
    with pytest.raises(Invalid):
        do(fresh, txn, "camille", "receive", qtys={line_no: 1})


def test_an_order_closed_before_any_delivery_is_over(fresh):
    txn = buy(fresh, stop="receive")
    end(fresh, txn, "sofia", "close_order")  # a purchaser of the entity may do it as well
    assert state(fresh, txn) == "Order closed" and not held(fresh) and sent(fresh, txn, "ORDER_CLOSED") == 1


def test_an_open_advance_must_be_settled_first(fresh):
    txn = buy(fresh, amount=10000, advance_pct=30, stop="receive")
    assert fresh.open_advances(txn) and fresh.early(txn, fresh.next_action(txn)) is None
    with pytest.raises(Invalid):
        end(fresh, txn, "camille", "close_order")


def test_framework_value_counts_only_what_was_delivered(fresh):
    txn = one(
        fresh,
        Engine.submit,
        "camille",
        dict(
            title="Paper",
            justification="Test",
            lines=[dict(item_id=fresh.db.val("SELECT MIN(item_id) FROM catalogue_item WHERE active"), qty=10)],
        ),
    )
    cid = pr(fresh, txn)["contract_id"]
    assert fresh.framework_used(cid) == pr(fresh, txn)["total_net"] > 0
    end(fresh, txn, "camille", "withdraw")
    assert fresh.framework_used(cid) == 0


# ---- terminate a contract ------------------------------------------------------------------
def test_termination_respects_the_notice_period(fresh):
    txn = rent(fresh, "invoice")
    today, last = fresh.now.date(), fresh.now.date() + timedelta(days=60)
    before = held(fresh, "ENCUMBRANCE")
    with pytest.raises(Denied):
        end(fresh, txn, "camille", "terminate", to=last)
    for bad in (None, "soon", today - timedelta(days=1), date(2030, 1, 1), last - timedelta(days=1)):
        with pytest.raises(Invalid):
            end(fresh, txn, "sofia", "terminate", to=bad)
    end(fresh, txn, "sofia", "terminate", to=last)
    cancelled = fresh.db.q("SELECT service_from FROM contract_schedule WHERE status = 'CANCELLED'")
    kept = fresh.db.val("SELECT COUNT(*) FROM contract_schedule WHERE status = 'PLANNED'")
    assert all(c["service_from"] > last for c in cancelled) and len(cancelled) + kept == 12 and kept
    after = held(fresh, "ENCUMBRANCE")
    assert sum(before.values()) - sum(after.values()) == 1000 * len(cancelled) and sum(after.values()) == 1000 * kept
    assert sent(fresh, txn, "CONTRACT_TERMINATION") == 1
    with pytest.raises(Invalid):
        end(fresh, txn, "sofia", "terminate", to=last)


def test_with_the_supplier_agreed_a_contract_ends_at_once(fresh):
    txn = rent(fresh, "invoice", schedule=fresh.schedule(date(2027, 2, 1), 1, 3, 1000), lines=[line("Hall", "RENT", 3, 1000)])
    end(fresh, txn, "sofia", "terminate", to=fresh.now.date(), agreed=True)
    assert state(fresh, txn) == "Terminated" and not fresh.next_action(txn) and not held(fresh)


# ---- split coding ------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "shares",
    [
        [dict(dptmt_code="FR-OPS", pct=70), dict(dptmt_code="FR-FIN", pct=29.99)],
        [dict(dptmt_code="FR-OPS", pct=50), dict(dptmt_code="FR-OPS", pct=50)],
        [dict(dptmt_code="FR-OPS", pct=110), dict(dptmt_code="FR-FIN", pct=-10)],
        [dict(dptmt_code="FR-OPS", pct="33.333"), dict(dptmt_code="FR-FIN", pct="66.667")],
        [dict(dptmt_code="FR-OPS", pct="NaN"), dict(dptmt_code="FR-FIN", pct=30)],
        [dict(dptmt_code="FR-OPS", pct=70), dict(dptmt_code="DE-OPS", pct=30)],
    ],
)
def test_wrong_shares_are_refused(fresh, shares):
    with pytest.raises(Invalid):
        buy(fresh, lines=[line("Helmets", "SAFETY", 1, 1000, shares=shares)])


def test_every_department_approves_and_bears_its_share(fresh):
    txn = buy(
        fresh, lines=[line("Study", "CONSULT", 1, "1000.01", shares=SHARES), line("Trip", "CONSULT", 1, 500)], supplier_id="S-BERATER"
    )
    assert held(fresh) == {("B-FR-OPS-2026", "PRE_ENCUMBRANCE"): D("1200.01"), ("B-FR-FIN-2026", "PRE_ENCUMBRANCE"): D("300")}
    steps = fresh.db.q("SELECT approver_id a, basis b FROM approval_step ORDER BY seq")
    assert [s["a"] for s in steps][0] == "hugo" and "COST_SHARE" in {s["b"] for s in steps}
    play(fresh, txn)
    assert held(fresh) == {("B-FR-OPS-2026", "ACTUAL"): D("1200.01"), ("B-FR-FIN-2026", "ACTUAL"): D("300")}
    assert cost(fresh) == {"FR-OPS": D("1200.01"), "FR-FIN": D("300")}


def test_a_credit_note_gives_every_department_its_share_back(fresh):
    txn = buy(fresh, lines=[line("Helmets", "SAFETY", 10, 100, shares=SHARES)])
    play(fresh, txn)
    do(fresh, txn, "camille", "return", qtys={"1": 4}, note="Damaged")
    play(fresh, txn)
    assert cost(fresh) == {"FR-OPS": 420, "FR-FIN": 180}
    assert held(fresh) == {("B-FR-OPS-2026", "ACTUAL"): 420, ("B-FR-FIN-2026", "ACTUAL"): 180}


def test_a_blocked_budget_of_one_share_stops_the_whole_purchase(fresh):
    fresh.db.upd("budget", dict(budget_id="B-FR-FIN-2026"), overrun_policy="BLOCK", amount_eur=10)
    txn = buy(fresh, lines=[line("Helmets", "SAFETY", 1, 1000, shares=SHARES)])
    assert state(fresh, txn) == "Budget blocked" and not held(fresh)


@pytest.mark.parametrize("total", ["0.01", "0.02", "100", "-33.33", "99999.99"])
def test_rounding_loses_no_cent(total):
    shares = [dict(line_no=1, budget_id=b, pct=p) for b, p in (("A", D("33.33")), ("B", D("33.33")), ("C", D("33.34")))]
    assert sum(spread("X", shares, {1: D(7)}, D(total)).values()) == D(total)


# ---- budget of the year and the entity ------------------------------------------------------------
def test_the_wanted_date_decides_on_the_budget_year(fresh):
    buy(fresh, needed_by=date(2027, 2, 1))
    assert held(fresh) == {("B-FR-OPS-2027", "PRE_ENCUMBRANCE"): 1000}
    for bad in (fresh.now.date() - timedelta(days=1), date(2028, 1, 1)):
        with pytest.raises(Invalid):
            buy(fresh, needed_by=bad)


def test_the_budget_of_the_own_entity_goes_first(fresh):
    b = fresh.db.one("SELECT * FROM budget WHERE dimension = 'PROJ' AND fiscal_year = 2026 AND ent_code <> 'DE01' ORDER BY budget_id")
    assert fresh.budget_for("DE01", "PROJ", "DE-OPS", b["code"], 2026) == b["budget_id"]
    fresh.db.ins("budget", **b | dict(budget_id="B-OWN", ent_code="DE01"))
    assert fresh.budget_for("DE01", "PROJ", "DE-OPS", b["code"], 2026) == "B-OWN"
    assert fresh.budget_for(b["ent_code"], "PROJ", "FR-OPS", b["code"], 2026) == b["budget_id"]


# ---- people ---------------------------------------------------------------------------------------------
def test_who_decides_on_an_overrun(fresh):
    assert fresh.controller("FR01", "camille") == "luc"
    assert fresh.controller("FR01", "luc") == "philippe"
    assert fresh.controller("FR01", "philippe") == "helene"
    fresh.db.con.execute("DELETE FROM role_assignment WHERE role = 'CONTROLLER' AND ent_code = 'FR01'")
    with pytest.raises(Invalid):
        fresh.controller("FR01", "camille")


def test_the_second_approver_never_reports_to_the_requester(fresh):
    assert fresh.second_approver("FR01", "philippe") == "helene"
    fresh.db.upd("role_assignment", dict(role="SECOND_APPROVER"), person_id="hugo")
    with pytest.raises(Invalid):
        fresh.second_approver("FR01", "philippe")


# ---- reminders ----------------------------------------------------------------------------------------------
def test_working_days_leave_out_the_weekend():
    assert [working_days(date(2026, 12, 4), d) for d in (date(2026, 12, 4), date(2026, 12, 6), date(2026, 12, 7), date(2026, 12, 11))] == [
        0,
        0,
        1,
        5,
    ]


def test_reminder_first_then_the_manager_and_each_only_once(fresh):
    txn = buy(fresh, stop="approve")
    rows = lambda: [(r["kind"], r["person_id"]) for r in fresh.db.q("SELECT * FROM reminder WHERE txn_id = ? ORDER BY reminder_id", txn)]  # noqa: E731
    start = fresh.now.date()

    def day(n):
        end = start
        while working_days(start, end) < n:
            end += timedelta(days=1)
        move_to(fresh, end)
        with fresh.db.tx():
            fresh.remind()

    day(2)
    assert rows() == []
    day(3)
    assert rows() == [("REMINDER", "hugo")]
    day(4)
    assert len(rows()) == 1
    day(5)
    assert rows() == [("REMINDER", "hugo"), ("ESCALATION", "isabelle")]
    assert [r["txn_id"] for r in fresh.escalated("isabelle")] == [txn] and not fresh.escalated("hugo")
    do(fresh, txn, "hugo", "approve", approve=True)
    assert not fresh.escalated("isabelle")


def test_the_owner_hears_of_the_notice_date(fresh):
    txn = rent(fresh, "invoice", months=4)
    move_to(fresh, date(2026, 12, 20))
    with fresh.db.tx():
        fresh.run_controls()
        fresh.run_controls()
    assert [(n["contract_id"], n["notice"]) for n in fresh.notices("sofia")] == [
        (
            pr(fresh, txn)["contract_id"],
            fresh.db.val("SELECT end_date FROM contract WHERE contract_type = 'LONG_TERM'") - timedelta(days=60),
        )
    ]


# ---- services by use ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("ok", [True, False])
def test_the_owner_confirms_a_service_by_use(fresh, ok):
    txn = rent(fresh, "invoice", price=dict(model="VARIABLE", range_pct=20))
    do(fresh, txn, "SUPPLIER", "invoice")
    n = fresh.next_action(txn)
    assert n["action"] == "confirm_use" and fresh.people_for(n, "FR01", txn) == ["sofia"]
    with pytest.raises(Denied):
        do(fresh, txn, "claire", "confirm_use", ok=True)
    with pytest.raises(Invalid):
        do(fresh, txn, "sofia", "confirm_use", ok=False)
    do(fresh, txn, "sofia", "confirm_use", ok=ok, note="Meter shows 20 % less")
    open_ = {r["kind"] for r in fresh.db.q("SELECT kind FROM invoice_exception WHERE status = 'OPEN'")}
    assert ("SERVICE" in open_) is not ok
    if not ok:
        n = fresh.next_action(txn)
        assert n["role"] == "PURCHASER" and "sofia" not in fresh.people_for(n, "FR01", txn)


def test_an_offer_without_delivery_time_or_for_the_same_day_is_compared(fresh):
    txn = buy(fresh, amount=60000, supplier_id=None, stop="rfq_award")
    rfq = fresh.db.val("SELECT rfq_id FROM rfq")
    a, b = [r["supplier_id"] for r in fresh.db.q("SELECT supplier_id FROM rfq_bid WHERE net_amount IS NOT NULL ORDER BY 1")][:2]
    fresh.db.upd("rfq_bid", dict(rfq_id=rfq, supplier_id=a), delivery_days=0)
    fresh.db.upd("rfq_bid", dict(rfq_id=rfq, supplier_id=b), delivery_days=None, quality_score=None)
    scores = {r["supplier_id"]: r["score"] for r in fresh.bid_scores(rfq) if "score" in r}
    assert scores[a] > scores[b] > 0
    do(fresh, txn, "sofia", "rfq_award", supplier_id=a, reason="Best offer")
