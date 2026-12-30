"""Calculate the purchase from a SaaS provider with the same rules as docs/13, and write docs/14.

Inputs:  docs/parts/14-inputs.csv, and docs/parts/13-inputs.csv for everything both cases share
Text:    docs/parts/14-business-case-buy-alternative.md with {{names}} for values and tables
Run:     python tools/buy_case.py            write the document
         python tools/buy_case.py --check    fail if it does not match the inputs
         python tools/buy_case.py --set sub_ivalua=700000 --set fte_dev=4    print the totals with other values
"""

import csv
import sys
from decimal import Decimal

import business_case as bc
from business_case import CASES, YEARS, D, Values, k, m2, table

PROVIDERS = {"ivalua": "Ivalua", "zycus": "Zycus", "zip": "Zip", "basware": "Basware"}
NAME, INPUTS = "14-business-case-buy-alternative.md", "14-inputs.csv"
SHARED = "select secure sso hrtb kyriba generix tax_adv evidence test".split()
OWN = "psft tax gaps".split()  # different for each provider
ZERO = Decimal(0)

with (bc.DOCS / "parts" / INPUTS).open(encoding="utf-8", newline="") as f:
    ROWS = list(csv.DictReader(f))
UNIT = {r["key"]: r["unit"] for r in ROWS}
LABEL = {r["key"]: r["item"] for r in ROWS}


def values(case: str = "base", **changes: object) -> Values:
    """Inputs of both documents."""
    own = {r["key"]: D(r[case]) for r in ROWS}
    v = bc.values(case, **{key: x for key, x in changes.items() if key not in own})
    return v | own | {key: D(x) for key, x in changes.items() if key in own}


def euro(v: Values, key: str) -> Decimal:
    """Amount of an input in EUR."""
    currency = UNIT[key][:3]
    return v[key] if currency == "EUR" else v[key] / v[currency.lower()]


def packages(p: str) -> list[str]:
    return [f"b_{x}" for x in SHARED] + [f"b_{x}_{p}" for x in OWN]


def work(v: Values, p: str) -> tuple[Decimal, Decimal]:
    """Days and EUR of the work at COMP, with the same shares for management and architecture as own software."""
    keys = packages(p)
    days = sum((v[x] for x in keys), ZERO)
    cost = sum((v[x] * bc.rate(v, UNIT[x].removeprefix("days ")) for x in keys), ZERO)
    cost += days * (v["sw_pm"] * bc.rate(v, "pm") + v["sw_arch"] * bc.rate(v, "architect"))
    return days * (1 + v["sw_pm"] + v["sw_arch"]), cost


def staff(v: Values, p: str) -> list[tuple[str, Decimal, Decimal]]:
    """Name, full-time posts, EUR per year. Administrators earn what developers earn."""
    same = [x for x in bc.staff(v, "cloud") if x[0] not in ("Platform team", "Developers")]
    n = v[f"fte_admin_{p}"]
    return [("Administrators", n, n * v["s_dev"] * v["onco"]), *same]


def model(v: Values, p: str) -> dict[str, list[Decimal]]:
    """EUR per cost type for the years 0 to 5."""
    reserve = 1 + v["contingency"]
    fee, impl = euro(v, f"sub_{p}"), euro(v, f"impl_{p}")
    ro = bc.rollout(v)[1] * reserve
    once = (v["legal"] + v["legal_buy"]) * reserve
    out = {
        "Build: subscription in year 0": [fee * v["first_year"]] + [ZERO] * 5,
        "Build: implementation by the provider": [impl * reserve] + [ZERO] * 5,
        "Build: work at COMP": [work(v, p)[1] * reserve] + [ZERO] * 5,
        "Build: rollout, legal": [ro * v["rollout_y0"] + once, ro * (1 - v["rollout_y0"])] + [ZERO] * 4,
        "Run: subscription": [ZERO] + [fee * (1 + v["sub_increase"]) ** y for y in range(5)],
        "Run: changes by the provider": [ZERO] + [impl * v["change_share"]] * 5,
        "Run: team at COMP": [ZERO] + [sum((x[2] for x in staff(v, p)), ZERO)] * 5,
        "Run: archive, timestamps": [ZERO] + [v["archive"] + v["tsa"]] * 5,
    }
    return {key: [x * (1 + v["inflation"]) ** y for y, x in enumerate(r)] for key, r in out.items()}


def summary(v: Values, x: str) -> dict[str, Decimal]:
    """Totals of a provider or of one of the two variants of docs/13."""
    if x in bc.VARIANTS:
        return bc.summary(v, x)
    m = model(v, x)
    build = sum((sum(r) for key, r in m.items() if key.startswith("Build")), ZERO)
    run = sum((sum(r) for key, r in m.items() if key.startswith("Run")), ZERO)
    npv = sum((a / (1 + v["discount"]) ** y for r in m.values() for y, a in enumerate(r)), ZERO)
    return dict(build=build, run=run / 5, total=build + run, npv=npv)


def break_even_fee(v: Values, p: str) -> Decimal:
    """Yearly fee in EUR at which the provider costs the same as own software in the cloud."""
    gap = summary(v, p)["total"] - summary(v, "cloud")["total"]
    m = model(v, p)
    per_euro = sum(m["Build: subscription in year 0"] + m["Run: subscription"]) / euro(v, f"sub_{p}")
    return euro(v, f"sub_{p}") - gap / per_euro


def break_even_software(v: Values, p: str) -> Decimal:
    """Share by which the software days of docs/13 may grow until own software in the cloud costs the same."""
    gap = summary(v, p)["total"] - summary(v, "cloud")["total"]
    return gap / (bc.software(v)[1] * (1 + v["contingency"]))


SENSITIVITY: list[tuple[str, dict[str, object]]] = [
    ("Base", {}),
    ("Fees of the providers 25 % lower", {"_fee": D("0.75")}),
    ("Fees of the providers 25 % higher", {"_fee": D("1.25")}),
    ("Zip charges USD 45 per user and year instead of a flat fee", {"sub_zip": 675_000}),
    ("Ivalua at the market median of USD 680,000 per year", {"sub_ivalua": 680_000}),
    ("Fees rise only with inflation", {"sub_increase": 0}),
    ("Fees rise 5 % above inflation", {"sub_increase": D("0.05")}),
    ("Implementation and yearly changes by the provider twice as expensive", {"_impl": 2}),
    ("Rollout with a provider 30 % cheaper", {"_rollout": D("0.7")}),
    ("One administrator more at COMP", {"_admin": 1}),
    ("Own software takes 30 % more days", {"_software": D("1.3")}),
    ("Own software takes twice the days", {"_software": 2}),
    ("One developer more for own software", {"fte_dev": 4}),
    ("Euro 10 % weaker against the US dollar", {"usd": D("1.0662") * D("0.9")}),
    ("Prices and salaries rise 3 % per year", {"inflation": D("0.03")}),
]


def changed(case: str, changes: dict[str, object], x: str) -> Values:
    """Inputs after a change. The rollout is shared, so its reduction applies to providers only."""
    own = {r["key"] for r in ROWS} | {"_fee", "_impl", "_rollout", "_admin"}
    v = values(case) | bc.changed(case, {key: a for key, a in changes.items() if key not in own})
    for key, a in changes.items():
        if key in ("_fee", "_impl"):
            v.update({y: v[y] * D(a) for y in v if y.startswith("sub_" if key == "_fee" else "impl_") and y != "sub_increase"})
        elif key == "_admin":
            v.update({y: v[y] + D(a) for y in v if y.startswith("fte_admin_")})
        elif key == "_rollout" and x not in bc.VARIANTS:
            v.update({y: v[y] * D(a) for y in ("days_large", "days_small", "days_training", "days_wave")})
        elif key in own and not key.startswith("_"):
            v[key] = D(a)
    return v


def build() -> dict[str, str]:
    """Everything that the text may use as {{name}}."""
    b = {c: values(c) for c in CASES}
    v = b["base"]
    all_ = [*bc.VARIANTS, *PROVIDERS]
    names = {"cloud": "Make, cloud", "onprem": "Make, on premises"} | {p: f"Buy, {n}" for p, n in PROVIDERS.items()}
    res = {(c, x): summary(b[c], x) for c in CASES for x in all_}
    base = {x: res["base", x] for x in all_}
    t: dict[str, str] = {}
    for (c, x), r in res.items():
        t.update({f"{x}_{key}_{c}": m2(a) for key, a in r.items()})
    for x in all_:
        gap = base[x]["total"] - base["cloud"]["total"]
        t[f"{x}_gap"] = m2(gap) if x == "ivalua" else f"{'+' if gap > 0 else ''}{m2(gap)}"
        t[f"{x}_gap_percent"] = f"{(base[x]['total'] / base['cloud']['total'] - 1) * 100:.0f}"

    span = lambda x, key: f"{m2(base[x][key])} ({m2(res['low', x][key])} to {m2(res['high', x][key])})"  # noqa: E731
    t["result"] = table(
        ["EUR million", "Build, once", "Running per year", "Build and five years", "Discounted at 8 %", "Per invoice, EUR"],
        [
            [f"**{names[x]}**", m2(base[x]["build"]), m2(base[x]["run"]), span(x, "total"), m2(base[x]["npv"]), f"{base[x]['total'] / 5 / v['invoices']:.2f}"]
            for x in all_
        ],
    )  # fmt: skip

    for p in PROVIDERS:
        m = model(v, p)
        sums = [sum((r[y] for r in m.values()), ZERO) for y in YEARS]
        rows = [[key, *(k(a) for a in r), k(sum(r, ZERO))] for key, r in m.items()]
        rows.append(["**Total**", *(f"**{k(a)}**" for a in sums), f"**{k(sum(sums, ZERO))}**"])
        t[f"years_{p}"] = table(["EUR thousand", "Year 0", *(f"Year {y}" for y in YEARS if y), "Total"], rows)

    groups = {
        "Software and platform of COMP, or implementation and work at COMP": ("Build: software", "Build: platform", "Build: hardware", "Build: infrastructure before year 1", "Build: implementation by the provider", "Build: work at COMP"),
        "Rollout, legal advice": ("Build: rollout, legal, first penetration test", "Build: rollout, legal"),
        "Infrastructure, or subscription with changes": ("Run: infrastructure, subscriptions, support of suppliers", "Build: subscription in year 0", "Run: subscription", "Run: changes by the provider"),
        "Own team": ("Run: platform team and on-call duty", "Run: application team and support", "Run: team at COMP"),
        "Penetration test, archive, timestamps": ("Run: penetration test, timestamps", "Run: archive, timestamps"),
    }  # fmt: skip
    models = {x: bc.model(v, x) if x in bc.VARIANTS else model(v, x) for x in all_}
    rows = [[g, *(k(sum((sum(models[x].get(key, []), ZERO) for key in keys), ZERO)) for x in all_)] for g, keys in groups.items()]
    rows.append(["**Total**", *(f"**{k(base[x]['total'])}**" for x in all_)])
    t["blocks"] = table(["EUR thousand, build and five years", *(names[x] for x in all_)], rows)

    money = lambda key, c: f"{UNIT[key][:3]} {b[c][key]:,.0f}"  # noqa: E731
    t["fees"] = table(
        ["Provider", "Low", "Base", "High", "Base in EUR"],
        [[n, *(money(f"sub_{p}", c) for c in CASES), f"**{euro(v, f'sub_{p}'):,.0f}**"] for p, n in PROVIDERS.items()],
    )
    t["implementation"] = table(
        ["Provider", "Low", "Base", "High", "Base in EUR"],
        [[n, *(money(f"impl_{p}", c) for c in CASES), f"**{euro(v, f'impl_{p}'):,.0f}**"] for p, n in PROVIDERS.items()],
    )
    pairs = {"select": "", "secure": "", "sso": "sw_sso", "hrtb": "sw_hrtb", "kyriba": "sw_kyriba", "generix": "sw_generix", "tax_adv": "sw_tax_adv", "evidence": "sw_evidence", "test": "sw_test"}  # fmt: skip
    rows = [[LABEL[f"b_{x}"], f"{v[y]}" if y else "–", *[f"{v[f'b_{x}']}"] * 4] for x, y in pairs.items()]
    for x, name, y in (("psft", "Interface PSFT", "sw_psft"), ("tax", "Tax rules: setting up and test cases", "sw_tax_dev"), ("gaps", "Functional gaps", "sw_gaps")):  # fmt: skip
        rows.append([name, f"{v[y]}", *(f"{v[f'b_{x}_{p}']}" for p in PROVIDERS)])
    rest = sum((v[f"sw_{x}"] for x in ("rules", "front", "ocr", "flow")), ZERO)
    rows.append(["Business rules, web pages, reading of invoices, Flowable", f"{rest}", *["in the service"] * 4])
    share = v["sw_pm"] + v["sw_arch"]
    plain = [bc.software(v)[0], *(work(v, p)[0] for p in PROVIDERS)]
    rows.append(["Project management and architecture, 25 %", *(f"{x / (1 + share) * share:,.0f}" for x in plain)])
    rows.append(["**Total days**", *(f"**{x:,.0f}**" for x in plain)])
    rows.append(["**EUR thousand before reserve**", f"**{k(bc.software(v)[1])}**", *(f"**{k(work(v, p)[1])}**" for p in PROVIDERS)])
    t["work"] = table(["Days, base", "Make", *PROVIDERS.values()], rows)

    make = {x[0]: x for x in bc.staff(v, "cloud")}
    teams = {p: {x[0]: x for x in staff(v, p)} for p in PROVIDERS}
    keys = ["Platform team", "Developers", "Administrators", *(x for x in make if x not in ("Platform team", "Developers"))]
    rows = [[x, *(f"{d[x][1]}" if x in d else "–" for d in (make, *teams.values()))] for x in keys]
    rows.append(["**Posts**", *(f"**{sum((x[1] for x in d.values()), ZERO)}**" for d in (make, *teams.values()))])
    call = 52 * v["oncall"]
    cost = [sum((x[2] for x in d.values()), ZERO) for d in (make, *teams.values())]
    rows.append(["**EUR thousand per year**", *(f"**{k(x + (call if i == 0 else ZERO))}**" for i, x in enumerate(cost))])
    t["staff"] = table(["Team", "Make, cloud", *PROVIDERS.values()], rows)

    rows = []
    for name, ch in SENSITIVITY:
        w = {x: summary(changed("base", ch, x), x)["total"] for x in all_}
        best = min(w, key=lambda x: w[x])
        rows.append([name, *(f"**{m2(a)}**" if x == best else m2(a) for x, a in w.items())])
    t["sensitivity"] = table(["Change", *(names[x] for x in all_)], rows)

    rows = []
    for p, n in PROVIDERS.items():
        limit, fee = break_even_fee(v, p), euro(v, f"sub_{p}")
        t[f"{p}_limit_k"], t[f"{p}_limit_percent"] = k(limit), f"{(limit / fee - 1) * 100:.0f}"
        t[f"{p}_software_percent"] = f"{break_even_software(v, p) * 100:.0f}"
        rows.append([n, k(fee), k(limit), f"{(limit / fee - 1) * 100:+.0f} %", f"{break_even_software(v, p) * 100:+.0f} %"])
    t["break_even"] = table(["Provider", "Fee in the base case, EUR thousand per year", "Fee at which buying costs the same as the cloud", "Change needed", "Or: more days for own software"], rows)  # fmt: skip

    own = bc.build()
    t.update(own_software_days=own["software_days"], train_hours=own["train_hours"], train_cost=own["train_cost"], make_software_k=own["software_net_k"])  # fmt: skip
    t["reserve_software_k"] = k(bc.software(v)[1] * (1 + v["contingency"]))
    posts = [sum((x[1] for x in rows), ZERO) for rows in (bc.staff(v, "cloud"), staff(v, "basware"))]
    t.update(
        posts_saved=f"{posts[0] - posts[1]:.0f}",
        b_select=f"{v['b_select']}",
        select_k=k(v["b_select"] * bc.rate(v, "pm")),
        change_percent=f"{v['change_share'] * 100:.0f}",
        first_year_percent=f"{v['first_year'] * 100:.0f}",
        increase_percent=f"{v['sub_increase'] * 100:.0f}",
    )
    t["inputs"] = bc.inputs(ROWS)
    return t


def main() -> None:
    args = sys.argv[1:]
    if "--set" in args:
        changes = dict(x.split("=", 1) for a, x in zip(args, args[1:], strict=False) if a == "--set")
        v = values("base", **changes)
        for x in (*bc.VARIANTS, *PROVIDERS):
            print(f"{x:<8}" + "  ".join(f"{key} {m2(a)}" for key, a in summary(v, x).items() if key != "setup") + "  (EUR million)")
        return
    target, text = bc.DOCS / NAME, bc.fill(NAME, build(), INPUTS)
    if "--check" not in args:
        target.write_text(text, encoding="utf-8")
    elif not target.exists() or target.read_text(encoding="utf-8") != text:
        raise SystemExit(f"{NAME} is out of date. Run: python tools/buy_case.py")


if __name__ == "__main__":
    main()
