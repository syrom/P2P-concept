import pytest
from app.main import app
from fastapi.testclient import TestClient

c = TestClient(app)


@pytest.fixture(autouse=True)
def clean():
    assert c.post("/api/reset").status_code == 200


def h(p):
    return {"X-Persona": p}


def need(**kw):
    return dict(
        dict(
            title="Markers",
            justification="Workshop",
            supplier_id="S-BUREAU",
            lines=[dict(description="Markers", category_code="OFFICE", qty=10, unit_price=2.5)],
        ),
        **kw,
    )


def do(txn, who, action, **params):
    return c.post(f"/api/txns/{txn}/do", headers=h(who), json=dict(action=action, params=params))


@pytest.mark.parametrize(
    "path", ["meta", "txns", "budgets", "contracts", "finance", "controls", "scenarios", "process/requisition_to_order.svg"]
)
def test_reads(path):
    assert c.get("/api/" + path).status_code == 200


def test_every_transaction_opens():
    for t in c.get("/api/txns").json():
        assert c.get(f"/api/txns/{t['txn_id']}").status_code == 200


def test_whole_flow_by_hand():
    p = c.post("/api/requisitions/preview", headers=h("camille"), json=need()).json()
    assert [s["acting_id"] for s in p["steps"]] == ["hugo"]
    t = c.post("/api/requisitions", headers=h("camille"), json=need()).json()["txn_id"]
    assert do(t, "camille", "approve").status_code == 403  # own requisition
    assert do(t, "hugo", "approve", approve=True).status_code == 200
    buyer = c.get(f"/api/txns/{t}").json()["open"]["people"][0]
    assert do(t, buyer, "order").status_code == 200
    assert do(t, "camille", "receive").status_code == 200
    r = do(t, "camille", "invoice").json()
    assert r["status"] == "Complete" and r["invoices"][0]["posted_by"] == "SYSTEM"


def test_blocked_attempt_leaves_a_finding_but_no_change():
    t = c.post("/api/requisitions", headers=h("camille"), json=need()).json()["txn_id"]
    n = len(c.get("/api/controls").json()["alerts"])
    assert do(t, "camille", "approve").status_code == 403
    after = c.get("/api/controls").json()
    assert len(after["alerts"]) == n + 1 and after["chain"]["ok"]
    assert c.get(f"/api/txns/{t}").json()["approvals"][0]["status"] == "PENDING"


def test_project_code_is_mandatory_only_in_ca01():
    line = [dict(description="Flyers", category_code="MARKETING", qty=1, unit_price=300)]
    r = c.post("/api/requisitions/preview", headers=h("emilie"), json=need(supplier_id="S-AGENCE", lines=line))
    assert "PROJ_CODE" in r.json()["problem"]
    assert (
        "problem"
        not in c.post(
            "/api/requisitions/preview", headers=h("emilie"), json=need(supplier_id="S-AGENCE", lines=line, proj_code="P-NORTH")
        ).json()
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(title=""),
        dict(lines=[]),
        dict(lines=[dict(description="x", category_code="OFFICE", qty=-1, unit_price=1)]),
        dict(lines=[dict(description="x", category_code="NOPE", qty=1, unit_price=1)]),
        dict(lines=[dict(description="x", category_code="OFFICE", qty="NaN", unit_price=1)]),
        dict(plan=dict(months=5)),
        dict(supplier_id="nobody"),
        dict(advance_pct="abc"),
    ],
)
def test_bad_input_is_refused(bad):
    assert c.post("/api/requisitions", headers=h("camille"), json=need(**bad)).status_code in (403, 422)


def test_long_term_contract_from_the_form():
    plan = dict(start="2026-12-01", months=1, count=12, amount=250, category_code="SOFTWARE")
    r = c.post(
        "/api/requisitions",
        headers=h("marc"),
        json=need(title="Archive service", dptmt_code="FR-PUR", lines=[], plan=plan, payment_type="RECURRING"),
    )
    assert r.status_code == 200, r.text
    assert len(c.get("/api/txns/" + r.json()["txn_id"]).json()["schedule"]) == 12
    assert c.post("/api/requisitions/preview", headers=h("camille"), json=need(lines=[], plan=plan)).json()["problem"]


def test_intake_and_outcome():
    r = c.post("/api/ai/intake", headers=h("camille"), json=dict(text="We need 25 safety vests at 29.50 EUR each")).json()
    assert r["lines"][0]["qty"] == 25 and r["lines"][0]["unit_price"] == 29.5 and r["lines"][0]["category_code"] == "SAFETY"
    r = c.post("/api/ai/intake", headers=h("camille"), json=dict(text="10 laptops for new colleagues")).json()
    assert r["lines"][0]["item_id"] == "LT-14" and r["lines"][0]["qty"] == 10
    c.post(
        "/api/requisitions",
        headers=h("camille"),
        json=dict(title=r["title"], justification="Starters", lines=r["lines"], suggestion_id=r["suggestion_id"]),
    )
    assert c.get("/api/controls").json()["ai"][0]["outcome"] == "ACCEPTED"


@pytest.mark.parametrize(
    "s,v", [("1.200,50", 1200.5), ("1,200.50", 1200.5), ("1.200", 1200), ("12 500", 12500), ("29.5", 29.5), ("29,50", 29.5)]
)
def test_numbers(s, v):
    from app.ai import number

    assert number(s) == v


def test_invoice_import_round_trip():
    raw = c.get("/api/invoices/INV-0001/original", headers=h("claire")).content
    r = c.post("/api/invoices/import", headers=h("claire"), content=raw)
    assert r.status_code == 200, r.text
    inv = [i for i in c.get("/api/txns/" + r.json()["txn_id"]).json()["invoices"] if i["invoice_id"] == r.json()["invoice_id"]][0]
    assert "DUPLICATE" in [x["kind"] for x in inv["exceptions"]]
    for bad in (b"<x/>", b"hello", b"\xff\xfe", b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'):
        assert c.post("/api/invoices/import", headers=h("claire"), content=bad).status_code == 422


def test_tamper_demo():
    sup = next(p["person_id"] for p in c.get("/api/meta").json()["people"] if "SUPERVISOR" in p["roles"])
    assert c.post("/api/controls/tamper", headers=h("camille"), json=dict(yes=True)).status_code == 403
    assert c.post("/api/controls/tamper", headers=h(sup), json=dict(yes=True)).json()["ok"] is False
    assert c.post("/api/controls/tamper", headers=h(sup), json=dict(yes=False)).json()["ok"] is True
    assert c.post("/api/controls/run", headers=h(sup)).json()["ok"] is True


def test_scenario_can_be_replayed():
    for code in ("S16", "S18", "S15"):
        t = c.post(f"/api/scenarios/{code}/start").json()["txn_id"]
        for _ in range(40):
            if c.post(f"/api/txns/{t}/advance").status_code != 200:
                break
        assert c.get(f"/api/txns/{t}").json()["status"] == "Complete"


def test_catalogue_update_online_and_manual():
    cats = {x["source"]: x for x in c.get("/api/contracts").json()["catalogues"]}
    assert c.post(f"/api/catalogues/{cats['API']['catalogue_id']}/sync", headers=h("marc")).json()["changes"] > 0
    assert c.post(f"/api/catalogues/{cats['API']['catalogue_id']}/sync", headers=h("camille")).status_code == 403
    r = c.post(
        f"/api/catalogues/{cats['MANUAL']['catalogue_id']}/items",
        headers=h("marc"),
        json=dict(sku="new-1", name="Desk pad", price=12, category_code="OFFICE"),
    )
    assert r.status_code == 200, r.text


def test_substitute_through_the_api():
    today = c.get("/api/meta").json()["now"][:10]
    asked = [d for d in c.get("/api/work", headers=h("isabelle")).json()["asked"]]
    assert [d["delegator_id"] for d in asked] == ["hugo"]
    body = dict(task="RECEIPT", delegate_id="camille", valid_from=today, valid_to=today)
    assert c.post("/api/delegations", json=dict(body, valid_to="soon"), headers=h("marc")).status_code == 422
    assert c.post("/api/delegations", json=dict(body, task="ORDER"), headers=h("marc")).status_code == 422
    assert c.post("/api/delegations", json=dict(body, delegator_id="marc"), headers=h("sofia")).status_code == 403
    did = c.post("/api/delegations", json=body, headers=h("marc")).json()["delegation_id"]
    assert c.post(f"/api/delegations/{did}/answer", json=dict(yes=True), headers=h("marc")).status_code == 403
    assert c.post(f"/api/delegations/{did}/answer", json=dict(yes=True), headers=h("camille")).status_code == 200
    assert {d["delegation_id"]: d["status"] for d in c.get("/api/delegations").json()}[did] == "ACTIVE"
    assert c.post(f"/api/delegations/{did}/end", headers=h("camille")).status_code == 200
    assert c.post(f"/api/delegations/{did}/end", headers=h("camille")).status_code == 422


def test_pseudonyms_are_not_delivered():
    assert "HR-" not in c.get("/api/meta").text
    assert "HR-" not in c.get("/api/controls", headers=h("nadia")).text
