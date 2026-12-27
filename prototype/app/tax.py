"""Tax per invoice line, from the dated table tax_rule.

The key of a rule is the place: where the supply takes place, where the supplier is, goods or service, and what is bought.
The most specific key wins as a whole. Its rows, one per tax component, are never mixed with those of a wider key.
"""

from decimal import ROUND_HALF_UP, Decimal

EU = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())
SELF_ASSESSED = {"REVERSE_CHARGE", "ACQUISITION", "IMPORT", "USE_TAX"}
KEY = ("place_region", "supplier_from", "supplier_region", "supply_type")  # from the most to the least important
D0, ANY = Decimal(0), "*"


def money(x) -> Decimal:
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def group(place, supplier):
    """Foreign suppliers without a rule for their own country: from another EU member state, or from elsewhere."""
    if place["country"] == supplier["country"]:
        return ANY
    return "EU" if place["country"] in EU and supplier["country"] in EU else "OTHER"


def rules_for(db, ent, place, supplier, category, day):
    """The rows of the most specific rule, one per component. Empty when there is none: then a person decides.

    Tax of a country in which the entity is not registered cannot be deducted there, so a foreign place has no rule either."""
    if place["country"] != ent["country"]:
        return []
    fits = dict(
        place_region=[place["region"]],
        supplier_from=[supplier["country"], group(place, supplier)],
        supplier_region=[supplier["state_province"]],
        supply_type=[category["supply_type"]],
    )
    rows = [
        r
        for r in db.q(
            "SELECT * FROM tax_rule WHERE place_country = ? AND tax_category = ? AND valid_from <= ? AND (valid_to IS NULL OR valid_to >= ?) ORDER BY component, rule_id",
            place["country"],
            category["tax_category"],
            day,
            day,
        )
        if all(r[k] == ANY or r[k] in fits[k] for k in KEY)
    ]

    def rank(r):
        return tuple(0 if r[k] == ANY else len(fits[k]) - fits[k].index(r[k]) for k in KEY)

    best = max(map(rank, rows), default=None)
    return [r for r in rows if rank(r) == best]


def compute(rules, net, supplier):
    """The tax the rules expect for one line."""
    out = []
    for r in rules:
        treatment = r["treatment"]
        if treatment == "SALES_TAX" and not supplier["charges_us_tax"]:
            treatment = "USE_TAX"  # the buyer owes the tax when the supplier did not collect it
        tax = money(net * r["rate"] / 100)
        out.append(
            dict(
                component=r["component"],
                tax_code=r["tax_code"],
                treatment=treatment,
                rate=r["rate"],
                base_amount=net,
                tax_amount=tax,
                charged_amount=D0,
                recoverable_amount=money(tax * r["recoverable_pct"] / 100),
                recoverable_pct=r["recoverable_pct"],
                legal_ref=r["legal_ref"],
            )
        )
    return out


def by_supplier(taxes):
    """The rows the supplier has to show on the invoice."""
    return [t for t in taxes if t["treatment"] not in SELF_ASSESSED]


def charged(taxes):
    """Expected tax on the invoice, calculated per rate on the summed bases."""
    base = {}
    for t in by_supplier(taxes):
        k = (t["component"], t["rate"])
        base[k] = base.get(k, D0) + t["base_amount"]
    return sum((money(b * rate / 100) for (_, rate), b in base.items()), D0)


def difference(lines, taxes, stated, tolerance):
    """None when the invoice shows the tax the rules expect, else the expected amount.

    A supplier may round per rate or per line. Both are right. Lines with the same expected rate are compared on their own,
    so that two wrong rates which happen to give the right total are noticed."""
    expected, per_line, groups = charged(taxes), sum((t["tax_amount"] for t in by_supplier(taxes)), D0), {}
    for l in lines:
        rate = sum((t["rate"] for t in by_supplier(taxes) if t["line_no"] == l["line_no"]), D0)
        g = groups.setdefault(rate, [D0, D0])
        g[0] += l["net_amount"] * rate / 100
        g[1] += l["net_amount"] * l["tax_charged_rate"] / 100
    ok = min(abs(expected - stated), abs(per_line - stated)) <= tolerance and all(abs(a - b) <= tolerance for a, b in groups.values())
    return None if ok else expected


def spread(total, weights):
    """Splits an amount in cents by weight. The parts always add up to the total."""
    whole, out, seen, given = sum(weights), [], D0, D0
    for w in weights:
        seen += w
        part = money(total * seen / whole) - given
        given += part
        out.append(part)
    return out


def settle(lines, taxes, stated, trusted):
    """Puts the tax shown on the invoice next to the tax by rule and sets what may be deducted. Never more than the invoice shows.

    trusted: the invoice agrees with the rules, only cents differ. Otherwise at most the tax by rule is deducted, and tax charged above it becomes cost."""
    line = {l["line_no"]: l for l in lines}

    def weight(how):
        return [how(t, line[t["line_no"]], [x for x in taxes if x["line_no"] == t["line_no"]]) for t in taxes]

    def by_invoice(t, l, same):  # the rate printed on the line, split between the components of the line as in the rule
        rates = sum((x["rate"] for x in same), D0)
        return l["net_amount"] * l["tax_charged_rate"] * (t["rate"] / rates if rates else Decimal(1) / len(same))

    ways = (lambda t, l, same: t["tax_amount"] if t["treatment"] not in SELF_ASSESSED else D0,) if trusted else ()
    ways += (by_invoice, lambda t, l, same: abs(l["net_amount"]) / len(same), lambda t, l, same: Decimal(1))
    parts = spread(stated, next(w for w in map(weight, ways) if sum(w)))
    for t, part in zip(taxes, parts):
        t["charged_amount"] = part
        if t["treatment"] in SELF_ASSESSED:
            continue
        cap = part if trusted else D0 if part * t["tax_amount"] <= 0 else min(part, t["tax_amount"], key=abs)
        t["recoverable_amount"] = money(cap * t["recoverable_pct"] / 100)
    return taxes
