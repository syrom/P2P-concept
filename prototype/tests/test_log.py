"""The event log knows people only by their pseudonym, and typed texts only by their fingerprint."""
import json
import re

import pytest
from app import scenarios
from app.errors import Denied, Invalid
from app.hrtb import take_people


def test_no_name_no_employee_id_and_no_typed_text_in_the_log(full):
    rows = full.db.q("SELECT * FROM event_log")
    people = full.db.q("SELECT * FROM person")
    log = "\n".join(f"{r['actor_id']} {r['doc_id']} {r['detail']}" for r in rows)
    for p in people:
        assert p["name"] not in log and p["name"].split()[-1] not in log, p["name"]
        assert not re.search(rf"\b{p['person_id']}\b", log), p["person_id"]
    texts = full.db.q("SELECT * FROM event_text")
    assert len(texts) > 10 and not [t for t in texts if len(t["text"]) > 5 and t["text"] in log]
    known = {p["log_id"] for p in people}
    assert {r["actor_id"] for r in rows} <= known | {"SYSTEM", "SUPPLIER"} | {s["supplier_id"] for s in full.db.q("SELECT supplier_id FROM supplier")}
    assert not [a for a in full.db.q("SELECT detail FROM control_alert") if any(p["name"] in a["detail"] for p in people)]


def play(e, code="S01"):
    t = scenarios.start(e, code)
    scenarios.play(e, t)
    return t


def test_a_changed_or_removed_text_is_noticed(fresh):
    e = fresh
    t = scenarios.start(e, "S01")
    who = e.db.val("SELECT acting_id FROM approval_step WHERE status = 'PENDING' AND pr_id = (SELECT pr_id FROM requisition WHERE txn_id = ?)", t)
    e.decide(who, t, False, "Ask Karen Weiss first")
    s = e.db.one("SELECT * FROM event_text WHERE text = 'Ask Karen Weiss first'")
    assert e.verify_chain()["ok"]
    e.db.con.execute("UPDATE event_text SET text = 'Fine' WHERE seq = ?", [s["seq"]])
    assert e.verify_chain()["broken_seq"] == s["seq"]
    e.db.con.execute("DELETE FROM event_text WHERE seq = ?", [s["seq"]])
    assert e.verify_chain()["broken_seq"] == s["seq"], "deleted before its period was over"


def test_texts_leave_after_their_period_and_the_chain_stays_valid(fresh):
    e = fresh
    t = play(e, "S19")
    n = e.db.val("SELECT COUNT(*) FROM event_text")
    assert n
    e.run_controls()
    assert e.db.val("SELECT COUNT(*) FROM event_text") == n
    e.tick(days=366 * int(e.policy("TEXT_RETENTION_YEARS")))
    e.run_controls()
    assert e.db.val("SELECT COUNT(*) FROM event_text") == n, "ten full years after the year of the entry"
    e.tick(days=366)
    assert e.run_controls()["ok"]
    assert e.db.val("SELECT COUNT(*) FROM event_text") == 0
    assert json.loads(e.db.val("SELECT detail FROM event_log WHERE action = 'Expired texts deleted'"))["texts"] == n
    shown = e.readable(e.db.q("SELECT * FROM event_log WHERE txn_id = ? ORDER BY seq", t))
    assert any("Deleted after the retention period" in x["detail"] for x in shown)


def test_the_screen_shows_names(fresh):
    e = fresh
    t = play(e)
    shown = e.readable(e.db.q("SELECT * FROM event_log WHERE txn_id = ? AND action = 'Approval route built'", t))[0]["detail"]
    stored = e.db.val("SELECT detail FROM event_log WHERE txn_id = ? AND action = 'Approval route built'", t)
    assert "HR-" in stored and "HR-" not in shown
    with pytest.raises(Denied) as x:
        e.need_role("camille", "PURCHASER", "FR01")
    assert e.named(str(x.value)).startswith(e.person("camille")["name"])


def person(e, pid, **changed):
    return dict(e.db.one("SELECT * FROM person WHERE person_id = ?", pid), **changed)


@pytest.mark.parametrize("change, text", [(dict(log_id="HR-OTHER1"), "never change"), (dict(log_id=None), "no usable"), (dict(log_id="A B"), "no usable"), (dict(person_id="new"), "two people")])
def test_hrtb_must_deliver_a_stable_pseudonym(fresh, change, text):
    e = fresh
    good = person(e, "mia", job_title="Facility manager")
    with pytest.raises(Invalid, match=text):
        take_people(e.db, [good, person(e, "hugo", **change)])
    assert person(e, "mia")["job_title"] == "Facility assistant", "nothing is taken from a faulty delivery"
    take_people(e.db, [good, person(e, "hugo", person_id="new", log_id="P.4711/x", name="Nora Neu")])
    assert person(e, "mia")["job_title"] == "Facility manager"
    assert e.named("Asked P.4711/x.") == "Asked Nora Neu.", "any format of HRTB is understood"
