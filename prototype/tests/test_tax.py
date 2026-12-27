"""Tax by place and day, the comparison with the invoice, and the accounts from the rule table."""

import re
from datetime import date, timedelta
from decimal import Decimal as D
from itertools import product

import pytest
from app import einvoice, scenarios, seed, tax
from app.buying import Invalid
from app.engine import Engine
from test_einvoice import arrive, waiting

FR, QC = dict(country="FR", region=None), dict(country="CA", region="QC")


def expected(e, ent, place, supplier, category, day=date(2026, 6, 1)):
    """Tax codes found for an entity, a place, a supplier (country, region) and a category."""
    rules = tax.rules_for(
        e.db,
        e.row("ent", "ent_code", ent),
        place,
        dict(country=supplier[0], state_province=supplier[1]),
        e.row("category", "category_code", category),
        day,
    )
    return {r["tax_code"]: r["rate"] for r in rules}


def with_tax(e, rate, change=None):
    """Scenario S01 (net 1,180.00, tax 236.00) with another tax rate on the invoice, stopped at the exception."""
    t = scenarios.one(e, scenarios.start, "S01")
    while e.next_action(t)["action"] != "invoice":
        scenarios.advance(e, t)
    if change:
        change(t)
    scenarios.one(e, Engine.supplier_invoice, t, "INVOICE", 1, False, rate)
    return t, e.db.val("SELECT invoice_id FROM invoice WHERE txn_id = ?", t)


def accept(e, t, inv, ok=True):
    who = e.people_for(e.next_action(t), "FR01", t)[0]
    scenarios.one(e, Engine.resolve, who, inv, ok, "Clarified with the supplier")
    if ok:
        scenarios.play(e, t)
    return {
        r["group_acct"]: r["amount"]
        for r in e.db.q(
            "SELECT group_acct, sum(CASE side WHEN 'D' THEN amount ELSE -amount END) AS amount FROM posting_line WHERE invoice_id = ? GROUP BY 1",
            inv,
        )
    }


# ---- P-01: a wrong tax on the invoice ---------------------------------------
def test_too_little_tax_accepted_deducts_only_what_the_invoice_shows(fresh):
    t, inv = with_tax(fresh, 10)
    assert {x["kind"] for x in fresh.open_exceptions(inv)} == {"TAX_MISMATCH"}
    booked = accept(fresh, t, inv)
    assert booked["445660"] == D("118.00") and booked["401000"] == D("-1298.00") and "658000" not in booked


def test_too_much_tax_accepted_deducts_only_the_tax_by_rule(fresh):
    t, inv = with_tax(fresh, 30)
    booked = accept(fresh, t, inv)
    assert booked["445660"] == D("236.00") and booked["401000"] == D("-1534.00") and "658000" not in booked
    assert booked["606300"] == D("1298.00"), "the excess is cost"


def test_tax_charged_on_a_purchase_without_tax_is_not_deducted(fresh):
    t = scenarios.one(fresh, scenarios.start, "S02")  # reverse charge: the supplier must not charge VAT
    while fresh.next_action(t)["action"] != "invoice":
        scenarios.advance(fresh, t)
    scenarios.one(fresh, Engine.supplier_invoice, t, "INVOICE", 1, False, 19)
    inv = fresh.db.val("SELECT invoice_id FROM invoice WHERE txn_id = ?", t)
    assert {x["kind"] for x in fresh.open_exceptions(inv)} == {"TAX_MISMATCH"}
    booked = accept(fresh, t, inv)
    assert booked["401000"] == D("-21420.00") and booked["445660"] == D("3600.00") == -booked["445200"], "only the self-assessed tax"


def test_wrong_tax_refused_posts_nothing(fresh):
    t, inv = with_tax(fresh, 10)
    assert accept(fresh, t, inv, ok=False) == {} and fresh.row("invoice", "invoice_id", inv)["status"] == "REFUSED"


def test_a_posting_with_a_gap_is_not_rounded_away(fresh):
    t, inv = with_tax(fresh, None, lambda t: fresh.db.con.execute("UPDATE policy SET num_value = 0 WHERE policy_key = 'AUTO_POST_EUR'"))
    fresh.db.con.execute("UPDATE invoice_tax SET recoverable_amount = 236, charged_amount = 235.98 WHERE invoice_id = ?", [inv])
    who = fresh.people_for(fresh.next_action(t), "FR01", t)[0]
    with pytest.raises(Invalid, match="Only one cent"):
        scenarios.one(fresh, Engine.post, who, inv)
        fresh.book(dict(invoiceId=inv))


def test_no_posting_deducts_more_than_the_invoice_shows(full):
    assert not full.db.q("""SELECT t.invoice_id FROM invoice_tax t JOIN invoice i USING (invoice_id) WHERE treatment IN ('INPUT', 'SALES_TAX')
                            GROUP BY t.invoice_id, i.tax_charged HAVING abs(sum(recoverable_amount)) > abs(i.tax_charged)""")
    assert not full.db.q(
        "SELECT i.invoice_id FROM invoice i JOIN invoice_tax t USING (invoice_id) GROUP BY i.invoice_id, i.tax_charged HAVING sum(t.charged_amount) <> i.tax_charged"
    )
    assert not full.db.q("SELECT * FROM posting_line WHERE text = 'Rounding' AND amount > 0.01")


# ---- P-03, P-04: comparison per rate on summed bases -------------------------
def lines(*nets, rate=20, charged=None):
    ls = [dict(line_no=n, net_amount=D(x), tax_charged_rate=D(str(charged or rate))) for n, x in enumerate(nets, 1)]
    ts = [
        dict(
            line_no=l["line_no"],
            component="VAT",
            rate=D(rate),
            base_amount=l["net_amount"],
            tax_amount=tax.money(l["net_amount"] * rate / 100),
            treatment="INPUT",
            recoverable_pct=D(100),
            charged_amount=D(0),
            recoverable_amount=D(0),
        )
        for l in ls
    ]
    return ls, ts


def test_long_invoice_may_round_per_rate_or_per_line():
    ls, ts = lines(*["0.12"] * 300)  # per rate 7.20, per line 300 x 0.02 = 6.00
    assert tax.difference(ls, ts, D("7.20"), D("0.05")) is None and tax.difference(ls, ts, D("6.00"), D("0.05")) is None
    assert tax.difference(ls, ts, D("6.60"), D("0.05")) == D("7.20")
    for stated in (D("7.20"), D("6.00")):
        assert sum(t["recoverable_amount"] for t in tax.settle(ls, ts, stated, True)) == stated


def test_two_wrong_rates_with_the_right_total_are_noticed():
    a, ta = lines("100", rate=20, charged="5.5")
    b, tb = lines("100", rate=5, charged="19.5")
    b[0]["line_no"] = tb[0]["line_no"] = 2
    assert tax.difference(a + b, ta + tb, D("25.00"), D("0.05")) == D("25.00")


def test_tolerance_is_a_policy(fresh):
    fresh.db.con.execute("UPDATE policy SET num_value = 200 WHERE policy_key = 'TAX_TOL'")
    _, inv = with_tax(fresh, 10)
    assert not fresh.open_exceptions(inv)


def test_partial_deduction(fresh):
    t, inv = with_tax(fresh, None, lambda t: fresh.db.con.execute("UPDATE tax_rule SET recoverable_pct = 60 WHERE tax_code = 'FR-I20'"))
    scenarios.play(fresh, t)
    booked = dict(
        fresh.db.con.execute("SELECT group_acct, sum(amount) FROM posting_line WHERE invoice_id = ? GROUP BY 1", [inv]).fetchall()
    )
    assert booked["445660"] == D("141.60") and booked["606300"] == D("1274.40") and booked["401000"] == D("1416.00")


def test_wrong_tax_with_partial_deduction():
    ls, ts = lines("1180", charged=10)
    ts[0]["recoverable_pct"] = D(60)
    assert tax.settle(ls, ts, D("118.00"), False)[0]["recoverable_amount"] == D("70.80")


# ---- P-05, P-07: rules by place and day ---------------------------------------
@pytest.mark.parametrize(
    "region,day,codes",
    [
        ("QC", date(2026, 6, 1), {"CA-GST5": 5, "QC-QST": D("9.975")}),
        ("ON", date(2026, 6, 1), {"ON-HST13": 13}),
        ("NS", date(2025, 3, 31), {"NS-HST15": 15}),
        ("NS", date(2025, 4, 1), {"NS-HST14": 14}),
        ("BC", date(2026, 6, 1), {}),
    ],
)
def test_canadian_tax_follows_the_place(full, region, day, codes):
    assert expected(full, "CA01", dict(country="CA", region=region), ("CA", "QC"), "OFFICE", day) == codes


def test_a_place_abroad_needs_a_person(full):
    assert expected(full, "FR01", dict(country="DE", region=None), ("DE", None), "OFFICE") == {}


def test_most_specific_rule_wins_as_a_whole(fresh):
    assert set(expected(fresh, "CA01", QC, ("CA", "QC"), "OFFICE")) == {"CA-GST5", "QC-QST"}
    r = fresh.db.one("SELECT * FROM tax_rule WHERE place_region = 'QC' AND tax_category = 'STANDARD' AND component = 'GST' LIMIT 1")
    fresh.db.ins("tax_rule", **dict(r, rule_id="T-X", supplier_region="ON", tax_code="TEST", component="HST"))
    assert set(expected(fresh, "CA01", QC, ("CA", "ON"), "OFFICE")) == {"TEST"}, "never mixed with the wider rule"


def test_a_new_rate_applies_from_its_first_day(fresh):
    """Germany lowered the rate from 19 to 16 percent for half a year in 2020. Both periods stay in the table."""
    db, end = fresh.db, date(2026, 6, 30)
    old = db.one("SELECT * FROM tax_rule WHERE place_country = 'DE' AND supplier_from = 'DE' AND tax_category = 'STANDARD'")
    db.upd("tax_rule", dict(rule_id=old["rule_id"]), valid_to=end)
    db.ins("tax_rule", **dict(old, rule_id="TR-NEW", rate=D(16), valid_from=end + timedelta(days=1), valid_to=None))
    ent, supplier = db.one("SELECT * FROM ent WHERE ent_code = 'DE01'"), dict(country="DE", state_province=None)
    for day, rate in ((end, 19), (end + timedelta(days=1), 16)):
        got = tax.rules_for(db, ent, dict(country="DE", region=None), supplier, dict(supply_type="GOODS", tax_category="STANDARD"), day)
        assert [r["rate"] for r in got] == [rate]


def test_rules_never_tie(full):
    """One key, one set: no overlapping periods for a component, in the tax table and in the account table."""
    keys = "place_country, place_region, supplier_from, supplier_region, supply_type, tax_category, component"
    assert not full.db.q(
        f"SELECT * FROM tax_rule a JOIN tax_rule b USING ({keys}) WHERE a.rule_id < b.rule_id AND a.valid_from <= coalesce(b.valid_to, DATE '9999-12-31') AND b.valid_from <= coalesce(a.valid_to, DATE '9999-12-31')"
    )
    fields = ("ent_code", "line_kind", "tax_code", "treatment", "payment_type")
    codes = {(r["tax_code"], r["treatment"]) for r in full.db.q("SELECT DISTINCT tax_code, treatment FROM tax_rule")} | {
        ("TX-825", "USE_TAX")
    }
    for ent, kind, pay, (code, treatment), purpose in product(
        [x[0] for x in seed.ENTS],
        ("ASSET", "EXPENSE"),
        ("STANDARD", "RECURRING", "DIRECT_DEBIT", "CARD"),
        codes,
        ("ADVANCE", "LOW_VALUE", "PREPAID", "ROUNDING", "TAX_RECOVERABLE", "TAX_DUE", "PAYABLE"),
    ):
        case = dict(ent_code=ent, line_kind=kind, tax_code=code, treatment=treatment, payment_type=pay)
        fits = [
            sum(r[k] != "*" for k in fields)
            for r in full.db.q("SELECT * FROM posting_rule WHERE purpose = ?", purpose)
            if all(r[k] in ("*", case[k]) for k in fields)
        ]
        assert fits.count(max(fits)) == 1, (purpose, case)
        full.account(purpose, **{("ent" if k == "ent_code" else k): v for k, v in case.items()})


def test_choice_of_a_person_must_be_valid_on_the_day(fresh):
    t = scenarios.one(
        fresh, scenarios.start, next(c for c, s in scenarios.SCENARIOS.items() if s["expect"].get("exceptions") == ["TAX_REVIEW"])
    )
    scenarios.play(fresh, t, "resolve")
    n = fresh.next_action(t)
    rule = fresh.db.val("SELECT rule_id FROM tax_rule WHERE tax_code = 'ES-RC21' LIMIT 1")
    fresh.db.con.execute("UPDATE tax_rule SET valid_from = DATE '2030-01-01' WHERE rule_id = ?", [rule])
    with pytest.raises(Invalid, match="does not apply on"):
        fresh.resolve(fresh.people_for(n, "ES01", t)[0], n["doc"], True, "x", rule)


# ---- P-05: the day that counts ----------------------------------------------
TAX_POINT = dict(
    UBL=("<cbc:DocumentCurrencyCode>", "<cbc:TaxPointDate>2026-11-03</cbc:TaxPointDate><cbc:DocumentCurrencyCode>"),
    CII=(
        "<ram:ApplicableTradeTax>",
        '<ram:ApplicableTradeTax><ram:TaxPointDate><udt:DateString format="102">20261103</udt:DateString></ram:TaxPointDate>',
    ),
)
DELIVERY = dict(
    UBL=r"<cac:Delivery>.*?</cac:Delivery>", CII=r"<ram:ActualDeliverySupplyChainEvent>.*?</ram:ActualDeliverySupplyChainEvent>"
)


@pytest.mark.parametrize("fmt", ["UBL", "CII"])
def test_day_of_the_tax_rates(fmt):
    """As stated (BT-7), else the delivery (BT-72). Without both the engine takes the end of the period, else the invoice date."""
    raw = einvoice.write(
        dict(
            number="1",
            issue_date=date(2026, 11, 5),
            currency="EUR",
            supplier_name="S",
            supplier_tax_id="FR1",
            ent_code="FR01",
            buyer_name="B",
            buyer_tax_id="FR2",
            doc_type="INVOICE",
            ibans=[],
            net=D(10),
            tax=D(2),
            lines=[dict(description="x", qty=D(1), unit_price=D(10), net=D(10), rate=D(20))],
        ),
        fmt,
    ).decode()
    assert einvoice.read(raw.encode())["tax_point"] == date(2026, 11, 5)
    assert TAX_POINT[fmt][0] in raw and einvoice.read(raw.replace(*TAX_POINT[fmt]).encode())["tax_point"] == date(2026, 11, 3)
    none, n = re.subn(DELIVERY[fmt], "", raw, flags=re.S)
    assert n == 1 and einvoice.read(none.encode())["tax_point"] is None


@pytest.mark.parametrize("period,day", [((date(2026, 10, 1), date(2026, 10, 31)), date(2026, 10, 31)), (None, None)])
def test_day_without_delivery_date(fresh, period, day):
    _, doc = waiting(fresh)
    raw = re.sub(DELIVERY["UBL"], "", einvoice.write(dict(doc, period=period)).decode(), flags=re.S)
    i, _ = arrive(fresh, raw.encode())
    assert i["tax_point"] == (day or i["issue_date"])


def test_exchange_rate_of_the_day(fresh):
    fresh.db.con.execute("DELETE FROM fx_rate WHERE currency = 'USD'")
    for day, rate in ((date(2026, 1, 1), "0.80"), (date(2026, 6, 1), "0.90")):
        fresh.db.ins("fx_rate", currency="USD", rate_date=day, eur_per_unit=D(rate))
    assert fresh.eur(D(100), "USD", date(2026, 5, 31)) == D("80.00") and fresh.eur(D(100), "USD", date(2026, 6, 1)) == D("90.00")
    with pytest.raises(Invalid, match="No exchange rate"):
        fresh.eur(D(100), "USD", date(2025, 12, 31))


# ---- delivery address ----------------------------------------------------------
def test_delivery_address_decides_and_reaches_the_supplier(fresh):
    need = scenarios.need_of(fresh, scenarios.SCENARIOS["S12"]["need"])
    goods = dict(need["lines"][0], category_code="OFFICE", description="Printed banners", qty=10, unit_price=40)
    t = scenarios.one(fresh, Engine.submit, "emilie", dict(need, site_id="CA-TOR", lines=[*need["lines"], goods]), "S12")
    scenarios.play(fresh, t)
    codes = {
        (r["line_no"], r["tax_code"])
        for r in fresh.db.q("SELECT x.* FROM invoice_tax x JOIN invoice USING (invoice_id) WHERE txn_id = ?", t)
    }
    assert codes == {(1, "CA-GST5"), (1, "QC-QST"), (2, "ON-HST13")}, "the service stays at the seat of the entity"
    assert fresh.db.val(
        "SELECT sum(amount) FROM posting_line JOIN invoice USING (invoice_id) WHERE txn_id = ? AND local_acct = '1330'", t
    ) == D("52.00")
    assert "Toronto" in " ".join(
        r["payload"] for r in fresh.db.q("SELECT payload FROM outbound_message WHERE txn_id = ? AND target NOT IN ('PSFT', 'KYRIBA')", t)
    )


def test_address_of_another_entity_is_refused(fresh):
    s = scenarios.SCENARIOS["S01"]
    with pytest.raises(Invalid, match="Choose a delivery address of FR01"):
        fresh.submit(s["who"], dict(scenarios.need_of(fresh, s["need"]), site_id="CA-TOR"), "S01")
