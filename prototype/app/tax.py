"""Tax determination per invoice line from the dated tax_rule table."""
from decimal import ROUND_HALF_UP, Decimal

EU = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())
SELF_ASSESSED = {"REVERSE_CHARGE", "ACQUISITION", "IMPORT", "USE_TAX"}


def money(x) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def origin(ent, supplier):
    if ent["country"] == supplier["country"]:
        return "DOMESTIC"
    return "EU" if ent["country"] in EU and supplier["country"] in EU else "NON_EU"


def rules_for(db, ent, supplier, category, on_date):
    """All components of the matching rule set; empty when no rule exists (then a person decides)."""
    rows = db.q("""SELECT * FROM tax_rule WHERE country = ? AND origin = ? AND supply_type IN (?, 'ANY') AND tax_category = ?
                   AND (state_province IS NULL OR state_province = ?) AND valid_from <= ? AND (valid_to IS NULL OR valid_to >= ?)
                   ORDER BY component""",
                ent["country"], origin(ent, supplier), category["supply_type"], category["tax_category"], ent["state_province"], on_date, on_date)
    exact = [r for r in rows if r["supply_type"] != "ANY"]
    return exact or rows


def compute(rules, net, supplier):
    out = []
    for r in rules:
        treatment = r["treatment"]
        if treatment == "SALES_TAX" and not supplier["charges_us_tax"]:
            treatment = "USE_TAX"  # the buyer owes the tax when the supplier did not collect it
        tax = money(net * r["rate"] / 100)
        out.append(dict(component=r["component"], tax_code=r["tax_code"], treatment=treatment, rate=r["rate"], base_amount=net,
                        tax_amount=tax, recoverable_amount=money(tax * r["recoverable_pct"] / 100), legal_ref=r["legal_ref"]))
    return out


def charged(taxes):
    """Tax the supplier is expected to show on the invoice."""
    return sum((t["tax_amount"] for t in taxes if t["treatment"] not in SELF_ASSESSED), Decimal(0))
