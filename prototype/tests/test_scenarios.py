"""Every standard purchasing transaction against its expected result."""

import re
from pathlib import Path

import pytest
from app import scenarios
from app.scenarios import SCENARIOS

REPO = Path(__file__).parents[2]


@pytest.mark.parametrize("code", SCENARIOS)
def test_scenario(full, code):
    e, db, want = full, full.db, SCENARIOS[code]["expect"]
    txn = db.val("SELECT txn_id FROM txn WHERE scenario = ?", code)
    inv = db.q("SELECT * FROM invoice WHERE txn_id = ? ORDER BY invoice_id", txn)
    ok = [i for i in inv if i["status"] == "POSTED"]

    def col(sql):
        return [r["v"] for r in db.q(sql.replace("$I", "(SELECT invoice_id FROM invoice WHERE txn_id = ? AND status = 'POSTED')"), txn)]

    got = dict(
        status=e.status(txn, e.next_action(txn)),
        approvers=col(
            "SELECT acting_id AS v FROM approval_step JOIN requisition USING (pr_id) WHERE txn_id = ? AND approval_step.status <> 'CANCELLED' ORDER BY round, seq"
        ),
        levels=col(
            "SELECT level AS v FROM approval_step JOIN requisition USING (pr_id) WHERE txn_id = ? AND level IS NOT NULL ORDER BY round, seq"
        ),
        tax_codes=col("SELECT DISTINCT tax_code AS v FROM invoice_tax WHERE invoice_id IN $I ORDER BY 1"),
        tax=float(sum(col("SELECT tax_amount AS v FROM invoice_tax WHERE invoice_id IN $I"))),
        self_assessed=float(sum(col("SELECT tax_amount AS v FROM invoice_tax WHERE treatment = 'USE_TAX' AND invoice_id IN $I"))),
        gross=float(sum(i["gross_amount"] for i in ok)),
        payable_total=float(sum(i["payable_amount"] for i in ok)),
        invoices=len(ok),
        received_by=col("SELECT received_by AS v FROM receipt JOIN purchase_order USING (po_id) WHERE txn_id = ? ORDER BY receipt_id"),
        posted_by=ok[0]["posted_by"] if ok else None,
        refused=sum(i["status"] == "REFUSED" for i in inv),
        assets=len(col("SELECT asset_id AS v FROM asset_candidate WHERE invoice_id IN $I")),
        deferrals=len(col("SELECT period AS v FROM deferral WHERE invoice_id IN $I")),
        exceptions=col("SELECT DISTINCT kind AS v FROM invoice_exception JOIN invoice USING (invoice_id) WHERE txn_id = ? ORDER BY 1"),
        formats=col("SELECT DISTINCT source_format AS v FROM invoice WHERE txn_id = ? ORDER BY 1"),
        checked=col("SELECT status AS v FROM invoice_reading WHERE txn_id = ? ORDER BY reading_id"),
        attempts=max(col("SELECT attempts AS v FROM outbound_message WHERE message_type = 'VOUCHER' AND txn_id = ?"), default=0),
        split=col(
            "SELECT dptmt_code || ' ' || CAST(CAST(SUM(amount) AS INTEGER) AS VARCHAR) AS v FROM posting_line WHERE dptmt_code IS NOT NULL AND invoice_id IN $I GROUP BY dptmt_code ORDER BY 1"
        ),
        blocked=len(col("SELECT alert_id AS v FROM control_alert WHERE rule = 'Blocked attempt' AND txn_id = ?")),
    )
    accounts = set(col("SELECT group_acct AS v FROM posting_line WHERE invoice_id IN $I"))
    for k, v in want.items():
        if k == "accounts":
            assert set(v) <= accounts, accounts
        else:
            assert got[k] == v, f"{k}: {got[k]} instead of {v}"


def test_postings_balance(full):
    rows = full.db.q(
        "SELECT invoice_id, SUM(CASE side WHEN 'D' THEN amount ELSE -amount END) AS s, COUNT(*) AS n FROM posting_line GROUP BY 1"
    )
    assert len(rows) == full.db.val("SELECT COUNT(*) FROM invoice WHERE status = 'POSTED'")
    assert all(r["s"] == 0 for r in rows)


def test_payable_equals_supplier_account(full):
    """What PSFT is asked to pay equals the credit on the supplier and card accounts."""
    for r in full.db.q("""SELECT invoice_id, payable_amount AS p, (SELECT SUM(CASE side WHEN 'C' THEN amount ELSE -amount END) FROM posting_line p
                          WHERE p.invoice_id = i.invoice_id AND group_acct IN ('401000', '404000', '467000')) AS s FROM invoice i WHERE status = 'POSTED'"""):
        assert r["p"] == r["s"], r


def test_nothing_stays_reserved(full):
    """Requested amounts are zero at the end; ordered amounts belong to running contracts only."""
    assert full.db.val("SELECT COALESCE(SUM(amount_eur), 0) FROM commitment WHERE kind = 'PRE_ENCUMBRANCE'") == 0
    open_docs = full.db.q(
        "SELECT doc_id, SUM(amount_eur) AS s FROM commitment WHERE kind = 'ENCUMBRANCE' GROUP BY 1 HAVING SUM(amount_eur) <> 0"
    )
    assert {r["doc_id"][:2] for r in open_docs} <= {"K-"}, open_docs
    assert all(r["s"] > 0 for r in open_docs)


def test_contract_uses_the_budget_of_each_year(full):
    """Rent S05: one quarter in 2026, three in 2027."""
    cid = full.db.val("SELECT contract_id FROM requisition JOIN txn USING (txn_id) WHERE scenario = 'S05'")
    got = {
        r["y"]: r["s"]
        for r in full.db.q(
            "SELECT fiscal_year AS y, SUM(c.amount_eur) AS s FROM commitment c JOIN budget USING (budget_id) WHERE kind = 'ENCUMBRANCE' AND doc_id = ? GROUP BY 1",
            cid,
        )
    }
    assert got == {2026: 0, 2027: 63000}


def test_log_uses_real_process_steps(full):
    nodes = {}
    for f in (REPO / "processes").glob("*.bpmn"):
        x = f.read_text()
        nodes[re.search(r'<(?:bpmn:)?process id="([^"]+)"', x)[1]] = set(re.findall(r'\bid="([^"]+)"', x))
    for r in full.db.q("SELECT DISTINCT process_id AS p, node_id AS n FROM event_log WHERE process_id IS NOT NULL"):
        assert r["n"] in nodes.get(r["p"], ()), r


def test_chain_detects_a_change(fresh):
    e = fresh
    from app import scenarios

    scenarios.play(e, scenarios.start(e, "S01"))
    assert e.verify_chain()["ok"]
    e.db.upd("event_log", dict(seq=3), detail="{}")
    assert e.verify_chain()["broken_seq"] == 3


def test_open_work_for_every_role():
    from conftest import world

    e = world(False)
    roles = set()
    for r in e.db.q("SELECT txn_id, ent_code FROM txn"):
        n = e.next_action(r["txn_id"])
        if n and not n.get("later"):
            roles.add(n["role"])
            assert n["role"] == "SUPPLIER" or e.people_for(n, r["ent_code"], r["txn_id"]), (r, n)
    assert {"APPROVER", "PURCHASER", "ACCOUNTANT", "SUPPLIER"} <= roles
    assert e.db.val("SELECT COUNT(*) FROM control_alert WHERE status = 'OPEN'") > 0


@pytest.mark.parametrize("day", ["2027-04-05T09:00:00", "2027-12-06T09:00:00"])
def test_cases_play_again_months_later(fresh, day):
    """The demo clock runs ahead with every case. Cases with a date of their own must still start."""
    fresh.db.set_state("now", day)
    for code in ("S04", "S10", "S38", "S39", "S42"):
        txn = scenarios.one(fresh, scenarios.start, code)
        scenarios.play(fresh, txn)
        assert fresh.status(txn, fresh.next_action(txn)) == SCENARIOS[code]["expect"]["status"], code
