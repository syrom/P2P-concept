"""Invoice formats: official samples, round trips, hostile files and the way through the process."""

from decimal import Decimal as D
from pathlib import Path

import pytest
from app import einvoice, scenarios
from app.engine import Engine
from app.errors import Invalid

SAMPLES = Path(__file__).parent / "invoices"


def sample(name):
    return (SAMPLES / name).read_bytes()


def plain_doc(**kw):
    lines = [
        dict(description="Büro & <Co>", qty=D(3), unit_price=D("10.00"), net=D("30.00"), rate=D(20), category="S", po_line_no=1),
        dict(description="Guide", qty=D(1), unit_price=D("50.00"), net=D("50.00"), rate=D("5.5"), category="S", po_line_no=2),
    ]
    return dict(
        dict(
            number="R-1",
            issue_date=__import__("datetime").date(2026, 11, 5),
            currency="EUR",
            supplier_name="Bureau & Co SAS",
            supplier_tax_id="FR11000000001",
            ent_code="FR01",
            buyer_name="COMP SA (MOTHER)",
            buyer_tax_id="FR22000000001",
            doc_type="INVOICE",
            ibans=["FR7600001000010000000000001"],
            net=D("80.00"),
            tax=D("8.75"),
            lines=lines,
        ),
        **kw,
    )


@pytest.mark.parametrize("case", ["01.01a", "02.03a"])
def test_same_invoice_in_both_languages(case):
    a, b = einvoice.read(sample(f"{case}-INVOICE_ubl.xml")), einvoice.read(sample(f"{case}-INVOICE_uncefact.xml"))
    assert (a["format"], b["format"]) == ("UBL", "CII") and a["profile"] == b["profile"] == "XRechnung 3.0"
    for k in ("number", "issue_date", "currency", "net", "tax", "gross", "supplier_name", "ibans", "doc_type"):
        assert a[k] == b[k], k
    assert [(l["net"], l["rate"], l["qty"]) for l in a["lines"]] == [(l["net"], l["rate"], l["qty"]) for l in b["lines"]]


@pytest.mark.parametrize("name", ["04.01a-INVOICE_ubl.xml", "04.05a-INVOICE_uncefact.xml"])
def test_extension_with_lines_below_lines(name):
    d = einvoice.read(sample(name))
    assert d["profile"] == "XRechnung 3.0 Extension" and sum(l["net"] for l in d["lines"]) == d["net"]


@pytest.mark.parametrize("name", ["01.20a-INVOICE_ubl.xml", "01.20a-INVOICE_uncefact.xml"])
def test_self_billed_is_refused(name):
    with pytest.raises(ValueError, match="Self-billed"):
        einvoice.read(sample(name))


@pytest.mark.parametrize("fmt", einvoice.FORMATS)
@pytest.mark.parametrize("kind", ["INVOICE", "ADVANCE", "CREDIT_NOTE"])
def test_round_trip(fmt, kind):
    doc = plain_doc(doc_type=kind, order_ref="PO-0001", corrects="R-0")
    d = einvoice.read(einvoice.write(doc, fmt))
    assert d["format"] == fmt and d["due"] == d["gross"] == D("88.75")
    for k in (
        "number",
        "issue_date",
        "currency",
        "supplier_tax_id",
        "buyer_tax_id",
        "ent_code",
        "doc_type",
        "ibans",
        "net",
        "tax",
        "order_ref",
        "corrects",
    ):
        assert d[k] == doc[k], k
    assert [{k: l[k] for k in doc["lines"][0]} for l in d["lines"]] == doc["lines"]


def change(fmt="UBL", *pairs):
    text = einvoice.write(plain_doc(), fmt).decode()
    for a, b in pairs:
        assert a in text, a
        text = text.replace(a, b)
    return text


ALLOWANCE = """<cac:AllowanceCharge><cbc:ChargeIndicator>false</cbc:ChargeIndicator><cbc:AllowanceChargeReason>Loyalty</cbc:AllowanceChargeReason><cbc:Amount currencyID="EUR">10.00</cbc:Amount>
  <cac:TaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>20</cbc:Percent></cac:TaxCategory></cac:AllowanceCharge><cac:TaxTotal>"""


def discounted():
    return change(
        "UBL",
        ("<cac:TaxTotal>", ALLOWANCE),
        (">8.75<", ">6.75<"),
        (">6.00<", ">4.00<"),
        (">30.00</cbc:TaxableAmount>", ">20.00</cbc:TaxableAmount>"),
        (">80.00</cbc:TaxExclusiveAmount>", ">70.00</cbc:TaxExclusiveAmount>"),
        (">88.75<", ">76.75<"),
    )


def test_allowance_becomes_a_line():
    d = einvoice.read(discounted().encode())
    x = d["lines"][-1]
    assert (x["net"], x["rate"], x["extra"], x["description"]) == (-10, 20, True, "Allowance: Loyalty") and d["net"] == 70


def test_price_per_hundred_and_second_tax_currency():
    text = change(
        "UBL",
        (
            """<cbc:PriceAmount currencyID="EUR">10.00</cbc:PriceAmount>""",
            """<cbc:PriceAmount currencyID="EUR">1000</cbc:PriceAmount><cbc:BaseQuantity>100</cbc:BaseQuantity>""",
        ),
        (
            "<cac:LegalMonetaryTotal>",
            '<cac:TaxTotal><cbc:TaxAmount currencyID="SEK">99.00</cbc:TaxAmount></cac:TaxTotal><cac:LegalMonetaryTotal>',
        ),
    )
    d = einvoice.read(text.encode())
    assert d["lines"][0]["unit_price"] == 10 and d["tax"] == D("8.75")


def test_negative_invoice_is_a_credit_note():
    lines = [dict(plain_doc()["lines"][0], qty=D(-3), net=D(-30))]
    d = einvoice.read(einvoice.write(plain_doc(lines=lines, net=D(-30), tax=D(-6)), "CII"))
    assert (d["doc_type"], d["net"], d["tax"], d["lines"][0]["qty"]) == ("CREDIT_NOTE", 30, 6, 3)


@pytest.mark.parametrize("encoding", ["utf-16", "iso-8859-1"])
def test_other_character_sets(encoding):
    raw = change().replace("encoding='utf-8'", f"encoding='{encoding}'").encode(encoding)
    assert einvoice.read(raw)["lines"][0]["description"] == "Büro & <Co>"


@pytest.mark.parametrize(
    "raw,text",
    [
        (b"", "not valid XML"),
        (b"<x/>", "not an invoice"),
        (b"%PDF-1.7 broken", "PDF"),
        (b"\x00\xff\x80", "not readable"),
        (b"<CrossIndustryDocument/>", "ZUGFeRD 1.0"),
        (change().replace("<cbc:ID>R-1</cbc:ID>", "").encode(), "Number, date or currency"),
        (change("UBL", (">8.75<", ">9.75<")).encode(), "does not add up"),
        (change("UBL", (">30.00<", ">NaN<")).encode(), "not a number"),
        (change("UBL", (">30.00<", ">1e999999<")).encode(), "not a number"),
        (change("CII", (einvoice.XRECHNUNG, "urn:factur-x.eu:1p0:minimum")).encode(), "MINIMUM"),
        (change("CII", (einvoice.XRECHNUNG, "urn:factur-x.eu:1p0:basicwl")).encode(), "BASIC WL"),
        ('<?xml version="1.0" encoding="utf-16"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'.encode("utf-16"), "DOCTYPE"),
        (b'<?xml version="1.0" encoding="utf-7"?><x/>', "character set"),
    ],
)
def test_bad_files_are_refused_with_a_reason(raw, text):
    with pytest.raises(ValueError, match=text):
        einvoice.read(raw)


def test_pdf_without_data_is_refused():
    from io import BytesIO

    from pypdf import PdfWriter

    w, out = PdfWriter(), BytesIO()
    w.add_blank_page(100, 100)
    w.write(out)
    with pytest.raises(ValueError, match="no structured invoice"):
        einvoice.read(out.getvalue())


def test_all_formats_arrive_in_the_process(full):
    rows = full.db.q(
        "SELECT source_format, source_file, source_sha256, net_amount, tax_charged FROM invoice WHERE source_format <> 'PAGE'"
    )  # pages without data: test_paper.py
    assert {r["source_format"] for r in rows} == set(einvoice.FORMATS)
    for r in rows:
        d = einvoice.read(r["source_file"])
        assert (d["net"], d["tax"]) == (abs(r["net_amount"]), abs(r["tax_charged"]))


def waiting(e):
    """An order that is received and waits for its invoice, and the document its supplier would send."""
    t = scenarios.one(e, scenarios.start, "S01")
    while e.next_action(t)["action"] != "invoice":
        scenarios.advance(e, t)
    sent = []
    e.intake = lambda raw, *a: sent.append(raw)
    e.supplier_invoice(t)
    del e.intake
    return t, einvoice.read(sent[0])


def arrive(e, doc):
    raw = doc if isinstance(doc, bytes) else einvoice.write(doc)
    inv = scenarios.one(e, Engine.intake, raw)
    return e.row("invoice", "invoice_id", inv), {x["kind"] for x in e.open_exceptions(inv)}


def test_wrong_addressee_and_unknown_buyer(fresh):
    _, doc = waiting(fresh)
    with pytest.raises(Invalid, match="addressed to"):
        arrive(fresh, dict(doc, buyer_name="COMP Deutschland GmbH", buyer_tax_id="DE900000001"))
    with pytest.raises(Invalid, match="names no order"):
        arrive(fresh, dict(doc, order_ref=None, ent_code="Reception", buyer_tax_id=None))
    i, found = arrive(fresh, dict(doc, order_ref=None, ent_code="Reception"))
    assert i["ent_code"] == "FR01" and found == {"NO_APPROVAL"}, "the VAT ID is enough to find the entity"


def test_partly_paid_invoice_needs_a_decision(fresh):
    _, doc = waiting(fresh)
    text = einvoice.write(doc).decode()
    paid = f">{doc['gross']:.2f}</cbc:PayableAmount>"
    assert paid in text
    assert arrive(fresh, text.replace(paid, ">1.00</cbc:PayableAmount>").encode())[1] == {"AMOUNT"}


def test_discount_on_the_whole_invoice_is_not_an_advance(fresh):
    t, doc = waiting(fresh)
    off = dict(doc["lines"][0], qty=D(-1), unit_price=D(5), net=D(-5), description="Loyalty discount", po_line_no=None)
    doc = dict(doc, lines=[*doc["lines"], off], net=doc["net"] - 5, tax=doc["tax"] - 1)
    real = einvoice.read
    try:
        einvoice.read = lambda raw: (d := real(raw)) | dict(lines=[dict(l, extra=l["net"] < 0) for l in d["lines"]])
        i, found = arrive(fresh, doc)
    finally:
        einvoice.read = real
    assert not found and i["advance_deducted"] == 0
    assert "409100" not in {l["group_acct"] for l in fresh.invoice_lines(i["invoice_id"])}


@pytest.mark.parametrize("off,allowed", [("0.01", True), ("-0.01", True), ("0.02", False), ("-0.02", False)])
def test_total_may_differ_by_one_cent(off, allowed):
    d = dict(lines=[dict(net=D("100.00"), rate=D(20))], net=D("100.00"), tax=D("20.00"), gross=D("120.00") + D(off))
    if allowed:
        einvoice.check_sums(d, [])
    else:
        with pytest.raises(ValueError, match="does not add up"):
            einvoice.check_sums(d, [])
