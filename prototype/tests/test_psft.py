"""Hand-over to PSFT: content of the voucher, refusal and repeat, daily comparison, repeat of engine commands."""

import json
from decimal import Decimal

import pytest
from app import psft, scenarios
from app.errors import Denied, Invalid


def vouchers(e, code):
    return [
        json.loads(r["payload"])
        for r in e.db.q(
            "SELECT payload FROM outbound_message JOIN txn USING (txn_id) WHERE scenario = ? AND message_type = 'VOUCHER' ORDER BY message_id",
            code,
        )
    ]


def refused(e):
    txn = scenarios.one(e, scenarios.start, "S36")
    scenarios.play(e, txn, "resend")
    return txn


def done(e, *codes):
    """Plays the cases to the end and returns their invoices."""
    txns = [scenarios.one(e, scenarios.start, c) for c in codes]
    for t in txns:
        scenarios.play(e, t)
    return [r["invoice_id"] for t in txns for r in e.db.q("SELECT invoice_id FROM invoice WHERE txn_id = ?", t)]


def total(rows, key):
    return sum((Decimal(r[key]) for r in rows), Decimal(0))


def test_every_posted_invoice_has_its_voucher_number(full):
    assert full.db.val("SELECT COUNT(*) FROM invoice WHERE status = 'POSTED'") == full.db.val("SELECT COUNT(*) FROM psft_voucher") > 30
    assert not full.db.q("SELECT 1 FROM outbound_message WHERE status <> 'CONFIRMED' AND message_type = 'VOUCHER'")
    assert {r["s"] for r in full.db.q("SELECT DISTINCT payment_status AS s FROM psft_voucher")} == {"NONE", "OPEN", "PAID"}


def test_voucher_goes_to_the_business_unit_of_psft(full):
    for p in vouchers(full, "S07") + vouchers(full, "S01"):
        units = {r["BUSINESS_UNIT"] for k, rows in p.items() if k.endswith("STG") for r in (rows if isinstance(rows, list) else [rows])}
        assert len(units) == 1 and units < {"DE001", "FR001"}


def test_voucher_carries_what_the_specification_names(full):
    debit, annual, rent, card = (vouchers(full, c)[0] for c in ("S07", "S06", "S05", "S08"))
    assert debit["VCHR_PYMNT_STG"][0]["PYMNT_METHOD"] == "DIRECT_DEBIT" and debit["p2p"]["mandate"] == "SEPA-DE-0007"
    assert len(annual["p2p"]["prepaid_schedule"]) == 12 and total(annual["p2p"]["prepaid_schedule"], "amount") == 36000
    assert rent["p2p"]["lease_accounting_review"] is True
    assert card["VCHR_PYMNT_STG"] == [], "PSFT must not pay a card purchase"
    two = vouchers(full, "S04")[0]
    assert {t["tax_code"] for t in two["p2p"]["tax"]} == {"FR-I055", "FR-I20"} and total(two["p2p"]["tax"], "tax_amount") == 262


def test_amounts_are_text_and_agree(full):
    for r in full.db.q("SELECT payload FROM outbound_message WHERE target = 'PSFT' AND message_type = 'VOUCHER'"):
        p = json.loads(r["payload"], parse_float=lambda x: pytest.fail(f"{x} is a floating-point number"))
        assert total(p["VCHR_DIST_STG"], "MONETARY_AMOUNT") == 0
        assert not p["VCHR_PYMNT_STG"] or total(p["VCHR_PYMNT_STG"], "PYMNT_GROSS_AMT") == Decimal(p["p2p"]["payable_amount"])


def test_refused_voucher_stops_before_kyriba(fresh):
    e = fresh
    txn = refused(e)
    m = e.db.one("SELECT * FROM outbound_message WHERE txn_id = ? AND message_type = 'VOUCHER'", txn)
    assert (m["status"], m["attempts"]) == ("FAILED", 1) and "payment address" in m["error"]
    assert not e.db.q("SELECT 1 FROM outbound_message WHERE txn_id = ? AND target = 'KYRIBA'", txn)
    assert e.status(txn, e.next_action(txn)) == "Voucher refused by PSFT"
    assert ("post_and_hand_over", "correct_voucher", m["ref_id"]) in e.open_steps()
    actions = {r["action"] for r in e.db.q("SELECT action FROM event_log WHERE txn_id = ?", txn)}
    assert "Voucher refused by PSFT" in actions and not actions & {"Voucher confirmed by PSFT", "Invoice completed"}


def test_only_an_accountant_sends_again_and_says_why(fresh):
    e = fresh
    txn = refused(e)
    before = e.db.val("SELECT payload FROM outbound_message WHERE txn_id = ? AND message_type = 'VOUCHER'", txn)
    who = e.people_for(e.next_action(txn), "FR01", txn)[0]
    with pytest.raises(Denied):
        e.perform(txn, "camille", "resend", dict(reason="Please"))
    with pytest.raises(Invalid):
        e.perform(txn, who, "resend", dict(reason=" "))
    scenarios.one(e, e.perform.__func__, txn, who, "resend", dict(reason="Address added"))
    m = e.db.one("SELECT * FROM outbound_message WHERE txn_id = ? AND message_type = 'VOUCHER'", txn)
    assert (m["status"], m["attempts"], m["payload"]) == ("CONFIRMED", 2, before)
    assert e.status(txn, e.next_action(txn)) == "Complete"


def test_the_same_message_twice_gives_one_voucher(full):
    db = full.db
    m = db.one("SELECT payload, ref_id FROM outbound_message WHERE message_type = 'VOUCHER' ORDER BY message_id LIMIT 1")
    n = db.val("SELECT COUNT(*) FROM sim_psft_voucher")
    assert psft.voucher_build(db, m["payload"], 1) == (
        db.val("SELECT voucher_id FROM psft_voucher WHERE invoice_id = ?", m["ref_id"]),
        None,
    )
    assert db.val("SELECT COUNT(*) FROM sim_psft_voucher") == n


def test_simulated_psft_refuses_wrong_messages(full):
    db = full.db
    good = json.loads(db.val("SELECT payload FROM outbound_message WHERE message_type = 'VOUCHER' ORDER BY message_id LIMIT 1"))
    good["VCHR_HDR_STG"]["VCHR_BLD_KEY"] = "INV-NEW"
    for part, key, value, text in (
        ("VCHR_DIST_STG", "MONETARY_AMOUNT", "1.00", "not equal"),
        ("VCHR_PYMNT_STG", "PYMNT_GROSS_AMT", "1.00", "payment schedule"),
    ):
        bad = json.loads(json.dumps(good))
        bad[part][0][key] = value
        assert text in psft.voucher_build(db, json.dumps(bad), 1)[1]
    good["VCHR_HDR_STG"]["BUSINESS_UNIT"] = "FR01"
    assert "does not exist" in psft.voucher_build(db, json.dumps(good), 1)[1]


def test_daily_comparison_finds_differences(fresh):
    e, db = fresh, fresh.db
    keys = done(e, "S01", "S02", "S04")

    def rules():
        return {
            (r["rule"], r["detail"].split(" ")[0].rstrip(":"))
            for r in db.q("SELECT rule, detail FROM control_alert WHERE rule LIKE 'Voucher %'")
        }  # noqa: E731

    scenarios.one(e, type(e).run_controls)
    assert rules() == set(), "nothing to report while both agree"
    db.con.execute("DELETE FROM sim_psft_voucher WHERE build_key = ?", [keys[0]])
    db.con.execute("UPDATE sim_psft_voucher SET gross = gross + 1 WHERE build_key = ?", [keys[1]])
    db.con.execute("UPDATE sim_psft_voucher SET build_key = 'INV-9999' WHERE build_key = ?", [keys[2]])
    scenarios.one(e, type(e).run_controls)
    assert rules() == {
        ("Voucher missing in PSFT", keys[0]),
        ("Voucher missing in PSFT", keys[2]),
        ("Voucher differs from invoice", keys[1]),
        ("Voucher without invoice", "PSFT"),
    }


def test_payment_status_comes_from_psft(fresh):
    e, db = fresh, fresh.db
    inv = e.row("invoice", "invoice_id", done(e, "S01")[0])
    assert db.val("SELECT payment_status FROM psft_voucher") == "OPEN"
    e.tick(days=(inv["due_date"] - e.now.date()).days + 1)
    scenarios.one(e, type(e).run_controls)
    assert db.one("SELECT payment_status, paid_on FROM psft_voucher WHERE invoice_id = ?", inv["invoice_id"]) == dict(
        payment_status="PAID", paid_on=inv["due_date"]
    )


def test_supervision_repeats_a_failed_engine_command(fresh):
    e, db = fresh, fresh.db
    db.ins(
        "process_command",
        seq=9001,
        business_key="T-0001",
        action="COMPLETE",
        process_id="requisition_to_order",
        node_id="approve",
        assignee_id=None,
        variables="{}",
        target_id=None,
        status="FAILED",
        created_at=e.now,
    )
    with pytest.raises(Denied):
        e.retry_command("camille", 9001)
    e.retry_command("nadia", 9001)
    assert db.val("SELECT status FROM process_command WHERE seq = 9001") == "QUEUED"
    with pytest.raises(Invalid):
        e.retry_command("nadia", 9001)
