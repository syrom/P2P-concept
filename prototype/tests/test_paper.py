"""Invoices without embedded data: what the reader proposes, what an accountant may decide and what follows from it."""

import io
import json
from datetime import date
from decimal import Decimal as D

import pytest
from app import main, paper, pdfread, scenarios
from app.errors import Denied, Invalid
from app.pagewriter import scan
from fastapi.testclient import TestClient
from PIL import Image, ImageChops, ImageStat

ocr = pytest.mark.skipif(not pdfread.installed(), reason="Tesseract is not installed")
c = TestClient(main.app)
h = lambda p: {"X-Persona": p}  # noqa: E731


def arrive(e, code, **supplier):
    """Plays a test case until the page lies before the accountant. Returns transaction and page."""
    t = scenarios.start(e, code)
    while (n := e.next_action(t))["action"] != "check":
        if n["action"] == "invoice" and supplier:
            e.supplier_invoice(t, **supplier)
        else:
            scenarios.advance(e, t)
    return t, n["doc"]


def test_reader_finds_every_field_of_a_clean_page(fresh):
    e = fresh
    t, rid = arrive(e, "S34")
    v, truth = e.proposed(rid), json.loads(e.db.state("page:" + rid))
    assert e.reading(rid)["method"] == "TEXT"
    for k in ("number", "issue_date", "currency", "supplier_id", "ent_code", "order_ref"):
        assert v[k] == truth[k], k
    assert [D(v[k]) for k in ("net", "tax", "gross")] == [D("2580"), D("212.85"), D("2792.85")]
    assert [l["po_line_no"] for l in v["lines"]] == [1, 2]


@ocr
def test_reader_works_on_a_scan(fresh):
    e = fresh
    t, rid = arrive(e, "S33")
    r, v = e.reading(rid), e.proposed(rid)
    assert r["method"] == "OCR" and (v["supplier_id"], v["order_ref"], D(v["gross"])) == (
        "S-AGENCE",
        e.db.val("SELECT po_id FROM purchase_order WHERE txn_id = ?", t),
        D("6070.68"),
    )
    box = r["proposal"]["fields"]["gross"]["box"]
    assert box[0] == 1 and all(0 <= x <= 1 for x in box[1:])


def test_without_text_recognition_the_fields_stay_empty(fresh, monkeypatch):
    monkeypatch.setattr(pdfread, "installed", lambda: False)
    paper.words.cache_clear()
    e = fresh
    t, rid = arrive(e, "S33")
    r = e.reading(rid)
    assert (
        r["method"] == "NONE"
        and all(f["value"] is None for k, f in r["proposal"]["fields"].items() if k != "doc_type")
        and "type the values" in r["hints"][0]
    )
    scenarios.play(e, t)
    paper.words.cache_clear()
    i = e.db.one("SELECT * FROM invoice WHERE txn_id = ?", t)
    assert (i["status"], i["posted_by"]) == ("POSTED", "yves"), "typed amounts need a second accountant"


def test_no_invoice_before_the_accountant_confirms(fresh):
    e = fresh
    t, rid = arrive(e, "S34")
    assert not e.db.q("SELECT 1 FROM invoice WHERE txn_id = ?", t)
    v = e.proposed(rid)
    for who in ("mia", "nadia", "claire"):  # requester, supervision, accountant of another entity
        with pytest.raises(Denied):
            e.check_page(who, rid, dict(values=v))
    inv = e.confirm_page("ryan", e.row("invoice_reading", "reading_id", rid), v)
    assert e.row("invoice", "invoice_id", inv)["source_format"] == "PAGE" and e.typed_by(inv) is None
    with pytest.raises(Invalid, match="already been checked"):
        e.check_page("ryan", rid, dict(values=v))


def test_decimal_comma():
    assert [
        paper.value(k, x) for k, x in (("net", "2580,50"), ("rate", "9,975"), ("net", "12.00"), ("iban", "fr76 1234"), ("tax", " "))
    ] == ["2580.5", "9.975", "12", "FR761234", None]
    with pytest.raises(Invalid):
        paper.value("net", "1,234")


@pytest.mark.parametrize(
    "change,message",
    [
        (dict(number=""), "invoice number"),
        (dict(gross="2800"), None),
        (dict(gross="2792.87"), "add up"),
        (dict(net="abc"), "must be numbers"),
        (dict(net="NaN"), "must be numbers"),
        (dict(issue_date="2030-01-01"), "future"),
        (dict(order_ref="PO-9999"), "does not exist"),
        (dict(gross="-1"), "minus"),
        (dict(lines=[]), "at least one line"),
        (dict(doc_type="RECEIPT"), "type of document"),
        (dict(currency="XXX"), "currency"),
        (dict(supplier_id="S-NOBODY"), "supplier"),
    ],
)
def test_impossible_values_are_refused(fresh, change, message):
    e = fresh
    _, rid = arrive(e, "S34")
    with pytest.raises(Invalid, match=message):
        e.check_page("ryan", rid, dict(values=e.proposed(rid) | change))


def test_who_types_an_amount_does_not_release(fresh):
    e = fresh
    t, rid = arrive(e, "S34")
    v = e.proposed(rid)
    v["iban"] = "FR7699999999999999999999999"
    e.check_page("ryan", rid, dict(values=v))
    inv = e.db.val("SELECT invoice_id FROM invoice_reading WHERE reading_id = ?", rid)
    assert e.typed_by(inv) == "ryan"
    log = e.db.val("SELECT detail FROM event_log WHERE action = 'Page compared and confirmed'")
    assert v["iban"] not in log and "…" + v["iban"][-4:] in log, "the log keeps only the end of a bank account"
    n = e.next_action(t)
    assert n["action"] == "resolve" and "BANK_MISMATCH" in e.db.val(
        "SELECT string_agg(kind, ' ') FROM invoice_exception WHERE invoice_id = ?", inv
    )


def test_another_accountant_releases_typed_amounts(fresh):
    e = fresh
    t, rid = arrive(e, "S34")
    v = e.proposed(rid)
    e.db.upd(
        "invoice_reading",
        dict(reading_id=rid),
        proposal=e.db.val("SELECT proposal FROM invoice_reading WHERE reading_id = ?", rid).replace("2792.85", "2729.85"),
    )
    e.check_page("ryan", rid, dict(values=v))
    n = e.next_action(t)
    assert (n["action"], e.people_for(n, "US01", t)) == ("post", ["yves"])
    with pytest.raises(Denied, match="Another accountant"):
        e.perform(t, "ryan", "post", {})
    e.perform(t, "yves", "post", {})
    assert e.db.val("SELECT status FROM invoice WHERE invoice_id = ?", n["doc"]) == "POSTED"


def test_same_file_only_once_unless_returned(fresh):
    e = fresh
    t, rid = arrive(e, "S34")
    raw = e.db.val("SELECT source_file FROM invoice_reading WHERE reading_id = ?", rid)
    with pytest.raises(Invalid, match=rid):
        e.receive_page(raw)
    with pytest.raises(Invalid, match="missing or wrong"):
        e.check_page("ryan", rid, dict(accept=False, reason=" "))
    e.check_page("ryan", rid, dict(accept=False, reason="Please add your address"))
    assert e.db.val("SELECT status FROM outbound_message WHERE message_type = 'PAGE_RETURNED'") and e.next_action(t)["action"] == "invoice"
    assert "address" not in e.db.val("SELECT detail FROM event_log WHERE action = 'Page not accepted'")
    again = e.receive_page(raw)
    assert e.reading(again)["txn_id"] == t, "the order number leads to the transaction"


def test_hints_for_canada(fresh):
    e = fresh
    _, rid = arrive(e, "S35")
    hints = " ".join(e.reading(rid)["hints"])
    assert "GST number was not found" in hints and "QST number was not found" in hints


def picture(size=(900, 1200), kind="PNG"):
    out = io.BytesIO()
    Image.new("L", size, 255).save(out, kind)
    return out.getvalue()


def test_import_of_a_page_through_the_api():
    raw = picture()
    r = c.post("/api/invoices/import", headers=h("ryan"), content=raw)
    assert r.status_code == 200, r.text
    rid = r.json()["reading_id"]
    assert rid in [x["reading_id"] for x in c.get("/api/work", headers=h("claire")).json()["pages"]], (
        "without an order every accountant can take it"
    )
    assert r.json()["visible"], "whoever imported it may open it"
    assert c.get("/api/work", headers=h("camille")).json()["pages"] == []
    for path in ("", "/page/1.png", "/original"):
        assert c.get(f"/api/readings/{rid}{path}", headers=h("camille")).status_code == 403
        assert c.get(f"/api/readings/{rid}{path}", headers=h("nadia")).status_code == 200
    assert c.get(f"/api/readings/{rid}/page/1.png", headers=h("ryan")).content[:4] == b"\x89PNG"
    assert c.get(f"/api/readings/{rid}/page/2.png", headers=h("ryan")).status_code == 404
    assert c.post("/api/invoices/import", headers=h("ryan"), content=raw).status_code == 422
    assert c.post(f"/api/readings/{rid}/check", headers=h("ryan"), json=dict(accept=True, values=dict(lines=[]))).status_code == 422
    assert (
        c.post(f"/api/readings/{rid}/check", headers=h("ryan"), json=dict(accept=False, reason="An empty page")).json()["status"]
        == "RETURNED"
    )
    assert c.get("/api/readings/RD-9999", headers=h("ryan")).status_code == 404


@pytest.mark.parametrize("raw", [b"%PDF-1.7 broken", b"\x89PNG\r\n\x1a\nbroken", b"\xff\xd8\xff\xe0broken", picture((20000, 9000), "PNG")])
def test_damaged_and_oversized_files_are_refused(raw):
    assert c.post("/api/invoices/import", headers=h("ryan"), content=raw).status_code == 422


def test_scan_of_the_same_page_is_the_same_file(fresh):
    e = fresh
    _, rid = arrive(e, "S34")
    raw = e.db.val("SELECT source_file FROM invoice_reading WHERE reading_id = ?", rid)
    assert scan(raw, "x") == scan(raw, "x")
    assert date.fromisoformat(e.proposed(rid)["issue_date"])


def test_grain_and_shadow_are_removed():
    page = Image.new("L", (1200, 800), 255)
    page.paste(0, (200, 300, 700, 330))
    grainy = ImageChops.add(page, Image.effect_noise(page.size, 38), offset=-128)
    shaded = ImageChops.multiply(page, Image.linear_gradient("L").resize(page.size).point(lambda v: 110 + v * 145 // 255))
    for im in (grainy, shaded):
        out = pdfread.cleaned(im)
        assert ImageStat.Stat(out.crop((100, 500, 1100, 780))).mean[0] > 235, "the paper is white"
        assert ImageStat.Stat(out.crop((250, 308, 650, 322))).mean[0] < 60, "the ink stays dark"


def test_a_small_charge_is_not_taken_for_the_tax():
    def row(y, *cells):
        return [
            pdfread.Word(w, x + i * 0.05, y, x + i * 0.05 + 0.04, y + 0.01, 0.99) for x, text in cells for i, w in enumerate(text.split())
        ]

    words = (
        row(0.3, (0.1, "Sub-total"), (0.8, "850.00"))
        + row(0.33, (0.1, "Tax on freight"), (0.8, "8.75"))
        + row(0.36, (0.1, "Total net"), (0.8, "858.75"))
        + row(0.39, (0.1, "VAT 19 %"), (0.8, "163.16"))
    )
    f = pdfread.propose([dict(words=words)])["fields"]  # the total itself could not be read
    assert max(f[k]["conf"] for k in ("net", "tax", "gross")) < pdfread.SURE
    f = pdfread.propose([dict(words=words + row(0.42, (0.1, "Total due"), (0.8, "1021.91")))])["fields"]
    assert [str(f[k]["value"]) for k in ("net", "tax", "gross")] == ["858.75", "163.16", "1021.91"]


@pytest.mark.parametrize("stated,cent", [("2792.86", "D"), ("2792.84", "C")])
def test_one_cent_is_booked_as_rounding(fresh, stated, cent):
    e = fresh
    t, rid = arrive(e, "S34")
    e.check_page("ryan", rid, dict(values=e.proposed(rid) | dict(gross=stated)))
    n = e.next_action(t)
    e.perform(t, "yves", n["action"], {})
    i = e.db.one("SELECT * FROM invoice WHERE invoice_id = ?", n["doc"])
    assert i["status"] == "POSTED" and D(str(i["gross_amount"])) == D(str(i["payable_amount"])) == D(stated), (
        "the supplier gets the stated total"
    )
    lines = e.db.q("SELECT side, amount, text FROM posting_line WHERE invoice_id = ?", n["doc"])
    assert [(x["side"], D(str(x["amount"]))) for x in lines if x["text"] == "Rounding"] == [(cent, D("0.01"))]
    assert sum(x["amount"] if x["side"] == "D" else -x["amount"] for x in lines) == 0
