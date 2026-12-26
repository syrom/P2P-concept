"""Demo functions, reading of originals, repeated requests, language model, hostile files."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from app import ai, einvoice, main, pdfread
from app.main import app
from fastapi.testclient import TestClient

c = TestClient(app)
KEY = "0123456789abcdef0123"
NEED = dict(
    title="Markers",
    justification="Workshop",
    supplier_id="S-BUREAU",
    lines=[dict(description="Markers", category_code="OFFICE", qty=10, unit_price=2.5)],
)


@pytest.fixture(autouse=True)
def clean():
    assert c.post("/api/reset").status_code == 200


def h(person, key=None):
    return {"X-Persona": person, **({"Idempotency-Key": key} if key else {})}


def test_without_the_switch_the_demo_functions_are_gone():
    """A second process, because the switch is read once at the start."""
    code = """
import json
from fastapi.testclient import TestClient
from app.main import app, db
c = TestClient(app)
h = {"X-Persona": "nadia"}
out = {p: c.post("/api/" + p, headers=h, json={"yes": True}).status_code for p in ("reset", "txns/T-1/advance", "scenarios/S01/start", "controls/tamper")}
out["scenarios"] = c.get("/api/scenarios").status_code
for a in ("invoice", "rfq_bids", "duplicate", "settlement"):
    out[a] = c.post("/api/txns/T-1/do", headers=h, json={"action": a}).status_code
print(json.dumps(dict(gone=out, demo=c.get("/api/meta").json()["demo"], txns=db.val("SELECT COUNT(*) FROM txn"), controls=c.get("/api/controls").status_code, other=c.get("/api/meta", headers={"Origin": "https://elsewhere.example"}).headers.get("access-control-allow-origin"))))
"""
    env = {k: v for k, v in os.environ.items() if k not in ("P2P_DEMO", "P2P_ORIGINS", "P2P_DB", "FLOWABLE_URL")}
    r = subprocess.run(
        [sys.executable, "-c", code], cwd=Path(main.__file__).parents[1], env=env, capture_output=True, text=True, timeout=120
    )
    assert r.returncode == 0, r.stderr[-800:]
    d = json.loads(r.stdout.splitlines()[-1])
    assert set(d["gone"].values()) <= {404, 405}, d["gone"]
    assert (d["demo"], d["txns"], d["controls"], d["other"]) == (False, 0, 200, None)
    env |= dict(FLOWABLE_URL="http://127.0.0.1:1/x")
    r = subprocess.run(
        [sys.executable, "-c", "import app.main"], cwd=Path(main.__file__).parents[1], env=env, capture_output=True, text=True, timeout=120
    )
    assert r.returncode and "FLOWABLE_PASSWORD" in r.stderr


def test_originals_follow_the_rule_for_pages():
    ent = main.db.val("SELECT ent_code FROM invoice WHERE invoice_id = 'INV-0001'")
    path = "/api/invoices/INV-0001/original"
    assert ent == "FR01" and c.get(path).status_code == 422  # no person
    assert {p: c.get(path, headers=h(p)).status_code for p in ("claire", "nadia", "camille", "ryan", "nobody")} == dict(
        claire=200, nadia=200, camille=403, ryan=403, nobody=401
    )


def test_only_accountants_import():
    raw = c.get("/api/invoices/INV-0001/original", headers=h("claire")).content
    r = c.post("/api/invoices/import", headers=h("camille"), content=raw)
    assert r.status_code == 403 and r.json()["blocked"]
    r = c.post("/api/invoices/import", headers=h("claire"), content=raw)
    assert r.status_code != 403


def count(table):
    return main.db.val(f"SELECT COUNT(*) FROM {table}")


def test_a_repeated_submit_creates_one_requisition():
    before = count("requisition")
    first, second = (c.post("/api/requisitions", headers=h("camille", KEY), json=NEED) for _ in range(2))
    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    assert count("requisition") == before + 1
    assert c.post("/api/requisitions", headers=h("camille", KEY + "x"), json=NEED).json() != first.json()  # a new key is a new wish


def test_a_repeated_step_is_carried_out_once():
    t = c.post("/api/requisitions", headers=h("camille"), json=NEED).json()["txn_id"]
    a, b = (c.post(f"/api/txns/{t}/do", headers=h("hugo", KEY), json=dict(action="approve", params=dict(approve=True))) for _ in range(2))
    assert a.status_code == b.status_code == 200 and a.json()["events"] == b.json()["events"]


def test_a_key_belongs_to_one_person_and_one_address():
    assert c.post("/api/requisitions", headers=h("camille", KEY), json=NEED).status_code == 200
    assert c.post("/api/requisitions", headers=h("hugo", KEY), json=NEED).status_code == 422
    assert c.post("/api/controls/run", headers=h("camille", KEY)).status_code == 422
    assert c.post("/api/requisitions", headers=h("camille", "short"), json=NEED).status_code == 422


def test_a_refused_request_does_not_use_up_its_key():
    assert c.post("/api/requisitions", headers=h("camille", KEY), json=dict(NEED, lines=[])).status_code == 422
    assert c.post("/api/requisitions", headers=h("camille", KEY), json=NEED).status_code == 200


def test_the_language_model_is_asked_without_the_lock(monkeypatch):
    """Another thread must get the database while the model is thinking."""
    from concurrent.futures import ThreadPoolExecutor

    def slow(text, cats, items):
        with ThreadPoolExecutor(1) as other:
            assert other.submit(main.db.lock.acquire, timeout=2).result(), "the database is locked"
            other.submit(main.db.lock.release).result()
        item = next(iter(items))
        return dict(
            title="Vests",
            currency="XXX",
            supplier_id=None,
            lines=[dict(item_id=item, description="Vest", category_code=None, qty=2.0, unit_price=0.01)],
            reasons=[],
            confidence=0.5,
        )

    monkeypatch.setenv("AI_BASE_URL", "http://model")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setattr(ai, "model", slow)
    r = c.post("/api/ai/intake", headers=h("camille"), json=dict(text="Two safety vests")).json()
    price = main.db.val("SELECT price FROM catalogue_item WHERE item_id = ?", r["lines"][0]["item_id"])
    assert (r["model"], r["currency"], r["lines"][0]["unit_price"]) == ("test-model", None, float(price))  # never a price from the model
    monkeypatch.setattr(ai, "model", lambda *a, **k: {}["x"])
    r = c.post("/api/ai/intake", headers=h("camille"), json=dict(text="Two safety vests")).json()
    assert r["model"] == "rules-1" and "did not give a usable answer" in r["reasons"][0]


@pytest.mark.parametrize("charset", ["utf-8", "utf-16"])
def test_a_doctype_is_refused_by_the_parser(charset):
    bomb = f'<?xml version="1.0" encoding="{charset}"?><!DOCTYPE a [<!ENTITY x "y">]><Invoice>&x;</Invoice>'.encode(charset)
    with pytest.raises(ValueError, match="DOCTYPE"):
        einvoice.read(bomb)


def test_a_small_pdf_cannot_unpack_to_a_huge_file():
    from io import BytesIO

    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(100, 100)
    w.add_attachment("factur-x.xml", b" " * (einvoice.MAX_XML * 4))
    w._objects = [o.flate_encode() if hasattr(o, "flate_encode") and len(o.get_data()) > 1000 else o for o in w._objects]
    out = BytesIO()
    w.write(out)
    assert len(out.getvalue()) < 1_000_000
    with pytest.raises(ValueError):
        einvoice.read(out.getvalue())


def test_text_recognition_stops_after_its_time(monkeypatch):
    from io import BytesIO

    from PIL import Image

    im, out = Image.new("L", (400, 400), 255), BytesIO()
    im.save(out, "TIFF", save_all=True, append_images=[im, im])
    seen = []
    monkeypatch.setattr(pdfread, "installed", lambda: ["eng"])
    monkeypatch.setattr(pdfread, "TOTAL", 0)
    monkeypatch.setattr(pdfread, "recognise", lambda *a: seen.append(1) or (0, []))
    assert len(pdfread.pages(out.getvalue())) == 3 and not seen


def test_the_page_loads_nothing_from_elsewhere():
    import re

    static = main.STATIC
    for f in [static / "index.html", static / "style.css", *static.glob("*.js")]:
        assert not re.findall(r"""(?:src|href|url\(|import|fetch\()\s*=?\s*["'(]*https?://""", f.read_text(encoding="utf-8")), f.name


def test_the_weak_part_of_pillow_is_not_used():
    """The exception for CVE-2026-137940 in the package audit holds only as long as nobody uses ImageMath."""
    app = Path(__file__).resolve().parents[1] / "app"
    assert not [f.name for f in app.glob("*.py") if "ImageMath" in f.read_text(encoding="utf-8")]


def test_names_in_statements_are_checked(fresh):
    """Column names never carry a second statement, whatever a caller passes."""
    with pytest.raises(ValueError):
        fresh.db.ins("txn", **{"txn_id) VALUES ('x'); --": 1})
    with pytest.raises(ValueError):
        fresh.db.upd("txn; DROP TABLE txn", dict(txn_id="T-0001"), title="x")
