"""Runs the target schema on a real PostgreSQL and tries to break its controls.

Needs an empty database whose URL is in P2P_PG_URL (superuser, throw-away). Skipped otherwise.
"""

import os
import threading
from datetime import date
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
URL = os.environ.get("P2P_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="P2P_PG_URL not set")
DB = Path(__file__).resolve().parents[2] / "db"

SEED = """
INSERT INTO ent VALUES ('FR01','A',true,'FR',NULL,'EU_VAT','EUR',false,'FR01','FR1'), ('DE01','B',false,'DE',NULL,'EU_VAT','EUR',false,'DE01','DE1');
INSERT INTO person VALUES ('P1','Requester','FR01','D1',NULL,'x',true,'HR-AAAAA2'), ('P2','Manager','FR01','D1',NULL,'x',true,'HR-AAAAA3');
INSERT INTO site VALUES ('A1','FR01','Site','x','FR',NULL,true,true), ('A2','DE01','Site','x','DE',NULL,true,true);
INSERT INTO dptmt VALUES ('D1','Dept','FR01','P2');
INSERT INTO supplier VALUES ('S1','Sup','FR',NULL,NULL,NULL,'EUR',30,'EMAIL',false,true);
INSERT INTO group_acct VALUES ('60','Exp','EXPENSE'), ('40','Pay','PAYABLE');
INSERT INTO txn VALUES ('T1','t','FR01',NULL,now()), ('T2','t','DE01',NULL,now());
INSERT INTO requisition (pr_id,txn_id,site_id,ent_code,requester_id,title,justification,channel,coding_basis,dptmt_code,currency,total_net,total_eur,payment_type,advance_pct,status,created_at)
  VALUES ('R1','T1','A1','FR01','P1','t','j','ONE_OFF','DPTMT','D1','EUR',10,10,'STANDARD',0,'PENDING_APPROVAL',now()),
         ('R2','T2','A2','DE01','P1','t','j','ONE_OFF','DPTMT','D1','EUR',10,10,'STANDARD',0,'PENDING_APPROVAL',now());
"""
INVOICE = """INSERT INTO invoice (invoice_id,txn_id,doc_type,supplier_invoice_no,ent_code,supplier_id,issue_date,tax_point,due_date,currency,net_amount,tax_charged,
  gross_amount,advance_deducted,payable_amount,payment_type,intake_channel,status,received_at,source_format,source_profile,source_file,source_sha256)
  VALUES (%s,'T1','INVOICE',%s,'FR01','S1',current_date,current_date,current_date,'EUR',10,0,10,0,10,'STANDARD','PEPPOL',%s,now(),'UBL','EN 16931','','')"""


@pytest.fixture(scope="module")
def con():
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute((DB / "core.sql").read_text())
        c.execute((DB / "postgres_hardening.sql").read_text())
        c.execute(SEED)
        yield c


def test_parallel_writers_keep_one_chain(con):
    def write(n):
        with psycopg.connect(URL, autocommit=True) as c:
            for i in range(50):
                c.execute("SELECT append_event('P1','REQUESTER','TEST',NULL,%s,NULL,NULL,'{}')", (f"{n}-{i}",))

    ts = [threading.Thread(target=write, args=(n,)) for n in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert con.execute("SELECT count(*), max(seq) FROM event_log").fetchone() == (400, 400)
    assert con.execute("SELECT * FROM verify_event_log()").fetchall() == []


@pytest.mark.parametrize("sql", ["UPDATE event_log SET detail='x' WHERE seq=5", "DELETE FROM event_log", "TRUNCATE event_log"])
def test_event_log_is_append_only(con, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute(sql)


def test_tampering_by_a_dba_is_detected(con):
    con.execute("ALTER TABLE event_log DISABLE TRIGGER USER")
    con.execute("UPDATE event_log SET detail='{\"forged\":1}' WHERE seq=5")
    assert con.execute("SELECT * FROM verify_event_log()").fetchall() == [(5, "content")]
    con.execute("UPDATE event_log SET detail='{}' WHERE seq=5")
    con.execute("ALTER TABLE event_log ENABLE TRIGGER USER")
    assert con.execute("SELECT * FROM verify_event_log()").fetchall() == []


def test_requester_cannot_approve_or_order(con):
    with pytest.raises(psycopg.errors.RaiseException, match="SoD"):
        con.execute(
            "INSERT INTO approval_step (step_id,pr_id,round,seq,approver_id,acting_id,basis,status,decided_at,comment) VALUES ('A1','R1',1,1,'P2','P1','DPTMT_HIERARCHY','APPROVED',now(),NULL)"
        )
    with pytest.raises(psycopg.errors.RaiseException, match="SoD"):
        con.execute("INSERT INTO purchase_order VALUES ('PO1','T1','R1','FR01','S1','A1','P1','EUR',10,'STANDARD',30,0,'SENT',now())")
    con.execute(
        "INSERT INTO approval_step (step_id,pr_id,round,seq,approver_id,acting_id,basis,status,decided_at,comment) VALUES ('A2','R1',1,1,'P2','P2','DPTMT_HIERARCHY','APPROVED',now(),NULL)"
    )


def test_postings_must_balance_and_closed_invoices_freeze(con):
    con.execute(INVOICE, ("I1", "INV-001", "READY"))
    with pytest.raises(psycopg.errors.RaiseException, match="out of balance"):
        with con.transaction():
            con.execute("INSERT INTO posting_line VALUES ('I1',1,'D','60','60',NULL,NULL,10,'x')")
    with con.transaction():
        con.execute("INSERT INTO posting_line VALUES ('I1',1,'D','60','60',NULL,NULL,10,'x'), ('I1',2,'C','40','40',NULL,NULL,10,'x')")
    con.execute("UPDATE invoice SET status='POSTED' WHERE invoice_id='I1'")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        con.execute("UPDATE invoice SET net_amount=1 WHERE invoice_id='I1'")


def test_duplicate_may_be_refused_but_not_posted(con):
    con.execute(INVOICE, ("I2", "inv 001", "EXCEPTION"))
    with pytest.raises(psycopg.errors.UniqueViolation):
        con.execute("UPDATE invoice SET status='POSTED' WHERE invoice_id='I2'")
    con.execute("UPDATE invoice SET status='REFUSED' WHERE invoice_id='I2'")


def test_only_the_function_writes_the_log(con):
    for role in ("p2p_app", "p2p_worker"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), con.transaction():
            con.execute(f"SET LOCAL ROLE {role}")
            con.execute("INSERT INTO event_log VALUES (999,now(),'x','x','x',NULL,NULL,NULL,NULL,'{}','x','y')")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), con.transaction():
        con.execute("SET LOCAL ROLE p2p_audit")
        con.execute("DELETE FROM requisition")


@pytest.fixture(scope="module")
def demo(con):
    """All played scenarios in PostgreSQL. Loading them already proves foreign keys and checks."""
    pytest.importorskip("duckdb")
    import re
    import sys

    sys.path.insert(0, str(DB.parent / "prototype"))
    from app import scenarios, seed
    from app.db import DB as Duck
    from app.engine import Engine

    src = Duck()
    seed.load(src)
    scenarios.load_demo(Engine(src), full=True)
    core = (DB / "core.sql").read_text(encoding="utf-8")
    tables = re.findall(r"CREATE TABLE (\w+)", core)
    con.execute("DROP DATABASE IF EXISTS p2p_demo")
    con.execute("CREATE DATABASE p2p_demo")
    with psycopg.connect(URL, dbname="p2p_demo", autocommit=True) as pg:
        pg.execute(core)
        with pg.transaction():
            for t in tables:
                rows = src.q(f"SELECT * FROM {t}")
                if rows:
                    cols = list(rows[0])
                    pg.cursor().executemany(
                        f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [list(r.values()) for r in rows]
                    )
        pg.execute((DB / "postgres_hardening.sql").read_text(encoding="utf-8"))
        yield pg, src


def test_prototype_data_satisfies_the_target_schema(demo):
    pg, src = demo
    assert pg.execute("SELECT count(*) FROM event_log").fetchone()[0] == src.val("SELECT count(*) FROM event_log") > 300
    assert pg.execute("SELECT * FROM verify_event_log()").fetchall() == []
    assert (
        pg.execute(
            "SELECT invoice_id FROM posting_line GROUP BY 1 HAVING sum(CASE side WHEN 'D' THEN amount ELSE -amount END) <> 0"
        ).fetchall()
        == []
    )


# ---- reading and writing rights -------------------------------------------------
KEYS = dict(
    txn="txn_id",
    requisition="pr_id",
    requisition_line="pr_id",
    cost_share="pr_id",
    approval_step="step_id",
    rfq="rfq_id",
    rfq_bid="rfq_id",
    purchase_order="po_id",
    po_line="po_id",
    receipt="receipt_id",
    receipt_line="receipt_id",
    contract="contract_id",
    contract_schedule="contract_id",
    invoice="invoice_id",
    invoice_line="invoice_id",
    invoice_tax="invoice_id",
    invoice_exception="exception_id",
    posting_line="invoice_id",
    asset_candidate="asset_id",
    deferral="invoice_id",
    psft_voucher="invoice_id",
    advance_settlement="final_invoice_id",
    budget="budget_id",
    commitment="commitment_id",
    outbound_message="message_id",
    event_log="seq",
    event_text="seq",
    ledger_anchor="anchor_hour",
    ledger_timestamp="anchor_hour",
    control_alert="alert_id",
    ai_suggestion="suggestion_id",
    invoice_reading="reading_id",
    request_key="request_key",
    reminder="reminder_id",
)


def expected(src, who):
    """The rule of docs/05 written a second time, in Python and without SQL: {table: visible keys}."""
    T = {t: src.q(f"SELECT * FROM {t}") for t in [*KEYS, "role_assignment", "dptmt", "project", "delegation", "person"]}
    alias = next((p["log_id"] for p in T["person"] if p["person_id"] == who), None)
    has = lambda *roles: {r["ent_code"] for r in T["role_assignment"] if r["person_id"] == who and r["role"] in roles}  # noqa: E731
    wide, boss = has("PURCHASER", "ACCOUNTANT", "SUPERVISOR"), bool(has("SUPERVISOR"))
    own = {r["pr_id"] for r in T["requisition"] if r["requester_id"] == who}
    approves = {r["pr_id"] for r in T["approval_step"] if who in (r["approver_id"], r["acting_id"]) and r["status"] != "CANCELLED"}
    pr = {r["pr_id"]: r for r in T["requisition"]}
    away = {
        r["delegator_id"]
        for r in T["delegation"]
        if (r["delegate_id"], r["task"], r["status"]) == (who, "RECEIPT", "ACTIVE") and r["valid_from"] <= date.today() <= r["valid_to"]
    }
    order = {r["po_id"]: r["pr_id"] for r in T["purchase_order"]}
    receives = {p for p, r in pr.items() if r["requester_id"] in away} - approves | {
        order[r["po_id"]] for r in T["receipt"] if r["received_by"] == who
    }
    own_txn = {pr[p]["txn_id"] for p in own | receives}
    ent = {r["txn_id"]: r["ent_code"] for r in T["txn"]}
    codes = {("DPTMT", d["dptmt_code"]) for d in T["dptmt"] if d["manager_id"] == who} | {
        ("PROJ", p["proj_code"]) for p in T["project"] if p["owner_id"] == who
    }
    late = {
        p for p, r in pr.items() if any((m["txn_id"], m["person_id"], m["kind"]) == (r["txn_id"], who, "ESCALATION") for m in T["reminder"])
    }
    see = {}
    see["reminder"] = {m["reminder_id"] for m in T["reminder"] if boss or m["person_id"] == who}
    see["requisition"] = {p for p, r in pr.items() if r["ent_code"] in wide} | own | approves | receives | late
    see["txn"] = {t for t, e in ent.items() if e in wide} | {pr[p]["txn_id"] for p in own | approves | receives | late}
    see["purchase_order"] = {r["po_id"] for r in T["purchase_order"] if r["ent_code"] in wide or r["pr_id"] in own | receives}
    see["invoice"] = {r["invoice_id"] for r in T["invoice"] if r["ent_code"] in wide or r["txn_id"] in own_txn}
    see["contract"] = {
        r["contract_id"] for r in T["contract"] if r["contract_type"] == "FRAMEWORK" or r["ent_code"] in wide or r["owner_id"] == who
    } | {pr[p]["contract_id"] for p in own | approves} - {None}
    see["budget"] = {r["budget_id"] for r in T["budget"] if r["ent_code"] in wide or (r["dimension"], r["code"]) in codes}
    see["rfq"] = {r["rfq_id"] for r in T["rfq"] if r["pr_id"] in see["requisition"]}
    see["rfq_bid"] = {r["rfq_id"] for r in T["rfq"] if pr[r["pr_id"]]["ent_code"] in wide}
    see["outbound_message"] = {r["message_id"] for r in T["outbound_message"] if ent[r["txn_id"]] in wide}
    see["event_log"] = {
        r["seq"]
        for r in T["event_log"]
        if r["actor_id"] == alias or r["txn_id"] in own_txn or ent.get(r["txn_id"]) in wide or boss and not r["txn_id"]
    }
    see["ledger_timestamp"] = see["request_key"] = set()  # empty in the prototype
    see["ledger_anchor"] = {r["anchor_hour"] for r in T["ledger_anchor"] if boss}
    see["control_alert"] = {r["alert_id"] for r in T["control_alert"] if boss}
    see["ai_suggestion"] = {r["suggestion_id"] for r in T["ai_suggestion"] if boss or r["person_id"] == who}
    see["invoice_reading"] = {
        r["reading_id"]
        for r in T["invoice_reading"]
        if (r["ent_code"] in has("ACCOUNTANT", "SUPERVISOR") if r["ent_code"] else has("ACCOUNTANT", "SUPERVISOR"))
    }
    see["receipt"] = {r["receipt_id"] for r in T["receipt"] if r["po_id"] in see["purchase_order"]}
    for child, parent, key in [
        ("requisition_line", "requisition", "pr_id"),
        ("cost_share", "requisition", "pr_id"),
        ("approval_step", "requisition", "pr_id"),
        ("po_line", "purchase_order", "po_id"),
        ("receipt_line", "receipt", "receipt_id"),
        ("contract_schedule", "contract", "contract_id"),
        ("event_text", "event_log", "seq"),
        ("commitment", "budget", "budget_id"),
        ("advance_settlement", "invoice", "final_invoice_id"),
        *(
            (t, "invoice", "invoice_id")
            for t in ("invoice_line", "invoice_tax", "invoice_exception", "posting_line", "asset_candidate", "deferral", "psft_voucher")
        ),
    ]:
        see[child] = {r[KEYS[child]] for r in T[child] if r[key] in see[parent]}
    return see


class As:
    """One person's connection: application role and person, everything rolled back at the end."""

    def __init__(self, pg, who, role="p2p_app"):
        self.pg, self.who, self.role = pg, who, role

    def __enter__(self):
        self.t = self.pg.transaction(force_rollback=True)
        self.t.__enter__()
        self.pg.execute(f"SET LOCAL ROLE {self.role}")
        self.pg.execute("SELECT set_config('p2p.person', %s, true)", (self.who,))
        return self

    def __exit__(self, *x):
        return self.t.__exit__(*x)

    def keys(self, table):
        return {r[0] for r in self.pg.execute(f"SELECT {KEYS[table]} FROM {table}")}

    def changed(self, sql, *args):
        """Rows changed, or None when refused."""
        try:
            with self.pg.transaction():
                return self.pg.execute(sql, args).rowcount
        except psycopg.errors.InsufficientPrivilege:
            return None


def test_every_person_sees_exactly_the_rows_of_the_rule(demo):
    pg, src = demo
    for who in [r["person_id"] for r in src.q("SELECT person_id FROM person")]:
        rule = expected(src, who)
        with As(pg, who) as me:
            for t in KEYS:
                assert me.keys(t) == rule[t], f"{who} on {t}"


def test_approver_from_another_ent_sees_only_the_requisition(demo):
    pg, src = demo
    r = src.one("""SELECT s.acting_id, q.* FROM approval_step s JOIN requisition q USING (pr_id) JOIN person p ON p.person_id = s.acting_id JOIN purchase_order o USING (pr_id)
                   WHERE p.ent_code <> q.ent_code AND NOT EXISTS (SELECT 1 FROM role_assignment a WHERE a.person_id = s.acting_id AND a.role IN ('PURCHASER', 'ACCOUNTANT', 'SUPERVISOR')) LIMIT 1""")
    with As(pg, r["acting_id"]) as me:
        for t, n in dict(requisition=1, requisition_line=None, approval_step=None, purchase_order=0, invoice=0).items():
            found = pg.execute(
                f"SELECT count(*) FROM {t} WHERE {'txn_id' if t == 'invoice' else 'pr_id'} = %s",
                (r["txn_id"] if t == "invoice" else r["pr_id"],),
            ).fetchone()[0]
            assert found == n if n is not None else found > 0, t
        assert me.changed("UPDATE approval_step SET comment = 'x' WHERE pr_id = %s", r["pr_id"]) is None, "decided"
    with pg.transaction(force_rollback=True):
        pg.execute("ALTER TABLE approval_step DISABLE TRIGGER freeze_row")
        pg.execute("UPDATE approval_step SET status = 'PENDING', decided_at = NULL WHERE pr_id = %s", (r["pr_id"],))
        pg.execute("ALTER TABLE approval_step ENABLE TRIGGER freeze_row")
        with As(pg, r["acting_id"]) as me:
            assert me.changed("UPDATE approval_step SET comment = 'x' WHERE pr_id = %s", r["pr_id"])


def test_no_person_no_rows_and_other_roles_see_all(demo):
    pg, src = demo
    pg.execute(
        "INSERT INTO person SELECT 'gone', 'Gone', ent_code, dptmt_code, manager_id, job_title, false, 'HR-GGGGGG' FROM person WHERE person_id = 'sofia'"
    )
    pg.execute("INSERT INTO role_assignment SELECT 'gone', role, ent_code FROM role_assignment WHERE person_id = 'sofia'")
    for who in ("", "nobody", "gone"):
        with As(pg, who) as me:
            assert not {t for t in KEYS if me.keys(t)}
    for role in ("p2p_worker", "p2p_audit"):
        with As(pg, "", role):
            for t in KEYS:
                assert pg.execute(f"SELECT count(*) FROM {t}").fetchone()[0] == src.val(f"SELECT count(*) FROM {t}")


SUB = "INSERT INTO delegation VALUES (%s, %s, %s, %s, current_date, current_date, %s, 'ACTIVE', now(), now())"


def test_substitutes_for_receipts(demo):
    """Jonas sees and confirms Lena's purchases while he stands in for her. An approver of the purchase cannot, not even past the program."""
    pg, src = demo
    r = src.one(
        """SELECT q.pr_id, o.po_id FROM requisition q JOIN purchase_order o USING (pr_id) WHERE requester_id = 'camille' AND NOT EXISTS (SELECT 1 FROM receipt x WHERE x.po_id = o.po_id AND received_by <> 'camille') ORDER BY 1 LIMIT 1"""
    )
    new = "INSERT INTO receipt (receipt_id, po_id, received_by, on_behalf_of, received_at) VALUES ('GR-X', %s, %s, 'camille', now())"
    with As(pg, "jonas") as me:
        assert r["pr_id"] not in me.keys("requisition") and me.changed(new, r["po_id"], "jonas") is None
    with pg.transaction(force_rollback=True):
        for n, who in enumerate(("jonas", "hugo")):
            pg.execute(SUB, (f"SB-{n}", "RECEIPT", "camille", who, "camille"))
        with As(pg, "jonas") as me:
            assert {r["pr_id"]} <= me.keys("requisition") and {r["po_id"]} <= me.keys("purchase_order")
            assert me.changed("UPDATE purchase_order SET status = status WHERE po_id = %s", r["po_id"]) == 1
            assert me.changed("UPDATE requisition SET title = 'x' WHERE pr_id = %s", r["pr_id"]) == 0
            assert me.changed(new, r["po_id"], "jonas") == 1
        with (
            As(pg, "", "p2p_worker") as me,
            pytest.raises(psycopg.errors.RaiseException, match="approver cannot confirm"),
            pg.transaction(),
        ):
            pg.execute(new, (r["po_id"], "hugo"))
        pg.execute("UPDATE delegation SET valid_from = current_date - 9, valid_to = current_date - 1 WHERE delegation_id = 'SB-0'")
        with As(pg, "jonas") as me:
            assert r["pr_id"] not in me.keys("requisition")


def test_substitute_never_approves_twice(demo):
    pg, src = demo
    pid = src.val("SELECT pr_id FROM requisition JOIN txn USING (txn_id) WHERE scenario = 'S27'")
    with pg.transaction(force_rollback=True), pytest.raises(psycopg.errors.RaiseException, match="twice"), pg.transaction():
        pg.execute("ALTER TABLE approval_step DISABLE TRIGGER freeze_row")
        pg.execute("UPDATE approval_step SET acting_id = 'karen' WHERE pr_id = %s AND acting_id = 'philippe'", (pid,))


def test_writing_follows_the_same_borders(demo):
    pg, src = demo
    pr = src.one("SELECT * FROM requisition WHERE requester_id = 'camille' ORDER BY pr_id LIMIT 1")
    new = """INSERT INTO requisition (pr_id,txn_id,site_id,ent_code,requester_id,title,justification,channel,coding_basis,dptmt_code,currency,total_net,total_eur,payment_type,advance_pct,status,created_at)
             SELECT 'PR-X',txn_id,site_id,%s,%s,title,justification,channel,coding_basis,dptmt_code,currency,total_net,total_eur,payment_type,advance_pct,status,created_at FROM requisition WHERE pr_id = %s"""
    with As(pg, "camille") as me:
        assert me.changed(new, "FR01", "camille", pr["pr_id"]) == 1
        assert me.changed(new, "DE01", "camille", pr["pr_id"]) is None  # an ENT without a role
        assert me.changed(new, "FR01", "hugo", pr["pr_id"]) is None  # in the name of somebody else
        assert me.changed("UPDATE requisition SET title = 'x' WHERE requester_id <> 'camille'") == 0
        assert me.changed("INSERT INTO role_assignment VALUES ('camille', 'ACCOUNTANT', 'FR01')") is None
        assert me.changed("UPDATE approval_level SET above_eur = 1") is None
        assert me.changed(SUB, "SB-X", "RECEIPT", "camille", "hugo", "camille") == 1
        assert me.changed(SUB, "SB-Y", "APPROVAL", "hugo", "camille", "camille") is None  # in the name of the manager
        assert me.changed(SUB, "SB-Y", "RECEIPT", "camille", "hugo", "hugo") is None  # somebody else as author
        assert me.changed("UPDATE delegation SET status = 'ENDED' WHERE delegator_id = 'david'") == 0
        assert me.changed("INSERT INTO control_alert VALUES ('A-X', 'Blocked attempt', 'LOW', NULL, 'x', 'OPEN', NULL, NULL, now())") == 1
        assert me.changed("UPDATE catalogue_item SET price = 1") == 0
        assert me.changed("INSERT INTO process_step VALUES ('j', 'p', 'n', '{}', now())") is None
    with As(pg, "nadia") as me:  # supervision reads documents and changes only findings
        for t, c in dict(requisition="title", purchase_order="status", contract="title", invoice_exception="detail").items():
            assert me.changed(f"UPDATE {t} SET {c} = 'x'") == 0, t
        assert me.changed("UPDATE control_alert SET conclusion = 'x'") > 0
    with As(pg, "ryan") as me:  # accounting for North America
        ents = {r[0] for r in pg.execute("SELECT p2p_ents('ACCOUNTANT')")}
        assert ents and "FR01" not in ents
        assert (
            me.changed(
                "UPDATE invoice_exception SET detail = 'x' WHERE invoice_id IN (SELECT invoice_id FROM invoice WHERE ent_code = 'FR01')"
            )
            == 0
        )
        inv = src.val("SELECT invoice_id FROM invoice WHERE ent_code = 'FR01' LIMIT 1")
        assert me.changed("INSERT INTO invoice_exception VALUES ('E-X', %s, 'AMOUNT', 'x', 'ACCOUNTANT', 'OPEN', NULL, NULL)", inv) is None


def test_pages_of_invoices_without_data(demo):
    pg, src = demo
    r = src.one("SELECT * FROM invoice_reading WHERE status = 'CONFIRMED' AND ent_code = 'US01'")
    free = """INSERT INTO invoice_reading (reading_id, source_file, source_sha256, channel, method, proposal, second_person, status, received_at) VALUES ('RD-X', 'x', 'x', 'EMAIL', 'NONE', '{}', false, 'OPEN', now())"""
    with pg.transaction(force_rollback=True):
        pg.execute(free)
        for who, sees in dict(claire=True, nadia=True, camille=False, marc=False).items():
            with As(pg, who) as me:
                assert ("RD-X" in me.keys("invoice_reading")) is sees, who
        with As(pg, "claire") as me:
            assert me.changed("UPDATE invoice_reading SET status = 'RETURNED' WHERE reading_id = 'RD-X'") == 1
        with As(pg, "nadia") as me:
            assert me.changed("UPDATE invoice_reading SET status = 'RETURNED' WHERE reading_id = 'RD-X'") == 0
        with pytest.raises(psycopg.errors.UniqueViolation), pg.transaction():
            pg.execute(free.replace("RD-X", "RD-Y"))
    for sql in (
        "UPDATE invoice_reading SET confirmed = '{}' WHERE reading_id = %s",
        "UPDATE invoice_reading SET source_file = 'x' WHERE reading_id = %s",
        "UPDATE invoice_reading SET second_person = NOT second_person WHERE reading_id = %s",
        "DELETE FROM invoice_reading WHERE reading_id = %s",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="is closed"), pg.transaction():
            pg.execute(sql, (r["reading_id"],))


def test_who_typed_an_amount_does_not_release(demo):
    pg, src = demo
    r = src.one("SELECT r.*, i.txn_id AS t FROM invoice_reading r JOIN invoice i USING (invoice_id) WHERE r.status = 'CONFIRMED' LIMIT 1")
    copy = """INSERT INTO invoice (invoice_id,txn_id,doc_type,supplier_invoice_no,ent_code,supplier_id,issue_date,tax_point,due_date,currency,net_amount,tax_charged,gross_amount,advance_deducted,payable_amount,payment_type,intake_channel,
              status,received_at,source_format,source_profile,source_file,source_sha256) SELECT 'INV-X',txn_id,doc_type,'NEW-1',ent_code,supplier_id,issue_date,tax_point,due_date,currency,net_amount,tax_charged,gross_amount,advance_deducted,
              payable_amount,payment_type,intake_channel,'READY',received_at,source_format,source_profile,source_file,'typed' FROM invoice WHERE invoice_id = %s"""
    with pg.transaction(force_rollback=True):
        pg.execute(copy, (r["invoice_id"],))
        pg.execute("""INSERT INTO invoice_reading (reading_id, source_file, source_sha256, channel, method, proposal, confirmed, second_person, status, received_at, checked_by, checked_at)
                      VALUES ('RD-X', 'x', 'typed', 'EMAIL', 'NONE', '{}', '{}', true, 'CONFIRMED', now(), 'ryan', now())""")
        for who in ("ryan", "SYSTEM"):
            with pytest.raises(psycopg.errors.RaiseException, match="another accountant"), pg.transaction():
                pg.execute("UPDATE invoice SET posted_by = %s WHERE invoice_id = 'INV-X'", (who,))
        pg.execute("UPDATE invoice SET posted_by = 'yves' WHERE invoice_id = 'INV-X'")


def test_every_table_is_covered(demo):
    """A new table must be placed on purpose: with row rules, or in this list of data everybody may read."""
    pg, _ = demo
    free = {
        r[0]
        for r in pg.execute(
            "SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace AND NOT relrowsecurity"
        )
    }
    assert free == {
        "ent",
        "group_acct",
        "local_acct",
        "person",
        "role_assignment",
        "dptmt",
        "project",
        "project_approver",
        "approval_level",
        "fx_rate",
        "supplier",
        "category",
        "tax_rule",
        "policy",
        "price_index",
        "site",
        "posting_rule",
    }


def test_the_original_of_an_invoice_only_for_accountants_and_supervision(demo):
    """The requester sees the invoice, but not the file with the bank account."""
    pg, _ = demo
    inv, txn = pg.execute(
        "SELECT invoice_id, txn_id FROM invoice JOIN txn USING (txn_id) JOIN requisition USING (txn_id) WHERE txn.ent_code = 'FR01' AND requester_id = 'camille' LIMIT 1"
    ).fetchone()
    for who, file in (("claire", True), ("nadia", True), ("camille", False), ("ryan", False)):
        with As(pg, who):
            assert (pg.execute("SELECT p2p_original(%s)", (inv,)).fetchone()[0] is not None) == file, who
    with As(pg, "camille") as me:
        assert inv in me.keys("invoice") and me.changed("SELECT source_file FROM invoice") is None


def test_a_request_key_works_once_and_only_for_its_owner(demo):
    pg, _ = demo
    add = "INSERT INTO request_key VALUES ('k1', %s, '/api/requisitions', NULL, now())"
    with As(pg, "camille") as me:
        assert me.changed(add, "hugo") is None and me.changed(add, "camille") == 1
        assert me.changed("UPDATE request_key SET answer = '{}'") == 1 and me.changed("UPDATE request_key SET person_id = 'hugo'") is None
        with pytest.raises(psycopg.errors.UniqueViolation), pg.transaction():
            pg.execute(add, ("camille",))
        pg.execute("SELECT set_config('p2p.person', 'hugo', true)")
        assert me.keys("request_key") == set()


def test_only_accountants_add_index_values_and_nobody_changes_them(demo):
    pg, _ = demo
    add = "INSERT INTO index_value VALUES ('ILAT', '2026-Q3', 138.82, current_date, %s)"
    with As(pg, "claire") as me:
        assert (
            me.changed(add, "claire") == 1
            and me.changed("UPDATE index_value SET index_value = 1") is None
            and me.changed("DELETE FROM index_value") is None
        )
    with As(pg, "claire") as me:
        assert me.changed(add, "marc") is None, "in the name of somebody else"
    with As(pg, "marc") as me:
        assert me.changed(add, "marc") is None, "a purchaser owns the contracts"


def test_cancelled_step_gives_no_access(demo):
    pg, src = demo
    r = src.one(
        "SELECT s.pr_id, s.acting_id FROM approval_step s JOIN person p ON p.person_id = s.acting_id WHERE p.person_id = 'karen' LIMIT 1"
    )
    with pg.transaction(force_rollback=True):
        pg.execute("ALTER TABLE approval_step DISABLE TRIGGER freeze_row")
        pg.execute("UPDATE approval_step SET status = 'CANCELLED' WHERE pr_id = %s", (r["pr_id"],))
        with As(pg, r["acting_id"]) as me:
            assert r["pr_id"] not in me.keys("requisition")


def test_the_manager_sees_a_late_step_and_nothing_more(demo):
    """The daily run names the direct manager. This opens the requisition, not the order, and reminders stay as they are."""
    pg, _ = demo
    with pg.transaction(force_rollback=True):
        with As(pg, "philippe") as me:
            seen, orders = me.keys("requisition"), me.keys("purchase_order")
        pr, txn = pg.execute(
            "SELECT pr_id, txn_id FROM requisition JOIN purchase_order USING (pr_id, txn_id) WHERE pr_id <> ALL(%s) ORDER BY 1 LIMIT 1",
            (list(seen),),
        ).fetchone()
        pg.execute(
            """INSERT INTO reminder (reminder_id, txn_id, person_id, kind, process_id, node_id, waiting_since, created_at)
               VALUES ('RM-T', %s, 'philippe', 'ESCALATION', 'requisition_to_order', 'approve', now(), now())""",
            (txn,),
        )
        with As(pg, "philippe") as me:
            assert me.keys("requisition") == seen | {pr} and me.keys("purchase_order") == orders
            assert not me.changed("DELETE FROM reminder WHERE reminder_id = 'RM-T'")


def test_typed_texts_stay_unchanged_and_leave_after_their_period(demo):
    pg, src = demo
    assert pg.execute("SELECT * FROM verify_event_text()").fetchall() == []
    seq = src.val("SELECT MIN(seq) FROM event_text")
    with As(pg, "", "p2p_worker") as me:
        assert me.changed("UPDATE event_text SET text = 'x'") is None and me.changed("DELETE FROM event_text WHERE seq = %s", seq) is None
    with pg.transaction(force_rollback=True):  # somebody with full rights changes one text and removes another
        pg.execute("ALTER TABLE event_text DISABLE TRIGGER USER")
        pg.execute("UPDATE event_text SET text = 'x' WHERE seq = %s", (seq,))
        gone = pg.execute("DELETE FROM event_text WHERE seq = (SELECT max(seq) FROM event_text) RETURNING seq").fetchone()[0]
        assert {(r[0], r[2]) for r in pg.execute("SELECT * FROM verify_event_text()")} == {(seq, "content"), (gone, "missing")}
    with pg.transaction(force_rollback=True):
        pg.execute("UPDATE policy SET num_value = -1 WHERE policy_key = 'TEXT_RETENTION_YEARS'")  # as if the period was over
        with As(pg, "", "p2p_worker") as me:
            assert me.changed("DELETE FROM event_text WHERE seq = %s", seq) == 1
            assert (
                pg.execute("SELECT * FROM verify_event_text()").fetchall()
                == []
                == pg.execute("SELECT * FROM verify_event_log()").fetchall()
            )


def test_a_person_adds_texts_only_to_own_entries(demo):
    pg, src = demo
    add = "INSERT INTO event_text VALUES (%s, 'extra', 's', 't')"
    mine, other = (
        src.val(
            f"SELECT MIN(seq) FROM event_log WHERE actor_id {op} (SELECT log_id FROM person WHERE person_id = 'marc') AND txn_id IN (SELECT txn_id FROM event_log WHERE actor_id = (SELECT log_id FROM person WHERE person_id = 'marc'))"
        )
        for op in ("=", "<>")
    )
    with As(pg, "marc") as me:
        assert me.changed(add, mine) == 1 and me.changed(add, other) is None


def test_a_pseudonym_never_changes(demo):
    pg, _ = demo
    with As(pg, "", "p2p_worker") as me:
        assert me.changed("UPDATE person SET job_title = job_title WHERE person_id = 'marc'") == 1
        assert me.changed("UPDATE person SET log_id = 'HR-NEW' WHERE person_id = 'marc'") is None


def test_seals_tell_when_the_whole_chain_was_rewritten(demo):
    pg, src = demo
    seals = pg.execute("SELECT first_seq, last_seq, root_hash FROM ledger_anchor ORDER BY 1").fetchall()
    assert len(seals) > 1 and pg.execute("SELECT * FROM verify_seals()").fetchall() == []
    assert all(pg.execute("SELECT merkle_root(%s, %s)", s[:2]).fetchone()[0] == s[2] for s in seals), (
        "same root in Python and in the database"
    )
    first = seals[1][0]
    with pg.transaction(force_rollback=True):  # somebody with full rights changes one entry and recalculates everything after it
        pg.execute("ALTER TABLE event_log DISABLE TRIGGER USER")
        pg.execute("UPDATE event_log SET detail = '{\"forged\":1}' WHERE seq = %s", (first,))
        pg.execute(
            """DO $$ DECLARE r record; h text := (SELECT hash FROM event_log WHERE seq = %s - 1); BEGIN
          FOR r IN SELECT * FROM event_log WHERE seq >= %s ORDER BY seq LOOP
            r.prev_hash := h; h := event_hash(r.seq, r.occurred_at, r.actor_id, r.actor_role, r.action, r.txn_id, r.doc_id, r.process_id, r.node_id, r.detail, h);
            UPDATE event_log SET prev_hash = r.prev_hash, hash = h WHERE seq = r.seq;
          END LOOP; END $$""".replace("%s", str(first))
        )
        assert pg.execute("SELECT * FROM verify_event_log()").fetchall() == [], "the chain fits again"
        assert len(pg.execute("SELECT * FROM verify_seals() WHERE reason = 'content'").fetchall()) == len(seals) - 1
    with pg.transaction(force_rollback=True):
        pg.execute("ALTER TABLE ledger_anchor DISABLE TRIGGER USER")
        pg.execute("DELETE FROM ledger_anchor WHERE first_seq = %s", (first,))
        assert [r[1] for r in pg.execute("SELECT * FROM verify_seals()")][:1] == ["gap"] or len(seals) == 2


MINE = "SELECT append_my_event(%s, 'TEST', NULL, NULL, NULL, NULL, '{}')"


def test_the_database_names_the_actor(demo):
    pg, src = demo
    with As(pg, "camille") as me:
        assert me.changed(MINE, "REQUESTER") == 1
        assert me.changed("SELECT append_event('HR-FORGED', 'REQUESTER', 'TEST', NULL, NULL, NULL, NULL, '{}')") is None, "a free actor"
        for role in ("SYSTEM", "SUPPLIER", "ACCOUNTANT", "SUPERVISOR"):
            assert me.changed(MINE, role) is None, role
    with pg.transaction(force_rollback=True):
        with As(pg, "claire") as me:
            assert me.changed(MINE, "ACCOUNTANT") == 1
            assert pg.execute("SELECT actor_id FROM event_log ORDER BY seq DESC LIMIT 1").fetchone()[0] == src.val(
                "SELECT log_id FROM person WHERE person_id = 'claire'"
            )
    with As(pg, "") as me:
        assert me.changed(MINE, "REQUESTER") is None, "nobody is signed in"


def test_persons_do_not_read_the_list_of_pseudonyms(demo):
    pg, src = demo
    alias = src.val("SELECT log_id FROM person WHERE person_id = 'hugo'")
    with As(pg, "camille") as me:
        assert me.changed("SELECT log_id FROM person") is None and me.changed("SELECT * FROM person") is None
        assert me.changed("SELECT person_id, name FROM person") > 10
        assert pg.execute("SELECT p2p_person(%s)", (alias,)).fetchone()[0] == "hugo"
    with As(pg, "") as me:
        assert pg.execute("SELECT p2p_person(%s)", (alias,)).fetchone()[0] is None


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE requisition SET title = 'x' WHERE status = 'ORDERED'",
        "UPDATE requisition_line SET qty = 9 WHERE pr_id IN (SELECT pr_id FROM requisition WHERE status = 'ORDERED')",
        "UPDATE approval_step SET comment = 'x' WHERE status = 'APPROVED'",
        "UPDATE purchase_order SET total_net = 1",
        "UPDATE po_line SET unit_price = 1",
        "DELETE FROM po_line",
        "UPDATE contract SET supplier_id = 'x' WHERE status = 'ACTIVE'",
        "UPDATE contract SET ceiling_amount = 9999999 WHERE status = 'ACTIVE' AND ceiling_amount IS NOT NULL",
        "UPDATE contract_schedule SET net_amount = 1 WHERE status = 'POSTED'",
        "UPDATE invoice_line SET net_amount = 1 WHERE invoice_id IN (SELECT invoice_id FROM invoice WHERE status = 'POSTED')",
        "INSERT INTO invoice_exception SELECT 'E-X', invoice_id, 'AMOUNT', 'x', 'ACCOUNTANT', 'OPEN', NULL, NULL FROM invoice WHERE status = 'POSTED' LIMIT 1",
        "INSERT INTO posting_line SELECT p.* FROM posting_line p LIMIT 1",
        "UPDATE invoice_tax SET charged_amount = 0",
    ],
)
def test_closed_documents_stay_closed(demo, sql):
    pg, _ = demo
    with As(pg, "", "p2p_worker") as me:
        assert me.changed(sql) is None


def test_whoever_bought_does_not_release_the_invoice(demo):
    pg, src = demo
    r = src.one("""SELECT i.*, q.requester_id, s.acting_id FROM invoice i JOIN requisition q USING (txn_id) JOIN approval_step s USING (pr_id)
                   WHERE i.status = 'POSTED' AND s.status = 'APPROVED' AND q.requester_id <> s.acting_id LIMIT 1""")
    cols = [c for c in r if c not in ("requester_id", "acting_id")]
    copy = f"INSERT INTO invoice ({', '.join(cols)}) SELECT {', '.join(dict(invoice_id=chr(39) + 'INV-X' + chr(39), supplier_invoice_no=chr(39) + 'NEW-1' + chr(39), status=chr(39) + 'READY' + chr(39), posted_by='%s', source_sha256=chr(39) + 'n' + chr(39)).get(c, c) for c in cols)} FROM invoice WHERE invoice_id = %s"
    for who in (r["requester_id"], r["acting_id"]):
        with (
            pg.transaction(force_rollback=True),
            pytest.raises(psycopg.errors.RaiseException, match="requester, approver or receiver"),
            pg.transaction(),
        ):
            pg.execute(copy, (who, r["invoice_id"]))
    with pg.transaction(force_rollback=True):
        pg.execute(copy, ("yves", r["invoice_id"]))


def test_persons_queue_messages_and_only_the_worker_answers(demo):
    """A signed-in accountant can put a refused voucher back into the queue, but can neither confirm it nor change its content."""
    pg, src = demo
    m = src.one(
        "SELECT message_id, ref_id FROM outbound_message JOIN txn USING (txn_id) WHERE ent_code = 'FR01' AND message_type = 'VOUCHER' ORDER BY 1 LIMIT 1"
    )
    who = src.val("SELECT person_id FROM role_assignment WHERE role = 'ACCOUNTANT' AND ent_code = 'FR01' ORDER BY 1 LIMIT 1")
    change = "UPDATE outbound_message SET status = %s WHERE message_id = %s"
    with As(pg, who) as a:
        assert a.changed(change, "QUEUED", m["message_id"]) == 0, "a confirmed message stays as it is"
        assert a.changed("UPDATE outbound_message SET payload = '{}' WHERE message_id = %s", m["message_id"]) is None
        assert a.changed("UPDATE psft_voucher SET voucher_id = 'X' WHERE invoice_id = %s", m["ref_id"]) is None
        pg.execute("RESET ROLE")
        pg.execute(change, ("FAILED", m["message_id"]))
        pg.execute("SET LOCAL ROLE p2p_app")
        assert a.changed(change, "CONFIRMED", m["message_id"]) is None
        assert a.changed(change, "QUEUED", m["message_id"]) == 1


def test_a_timestamp_arrives_after_its_seal(demo):
    """The seal never changes. The token of the provider gets a row of its own, once."""
    pg, _ = demo
    hour = pg.execute("SELECT min(anchor_hour) FROM ledger_anchor").fetchone()[0]
    add = "INSERT INTO ledger_timestamp VALUES (%s, 'Provider', 'token', now())"
    with pg.transaction(force_rollback=True):
        pg.execute(add, (hour,))
        for sql in (
            "UPDATE ledger_timestamp SET token = 'other'",
            "DELETE FROM ledger_timestamp",
            "UPDATE ledger_anchor SET root_hash = 'x'",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), pg.transaction():
                pg.execute(sql)
        with pytest.raises(psycopg.errors.UniqueViolation), pg.transaction():
            pg.execute(add, (hour,))


def test_a_person_belongs_to_a_known_department(demo):
    pg, _ = demo
    with pytest.raises(psycopg.errors.ForeignKeyViolation), pg.transaction():
        pg.execute("UPDATE person SET dptmt_code = 'NOWHERE' WHERE person_id = 'camille'")
        pg.execute("SET CONSTRAINTS ALL IMMEDIATE")
