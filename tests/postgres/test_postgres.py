"""Runs the target schema on a real PostgreSQL and tries to break its controls.

Needs an empty database whose URL is in P2P_PG_URL (superuser, throw-away). Skipped otherwise.
"""
import os
import threading
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
URL = os.environ.get("P2P_PG_URL")
pytestmark = pytest.mark.skipif(not URL, reason="P2P_PG_URL not set")
DB = Path(__file__).resolve().parents[2] / "db"

SEED = """
INSERT INTO ent VALUES ('FR01','A',true,'FR',NULL,'EU_VAT','EUR',false,'FR01'), ('DE01','B',false,'DE',NULL,'EU_VAT','EUR',false,'DE01');
INSERT INTO person VALUES ('P1','Requester','FR01','D1',NULL,'x',true), ('P2','Manager','FR01','D1',NULL,'x',true);
INSERT INTO dptmt VALUES ('D1','Dept','FR01','P2');
INSERT INTO supplier VALUES ('S1','Sup','FR',NULL,NULL,NULL,'EUR',30,'EMAIL',false,true);
INSERT INTO group_acct VALUES ('60','Exp','EXPENSE'), ('40','Pay','PAYABLE');
INSERT INTO txn VALUES ('T1','t','FR01',NULL,now()), ('T2','t','DE01',NULL,now());
INSERT INTO requisition (pr_id,txn_id,ent_code,requester_id,title,justification,channel,coding_basis,dptmt_code,currency,total_net,total_eur,payment_type,advance_pct,status,created_at)
  VALUES ('R1','T1','FR01','P1','t','j','ONE_OFF','DPTMT','D1','EUR',10,10,'STANDARD',0,'PENDING_APPROVAL',now()),
         ('R2','T2','DE01','P1','t','j','ONE_OFF','DPTMT','D1','EUR',10,10,'STANDARD',0,'PENDING_APPROVAL',now());
"""
INVOICE = """INSERT INTO invoice (invoice_id,txn_id,doc_type,supplier_invoice_no,ent_code,supplier_id,issue_date,due_date,currency,net_amount,tax_charged,
  gross_amount,advance_deducted,payable_amount,payment_type,intake_channel,status,received_at)
  VALUES (%s,'T1','INVOICE',%s,'FR01','S1',current_date,current_date,'EUR',10,0,10,0,10,'STANDARD','PEPPOL',%s,now())"""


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
        con.execute("INSERT INTO approval_step VALUES ('A1','R1',1,1,'P2','P1','DPTMT_HIERARCHY','APPROVED',now(),NULL)")
    with pytest.raises(psycopg.errors.RaiseException, match="SoD"):
        con.execute("INSERT INTO purchase_order VALUES ('PO1','T1','R1','FR01','S1','P1','EUR',10,'STANDARD',30,0,'SENT',now())")
    con.execute("INSERT INTO approval_step VALUES ('A2','R1',1,1,'P2','P2','DPTMT_HIERARCHY','APPROVED',now(),NULL)")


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


def test_application_role_sees_only_its_entities(con):
    with con.transaction():
        con.execute("SET LOCAL ROLE p2p_app")
        assert con.execute("SELECT count(*) FROM requisition").fetchone()[0] == 0
        con.execute("SET LOCAL p2p.ents = 'DE01'")
        assert con.execute("SELECT pr_id FROM requisition").fetchall() == [("R2",)]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with con.transaction():
            con.execute("SET LOCAL ROLE p2p_app")
            con.execute("INSERT INTO event_log VALUES (999,now(),'x','x','x',NULL,NULL,NULL,NULL,'{}','x','y')")
    with con.transaction():
        con.execute("SET LOCAL ROLE p2p_audit")
        assert con.execute("SELECT count(*) FROM requisition").fetchone()[0] == 2
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with con.transaction():
                con.execute("DELETE FROM requisition")


def test_prototype_data_satisfies_the_target_schema(con):
    """Loads all 25 played scenarios into PostgreSQL: foreign keys, checks and the event hashes must hold there too."""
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
                    pg.cursor().executemany(f"INSERT INTO {t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [list(r.values()) for r in rows])
        pg.execute((DB / "postgres_hardening.sql").read_text(encoding="utf-8"))
        assert pg.execute("SELECT count(*) FROM event_log").fetchone()[0] == src.val("SELECT count(*) FROM event_log") > 300
        assert pg.execute("SELECT * FROM verify_event_log()").fetchall() == []
        assert pg.execute("SELECT invoice_id FROM posting_line GROUP BY 1 HAVING sum(CASE side WHEN 'D' THEN amount ELSE -amount END) <> 0").fetchall() == []
