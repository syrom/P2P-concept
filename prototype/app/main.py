"""HTTP API and static files of the prototype. One request is one database transaction."""

import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, scenarios, seed
from .db import DB, ROOT
from .engine import Engine
from .errors import Denied, Invalid
from .flow import BuiltIn
from .flowable import Flowable, Rest
from .paper import is_page, shown, words

STATIC = Path(__file__).parents[1] / "static"
MAX_FILE = 5_000_000
app = FastAPI(title="COMP P2P prototype", version="0.1")
demo = APIRouter()  # functions that exist only to show the prototype. They are added at the end of this file
DEMO = os.getenv("P2P_DEMO") == "1"
if ORIGINS := os.getenv("P2P_ORIGINS", "").split():  # other addresses whose pages may call this API. Default: none
    app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["*"], allow_headers=["*"])
db = DB(os.getenv("P2P_DB", ":memory:"))
FLOWABLE_URL = os.getenv("FLOWABLE_URL")  # empty: the built-in mode follows the BPMN files itself
if FLOWABLE_URL and not DEMO and os.getenv("FLOWABLE_PASSWORD", "test") == "test":
    raise SystemExit("Set FLOWABLE_PASSWORD. The well-known default password is accepted only with P2P_DEMO=1")
engine = Engine(
    db,
    (lambda e: Flowable(e, Rest(FLOWABLE_URL, os.getenv("FLOWABLE_USER", "rest-admin"), os.getenv("FLOWABLE_PASSWORD", "test"))))
    if FLOWABLE_URL
    else BuiltIn,
)


def tables():
    return [r["t"] for r in db.q("SELECT table_name AS t FROM information_schema.tables WHERE table_schema = 'main'")]


def first_load():
    if db.state("now"):
        return
    seed.load(db)
    if not DEMO:
        return  # master data only, no purchases and no copy for the reset
    scenarios.load_demo(engine)
    db.con.execute("CREATE SCHEMA IF NOT EXISTS snap")
    for t in tables():
        db.con.execute(f'CREATE OR REPLACE TABLE snap."{t}" AS FROM main."{t}"')


if FLOWABLE_URL:
    engine.flow.prepare(fresh=not db.state("now"))
first_load()
if FLOWABLE_URL:
    engine.flow.keep_working()


KEY = ContextVar("key", default=None)  # Idempotency-Key and path of the current request


class RequestKey:
    """Makes the header Idempotency-Key known to unit()."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "POST":
            key = dict(scope["headers"]).get(b"idempotency-key", b"").decode("latin-1")
            KEY.set((key, scope["path"]) if key else None)
        await self.inner(scope, receive, send)


app.add_middleware(RequestKey)


class Repeated(Exception):
    """The request was already carried out. Holds the first answer."""


def claim(actor):
    """Notes the key in the same transaction as the change. A repeated request finds it and changes nothing."""
    key, path = KEY.get()
    if not re.fullmatch(r"[\w-]{16,64}", key):
        raise Invalid("The key of the request is not valid")
    r = db.one("SELECT person_id, path, answer FROM request_key WHERE request_key = ?", key)
    if r and (r["person_id"], r["path"]) != (actor, path):
        raise Invalid("The key of the request was already used for something else")
    if r:
        raise Repeated(r["answer"])
    now = datetime.now().replace(microsecond=0)
    db.con.execute("DELETE FROM request_key WHERE created_at < ?", [now - timedelta(days=1)])
    db.ins("request_key", request_key=key, person_id=actor, path=path, answer=None, created_at=now)


def done(**answer):
    """The answer of a request that creates something, kept for a repetition. Call it inside unit()."""
    if KEY.get():
        db.upd("request_key", dict(request_key=KEY.get()[0]), answer=json.dumps(answer))
    return answer


@contextmanager
def unit(actor=None, txn=None, action="this step"):
    """Locks the database, commits on success and rolls back on any error."""
    with db.lock:
        if actor and not db.one("SELECT 1 FROM person WHERE person_id = ?", actor):
            raise HTTPException(401, "Unknown person")
    try:
        with db.tx():
            if actor and KEY.get():
                claim(actor)
            yield engine
    except Denied as x:
        if actor:
            with db.tx():
                engine.denied(actor, txn, action, str(x))
        raise
    finally:
        if engine.flow.dirty:  # after the commit and without the lock
            engine.flow.settle(txn)


@app.exception_handler(Denied)
def on_denied(_: Request, x: Denied):
    with db.lock:
        return JSONResponse(dict(detail=engine.named(str(x)), blocked=True), 403)


@app.exception_handler(Repeated)
def on_repeated(_: Request, x: Repeated):
    return JSONResponse(json.loads(x.args[0]) if x.args[0] else dict(ok=True))


@app.exception_handler(Invalid)
def on_invalid(_: Request, x: Invalid):
    return JSONResponse(dict(detail=str(x)), 422)


def out(x):
    return Response(
        json.dumps(
            x,
            ensure_ascii=False,
            default=lambda v: float(v) if isinstance(v, Decimal) else v.isoformat() if hasattr(v, "isoformat") else str(v),
        ),
        media_type="application/json",
    )


class Do(BaseModel):
    action: str = Field(max_length=40)
    params: dict[str, Any] = {}


class Text(BaseModel):
    text: str = Field(min_length=3, max_length=2000)


class Decision(BaseModel):
    yes: bool
    note: str = Field("", max_length=1000)


# ---- master data and work lists ---------------------------------------------
@app.get("/api/meta")
def meta():
    with unit() as e:
        people = db.q("SELECT person_id, name, ent_code, dptmt_code, job_title AS title, manager_id FROM person ORDER BY ent_code, name")
        roles = {}
        for r in db.q("SELECT person_id, role, ent_code FROM role_assignment"):
            roles.setdefault(r["person_id"], {}).setdefault(r["role"], []).append(r["ent_code"])
        for p in people:
            p.update(roles=roles.get(p["person_id"], {}))
        approvers = {}
        for r in db.q("SELECT * FROM project_approver"):
            approvers.setdefault(r["proj_code"], []).append(dict(person_id=r["person_id"], responsibility=r["responsibility"]))
        return out(
            dict(
                now=e.now,
                demo=DEMO,
                people=people,
                ents=db.q("SELECT * FROM ent ORDER BY ent_code"),
                sites=db.q("SELECT * FROM site WHERE active ORDER BY site_id"),
                dptmts=db.q("SELECT * FROM dptmt ORDER BY dptmt_code"),
                projects=[dict(p, approvers=approvers.get(p["proj_code"], [])) for p in db.q("SELECT * FROM project ORDER BY proj_code")],
                suppliers=db.q("SELECT supplier_id, name, country, currency, payment_terms_days FROM supplier ORDER BY name"),
                categories=db.q("SELECT category_code, name, supply_type, treatment, group_acct FROM category ORDER BY name"),
                group_accts=db.q("SELECT * FROM group_acct ORDER BY group_acct"),
                local_accts=db.q("SELECT * FROM local_acct ORDER BY ent_code, local_acct"),
                tax_rules=db.q(
                    "SELECT rule_id, place_country, place_region, tax_code, treatment, rate, legal_ref, valid_from, valid_to FROM tax_rule ORDER BY place_country, tax_code, rule_id"
                ),
                policies=db.q("SELECT * FROM policy ORDER BY policy_key"),
                fx=db.q("SELECT currency, eur_per_unit FROM fx_rate"),
                delegations=e.substitutions(),
                ai_model=os.getenv("AI_MODEL") if os.getenv("AI_BASE_URL") else None,
            )
        )


def summary(e, t):
    nxt = e.next_action(t["txn_id"])
    t["status"] = e.status(t["txn_id"], nxt)
    t["open"] = None
    if nxt and not nxt.get("later"):
        t["open"] = dict(nxt, people=e.people_for(nxt, t["ent_code"], t["txn_id"]), **e.late(t["txn_id"], nxt))
    elif nxt:
        t["next_due"] = nxt["due"]
    return t


def txn_rows(e, where="", *params):
    return [
        summary(e, t)
        for t in db.q(
            f"""SELECT t.txn_id, t.title, t.ent_code, t.scenario, t.created_at, r.requester_id, r.channel, r.dptmt_code, r.proj_code, r.payment_type, s.name AS supplier,
        COALESCE(r.currency, i.currency) AS currency, COALESCE(r.total_net, i.net_amount) AS net
        FROM txn t LEFT JOIN requisition r USING (txn_id) LEFT JOIN (SELECT txn_id, MIN(supplier_id) AS sid, MIN(currency) AS currency, MAX(net_amount) AS net_amount FROM invoice GROUP BY 1) i USING (txn_id)
        LEFT JOIN supplier s ON s.supplier_id = COALESCE(r.supplier_id, i.sid) {where} ORDER BY t.txn_id DESC""",  # noqa: S608  fixed filters and table names of the database itself
            *params,
        )
    ]


@app.get("/api/txns")
def txns():
    with unit() as e:
        return out(txn_rows(e))


@app.get("/api/work")
def work(x_persona: str = Header()):
    open_steps = engine.flow.person_steps()  # None in the built-in mode, where the documents alone decide
    with unit(x_persona) as e:
        rows = txn_rows(e)
        for t in rows:
            n = t["open"]
            if (
                n
                and open_steps is not None
                and n["role"] not in ("SUPPLIER", "SYSTEM")
                and n["action"] != "receive"
                and (n["process"], n["node"], n["doc"] if n["process"] in ("invoice_to_voucher", "paper_intake") else t["txn_id"])
                not in open_steps
            ):
                n["people"] = []  # the process engine has not reached this step
        boss = db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'SUPERVISOR'", x_persona)
        buyer = db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'PURCHASER'", x_persona)
        return out(
            dict(
                now=e.now,
                mine=[t for t in rows if t["open"] and x_persona in t["open"]["people"]],
                suppliers=[t for t in rows if t["open"] and t["open"]["role"] == "SUPPLIER"],
                late=e.escalated(x_persona),
                notices=e.notices(x_persona),
                own=[t for t in rows if t["requester_id"] == x_persona],
                findings=[
                    a | dict(detail=e.named(a["detail"]))
                    for a in db.q("SELECT * FROM control_alert WHERE status = 'OPEN' ORDER BY alert_id DESC")
                ]
                if boss
                else [],
                asked=[d for d in e.substitutions() if d["status"] == "PROPOSED" and d["delegate_id"] == x_persona],
                pages=e.free_pages(x_persona),
                price_changes=db.val("SELECT COUNT(*) FROM catalogue_change WHERE status = 'PROPOSED'") if buyer else 0,
            )
        )


@app.get("/api/txns/{txn}")
def one_txn(txn: str):
    with unit() as e:
        rows = txn_rows(e, "WHERE t.txn_id = ?", txn)
        if not rows:
            raise HTTPException(404, "Transaction not found")
        t = rows[0]
        s = scenarios.SCENARIOS.get(t["scenario"])
        step = scenarios.next_step(e, txn)
        t.update(
            scenario_name=s and s["name"],
            shows=s and s["shows"],
            can_advance=DEMO and bool(step),
            requisition=db.one("SELECT * FROM requisition WHERE txn_id = ?", txn),
        )
        pr = t["requisition"]
        pid = pr and pr["pr_id"]
        t["lines"] = db.q("SELECT * FROM requisition_line WHERE pr_id = ? ORDER BY line_no", pid)
        t["approvals"] = db.q("SELECT * FROM approval_step WHERE pr_id = ? ORDER BY round, seq", pid)
        t["shares"] = e.shares(pid)
        used = ({pr["budget_id"]} if pr and not t["shares"] else set()) | {s["budget_id"] for s in t["shares"]}
        t["budgets"] = [e.budget_state(b) for b in sorted(b for b in used if b)]
        t["replaced_by"] = db.one("SELECT txn_id, pr_id FROM requisition WHERE replaces_pr_id = ?", pid)
        t["replaces"] = db.one("SELECT txn_id, pr_id FROM requisition WHERE pr_id = ?", pr and pr["replaces_pr_id"])
        t["early"] = e.early(txn, e.next_action(txn))
        t["rfq"] = db.one("SELECT * FROM rfq WHERE pr_id = ?", pid)
        if t["rfq"]:
            t["rfq"]["bids"] = e.bid_scores(t["rfq"]["rfq_id"])
        t["order"] = db.one("SELECT * FROM purchase_order WHERE txn_id = ?", txn)
        if t["order"]:
            t["order"]["lines"] = db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", t["order"]["po_id"])
            t["receipts"] = db.q("SELECT * FROM receipt WHERE po_id = ? ORDER BY receipt_id", t["order"]["po_id"])
        t["contract"] = db.one("SELECT * FROM contract WHERE contract_id = ?", pr["contract_id"]) if pr else None
        if (k := t["contract"]) and k["contract_type"] == "LONG_TERM":
            k.update(used=e.used(k["contract_id"]), forecast=e.forecast(k["contract_id"]))
            k["changes"] = db.q(
                "SELECT c.contract_id, c.ceiling_amount, c.base_amount, r.txn_id, r.status FROM contract c JOIN requisition r USING (contract_id) WHERE c.amends_contract_id = ? ORDER BY c.contract_id",
                k["contract_id"],
            )
        elif k and k["amends_contract_id"]:
            k["amends_txn"] = db.val("SELECT txn_id FROM requisition WHERE contract_id = ?", k["amends_contract_id"])
        t["schedule"] = db.q("SELECT * FROM contract_schedule WHERE contract_id = ? ORDER BY seq", pr["contract_id"]) if pr else []
        t["invoices"] = db.q(
            "SELECT i.* EXCLUDE (source_file), s.name AS supplier FROM invoice i JOIN supplier s USING (supplier_id) WHERE txn_id = ? ORDER BY invoice_id",
            txn,
        )
        for i in t["invoices"]:
            n = i["invoice_id"]
            i["lines"] = db.q("SELECT * FROM invoice_line WHERE invoice_id = ? ORDER BY line_no", n)
            i["taxes"] = e.taxes(n)
            i["exceptions"] = db.q("SELECT * FROM invoice_exception WHERE invoice_id = ? ORDER BY exception_id", n)
            i["postings"] = db.q(
                "SELECT p.*, l.name FROM posting_line p LEFT JOIN local_acct l ON l.local_acct = p.local_acct AND l.ent_code = ? WHERE invoice_id = ? ORDER BY seq",
                i["ent_code"],
                n,
            )
            i["assets"] = db.q("SELECT * FROM asset_candidate WHERE invoice_id = ?", n)
            i["psft"] = db.one("SELECT * FROM psft_voucher WHERE invoice_id = ?", n)
            i["deferrals"] = db.q("SELECT * FROM deferral WHERE invoice_id = ? ORDER BY period", n)
        t["readings"] = db.q(
            "SELECT reading_id, method, status, received_at, checked_by, checked_at, invoice_id, second_person FROM invoice_reading WHERE txn_id = ? ORDER BY reading_id",
            txn,
        )
        t["messages"] = db.q("SELECT * FROM outbound_message WHERE txn_id = ? ORDER BY message_id", txn)
        t["events"] = e.readable(
            db.q(
                "SELECT seq, occurred_at, actor_id, actor_role, action, doc_id, process_id, node_id, detail, hash FROM event_log WHERE txn_id = ? ORDER BY seq",
                txn,
            )
        )
        return out(t)


# ---- actions -------------------------------------------------------------------
@app.post("/api/txns/{txn}/do")
def do(txn: str, body: Do, x_persona: str = Header()):
    supplier_side = body.action in ("invoice", "rfq_bids", "duplicate", "settlement")
    if supplier_side and not DEMO:
        raise HTTPException(404, "Suppliers send their documents through the platform, not through this address")
    try:
        with unit(x_persona, txn, body.action) as e:
            e.perform(txn, "SUPPLIER" if supplier_side else x_persona, body.action, body.params)
    except Repeated:
        pass  # the first request did it, the answer is the current state
    return one_txn(txn)


@demo.post("/api/txns/{txn}/advance")
def advance(txn: str):
    with unit() as e:
        step = scenarios.advance(e, txn)
    if not step:
        raise Invalid("This transaction has no further step")
    return out(step)


def requisition(body):
    d = dict(body)
    plan = d.pop("plan", None)
    d.pop("suggestion_id", None)
    if plan:
        try:
            months, count, amount = int(plan["months"]), int(plan["count"]), Decimal(str(plan["amount"]))
            start = date.fromisoformat(plan["start"])
            ok = months in (1, 3, 6, 12) and 1 <= count <= 240 and amount > 0
        except KeyError, ValueError, ArithmeticError, TypeError:
            ok = False
        if not ok:
            raise Invalid("Instalments need a start date, a rhythm, a number and an amount")
        d["schedule"] = engine.schedule(start, months, count, amount)
        d["lines"] = [dict(description=d.get("title") or "", category_code=plan.get("category_code"), qty=count, unit_price=amount)]
    return d


@app.post("/api/requisitions/preview")
def preview(body: dict[str, Any], x_persona: str = Header()):
    """Same rules as submitting, nothing is stored."""
    with db.lock:
        try:
            p = engine.prepare(x_persona, requisition(body))
        except (Denied, Invalid) as x:
            return dict(problem=str(x))  # normal while typing, and a preview is not an attempt
        p["steps"] = [dict(approver_id=a, acting_id=b, basis=c, level=n) for a, b, c, n in p["steps"]]
        return out(p)


@app.post("/api/requisitions")
def submit(body: dict[str, Any], x_persona: str = Header()):
    with unit(x_persona, None, "submit requisition") as e:
        txn = e.submit(x_persona, requisition(body))
        ai.outcome(e, x_persona, body.get("suggestion_id"), body)
        return done(txn_id=txn)


@app.post("/api/ai/intake")
def intake(body: Text, x_persona: str = Header()):
    with db.lock:
        ent = db.val("SELECT ent_code FROM person WHERE person_id = ?", x_persona)
        if not ent:
            raise HTTPException(401, "Unknown person")
        known = ai.codes(db, ent)
    answer = ai.ask(body.text, known)  # may take up to 30 seconds, therefore without the lock
    with unit(x_persona) as e:
        return done(**ai.intake(e, x_persona, body.text, answer))


# ---- substitutes ---------------------------------------------------------------
@app.get("/api/delegations")
def substitutions():
    with unit() as e:
        return out(e.substitutions())


@app.post("/api/delegations")
def name_substitute(body: dict[str, Any], x_persona: str = Header()):
    with unit(x_persona, None, "name a substitute") as e:
        return done(delegation_id=e.name_substitute(x_persona, body))


@app.post("/api/delegations/{did}/answer")
def answer_substitute(did: str, body: Decision, x_persona: str = Header()):
    with unit(x_persona, None, "answer for a substitute") as e:
        e.answer_substitute(x_persona, did, body.yes)
    return dict(ok=True)


@app.post("/api/delegations/{did}/end")
def end_substitute(did: str, x_persona: str = Header()):
    with unit(x_persona, None, "end a substitution") as e:
        e.end_substitute(x_persona, did)
    return dict(ok=True)


# ---- registers -----------------------------------------------------------------
@app.get("/api/budgets")
def budgets():
    with unit() as e:
        return out([e.budget_state(b["budget_id"]) for b in db.q("SELECT budget_id FROM budget ORDER BY fiscal_year, ent_code, budget_id")])


@app.get("/api/contracts")
def contracts():
    with unit() as e:
        rows = db.q(
            "SELECT k.*, s.name AS supplier, (SELECT MIN(txn_id) FROM requisition r WHERE r.contract_id = k.contract_id AND k.contract_type <> 'FRAMEWORK') AS txn_id FROM contract k JOIN supplier s USING (supplier_id) ORDER BY contract_id"
        )
        for k in rows:
            k["used"] = (
                None
                if k["contract_type"] == "AMENDMENT"
                else e.used(k["contract_id"])
                if k["contract_type"] == "LONG_TERM"
                else e.framework_used(k["contract_id"])
            )
            n = e.planned(k["contract_id"])
            k["next_due"] = n and n["due_date"]
        cats = db.q(
            "SELECT c.*, k.ent_code, k.currency, k.ceiling_amount, s.name AS supplier FROM catalogue c JOIN contract k USING (contract_id) JOIN supplier s USING (supplier_id) ORDER BY catalogue_id"
        )
        for c in cats:
            c["items"] = db.q("SELECT * FROM catalogue_item WHERE catalogue_id = ? ORDER BY item_id", c["catalogue_id"])
            c["changes"] = db.q(
                "SELECT h.*, i.name FROM catalogue_change h JOIN catalogue_item i USING (item_id) WHERE i.catalogue_id = ? ORDER BY change_id DESC",
                c["catalogue_id"],
            )
        return out(dict(contracts=rows, catalogues=cats, indexes=indexes()))


def indexes():
    return [
        dict(x, values=db.q("SELECT * FROM index_value WHERE index_code = ? ORDER BY period DESC", x["index_code"]))
        for x in db.q("SELECT * FROM price_index ORDER BY index_code")
    ]


@app.post("/api/contracts/{cid}/ceiling")
def ceiling(cid: str, body: dict[str, Any], x_persona: str = Header()):
    with unit(x_persona, None, "request a higher contract maximum") as e:
        return done(txn_id=e.raise_ceiling(x_persona, cid, body))


@app.post("/api/index-values")
def index_value(body: dict[str, Any], x_persona: str = Header()):
    with unit(x_persona, None, "record an index value") as e:
        return done(contracts=e.record_index(x_persona, body))


@app.post("/api/catalogues/{cat}/sync")
def sync(cat: str, x_persona: str = Header()):
    with unit(x_persona, None, "update catalogue") as e:
        return done(changes=e.sync_catalogue(x_persona, cat))


@app.post("/api/catalogues/{cat}/items")
def save_item(cat: str, body: dict[str, Any], x_persona: str = Header()):
    with unit(x_persona, None, "maintain catalogue") as e:
        e.save_item(x_persona, cat, body)
    return dict(ok=True)


@app.post("/api/changes/{change}")
def change(change: str, body: Decision, x_persona: str = Header()):
    with unit(x_persona, None, "decide on a price change") as e:
        e.decide_change(x_persona, change, body.yes)
    return dict(ok=True)


@app.get("/api/finance")
def finance():
    with unit() as e:
        return out(
            dict(
                invoices=db.q(
                    "SELECT i.* EXCLUDE (source_file), s.name AS supplier FROM invoice i JOIN supplier s USING (supplier_id) ORDER BY invoice_id DESC"
                ),
                vouchers=db.q("SELECT * FROM psft_voucher ORDER BY invoice_id DESC"),
                messages=db.q("SELECT * FROM outbound_message ORDER BY message_id DESC"),
                accruals=e.accruals(),
                assets=db.q("SELECT a.*, i.txn_id FROM asset_candidate a JOIN invoice i USING (invoice_id) ORDER BY asset_id DESC"),
                tax=db.q("""SELECT i.ent_code, i.currency, t.tax_code, t.treatment, t.rate, SUM(t.base_amount) AS base, SUM(t.tax_amount) AS tax, SUM(t.recoverable_amount) AS recoverable, MIN(t.legal_ref) AS legal_ref
                        FROM invoice_tax t JOIN invoice i USING (invoice_id) WHERE i.status = 'POSTED' GROUP BY ALL ORDER BY 1, 3"""),
            )
        )


@app.get("/api/invoices/{inv}/original")
def invoice_original(inv: str, x_persona: str = Header()):
    """The file exactly as it arrived. It shows a bank account, so the rule is the one for pages."""
    with unit(x_persona) as e:
        i = db.one("SELECT source_file, ent_code FROM invoice WHERE invoice_id = ?", inv)
        if not i:
            raise HTTPException(404, "Invoice not found")
        if not e.sees_page(x_persona, i["ent_code"]):
            raise HTTPException(403, "Only accountants of the entity and supervision see original invoices")
        return original(i["source_file"], inv)


def original(raw, name):
    kind = {
        b"%PDF": "application/pdf",
        b"\x89PNG": "image/png",
        b"\xff\xd8\xff\xe0": "image/jpeg",
        b"II*\0": "image/tiff",
        b"MM\0*": "image/tiff",
    }.get(raw.lstrip()[:4], "image/jpeg" if raw[:3] == b"\xff\xd8\xff" else "application/xml")
    return Response(
        raw,
        media_type=kind,
        headers={"X-Content-Type-Options": "nosniff", "Content-Disposition": f'attachment; filename="{name}.{kind.split("/")[1]}"'},
    )


@app.post("/api/invoices/import")
async def import_invoice(request: Request, x_persona: str = Header()):
    raw = await request.body()
    if len(raw) > MAX_FILE:
        raise Invalid("The file is larger than 5 MB")
    try:
        plain = is_page(raw)
        if plain and engine.imports(x_persona):
            await run_in_threadpool(words, raw)  # takes seconds for a scan, therefore before the database is locked
    except ValueError as x:
        raise Invalid(str(x)) from x
    with unit(x_persona, None, "import an invoice") as e:
        e.may_import(x_persona)
        try:
            if plain:
                rid = e.receive_page(raw)
                return done(
                    reading_id=rid, visible=e.sees_page(x_persona, db.val("SELECT ent_code FROM invoice_reading WHERE reading_id = ?", rid))
                )
            inv = e.intake(raw, "EMAIL")
        except ValueError as x:
            raise Invalid(str(x)) from x
        return done(invoice_id=inv, txn_id=db.val("SELECT txn_id FROM invoice WHERE invoice_id = ?", inv))


# ---- invoices without embedded data ------------------------------------------------
def page_of(e, actor, rid):
    """Pages show bank accounts and prices: accountants see their entities, supervision sees all."""
    r = db.one("SELECT reading_id, txn_id, ent_code, source_file, proposal FROM invoice_reading WHERE reading_id = ?", rid)
    if not r:
        raise HTTPException(404, "Page not found")
    if not e.sees_page(actor, r["ent_code"]):
        raise HTTPException(403, "Only accountants of the entity and supervision see invoice pages")
    return r


@app.get("/api/readings/{rid}")
def one_reading(rid: str, x_persona: str = Header()):
    with unit(x_persona) as e:
        page_of(e, x_persona, rid)
        return out(e.reading(rid))


@app.get("/api/readings/{rid}/page/{n}.png")
def page_image(rid: str, n: int, x_persona: str = Header()):
    with unit(x_persona) as e:
        r = page_of(e, x_persona, rid)
    kept = json.loads(r["proposal"]).get("pages", [])
    if not 1 <= n <= len(kept):
        raise HTTPException(404, "Page not found")
    return Response(
        shown(r["source_file"], n - 1, kept[n - 1]["turn"]), media_type="image/png", headers={"Cache-Control": "private, no-store"}
    )


@app.get("/api/readings/{rid}/original")
def page_original(rid: str, x_persona: str = Header()):
    with unit(x_persona) as e:
        return original(page_of(e, x_persona, rid)["source_file"], rid)


@app.post("/api/readings/{rid}/check")
def check_reading(rid: str, body: dict[str, Any], x_persona: str = Header()):
    with db.lock:
        txn = db.val("SELECT txn_id FROM invoice_reading WHERE reading_id = ?", rid)
    try:
        with unit(x_persona, txn, "check an invoice page") as e:
            e.check_page(x_persona, rid, body)
    except Repeated:
        pass
    with db.lock:
        return out(db.one("SELECT txn_id, invoice_id, status FROM invoice_reading WHERE reading_id = ?", rid))


# ---- supervision ---------------------------------------------------------------
@app.get("/api/controls")
def controls():
    with unit() as e:
        both = db.q("""SELECT p.name, a.ent_code, STRING_AGG(a.role, ', ' ORDER BY a.role) AS roles FROM role_assignment a JOIN person p USING (person_id)
                       WHERE a.role IN ('PURCHASER', 'ACCOUNTANT', 'SUPERVISOR') GROUP BY 1, 2 HAVING COUNT(DISTINCT a.role) > 1""")
        return out(
            dict(
                chain=e.verify_chain(),
                tampered=bool(db.state("tamper")),
                alerts=[a | dict(detail=e.named(a["detail"])) for a in db.q("SELECT * FROM control_alert ORDER BY status, alert_id DESC")],
                anchors=db.q("SELECT * FROM ledger_anchor ORDER BY anchor_hour DESC LIMIT 100"),
                role_conflicts=both,
                failed=db.q(
                    "SELECT seq, business_key, action, process_id, node_id, created_at FROM process_command WHERE status = 'FAILED' ORDER BY seq"
                ),
                ai=db.q("SELECT * FROM ai_suggestion ORDER BY suggestion_id DESC"),
                events=e.readable(
                    db.q(
                        "SELECT seq, occurred_at, actor_id, actor_role, action, txn_id, doc_id, hash FROM event_log ORDER BY seq DESC LIMIT 60"
                    )
                ),
                policies=db.q("SELECT * FROM policy ORDER BY policy_key"),
                levels=db.q(
                    "SELECT level, above_eur, STRING_AGG(ent_code, ', ' ORDER BY ent_code) AS ents FROM approval_level WHERE valid_to IS NULL OR valid_to >= ? GROUP BY 1, 2 ORDER BY 1, 2",
                    e.now.date(),
                ),
            )
        )


@app.post("/api/controls/run")
def run_controls(x_persona: str = Header()):
    with unit(x_persona, None, "run controls") as e:
        return e.run_controls(x_persona)


@app.post("/api/controls/commands/{seq}/retry")
def retry(seq: int, x_persona: str = Header()):
    with unit(x_persona, None, "repeat a command") as e:
        e.retry_command(x_persona, seq)
    return dict(ok=True)


@app.post("/api/controls/alerts/{alert}")
def review(alert: str, body: Decision, x_persona: str = Header()):
    with unit(x_persona, None, "review a finding") as e:
        e.review_alert(x_persona, alert, body.yes, body.note)
    return dict(ok=True)


@demo.post("/api/controls/tamper")
def tamper(body: Decision, x_persona: str = Header()):
    with unit(x_persona, None, "alter the log") as e:
        return e.tamper(x_persona, body.yes)


# ---- scenarios, processes, reset -------------------------------------------------
@demo.get("/api/scenarios")
def list_scenarios():
    with unit() as e:
        runs = {}
        for t in db.q("SELECT txn_id, scenario FROM txn WHERE scenario IS NOT NULL ORDER BY txn_id"):
            runs.setdefault(t["scenario"], []).append(dict(txn_id=t["txn_id"], status=e.status(t["txn_id"], e.next_action(t["txn_id"]))))
        nodes = {}
        for r in db.q(
            "SELECT DISTINCT process_id, node_id, scenario FROM event_log JOIN txn USING (txn_id) WHERE scenario IS NOT NULL AND node_id IS NOT NULL ORDER BY scenario"
        ):
            nodes.setdefault(r["process_id"], {}).setdefault(r["node_id"], []).append(r["scenario"])
        ents = {t["scenario"]: t["ent_code"] for t in db.q("SELECT scenario, ent_code FROM txn WHERE scenario IS NOT NULL")}
        return out(
            dict(
                scenarios=[
                    dict(code=c, name=s["name"], shows=s["shows"], who=s["who"], ent_code=ents.get(c), runs=runs.get(c, []))
                    for c, s in scenarios.SCENARIOS.items()
                ],
                nodes=nodes,
            )
        )


@demo.post("/api/scenarios/{code}/start")
def start(code: str):
    if code not in scenarios.SCENARIOS:
        raise HTTPException(404, "Unknown scenario")
    with unit() as e:
        return dict(txn_id=scenarios.start(e, code))


@app.get("/api/process/{pid}.svg")
def process_svg(pid: str, lang: str = "en"):
    if not re.fullmatch(r"[a-z_]+", pid):
        raise HTTPException(404, "Unknown process")
    f = ROOT / "docs" / "diagrams" / f"process-{pid.replace('_', '-')}{'.fr' if lang == 'fr' else ''}.svg"
    if not f.exists():
        raise HTTPException(404, "Unknown process")
    return Response(f.read_text(encoding="utf-8"), media_type="image/svg+xml")


@demo.post("/api/reset")
def reset():
    if FLOWABLE_URL:
        raise Invalid("With Flowable the demo data is reset by emptying both databases: docker compose down -v")
    with unit():
        db.wipe()  # fresh tables: DuckDB may keep deleted keys in an index for a while
        for t in tables():
            db.con.execute(f'INSERT INTO main."{t}" SELECT * FROM snap."{t}"')  # noqa: S608  fixed filters and table names of the database itself
    return dict(ok=True)


@app.get("/health")
def health():
    return dict(ok=True, process_engine="flowable" if FLOWABLE_URL else "built-in")


if DEMO:
    app.include_router(demo)
if STATIC.exists():
    app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
