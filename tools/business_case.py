"""Calculate the sizing and the business case, and write docs/12 and docs/13.

Inputs:  docs/parts/13-inputs.csv (every value with low, base, high and its source)
Texts:   docs/parts/12-it-setup.md, docs/parts/13-business-case.md with {{names}} for values and tables
Run:     python tools/business_case.py            write both documents
         python tools/business_case.py --check    fail if they do not match the inputs
         python tools/business_case.py --set users=20000 --set usd=0.96    print the totals with other values
"""

import csv
import re
import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
CASES = ("low", "base", "high")
VARIANTS = ("cloud", "onprem")
NAMES = {"cloud": "Cloud", "onprem": "On premises"}
YEARS = range(6)  # year 0 is the build up to the end of the pilot, years 1 to 5 are operation
SOFTWARE = "rules sso hrtb psft kyriba generix tax_dev tax_adv front gaps evidence ocr flow test".split()
PLATFORM = "concept base k8s db backup monitor keys pipeline dr harden".split()
Values = dict[str, Decimal]
UNITS = {
    "days team": "days, lead and developers",
    "days erp": "days, consultant",
    "days tax": "days, tax adviser",
    "days test_lead": "days, tester and lead",
    "days architect": "days, architect",
    "days devops": "days, platform engineer",
    "days security": "days, security specialist",
}


def D(x: object) -> Decimal:
    return Decimal(str(x))


def read() -> list[dict[str, str]]:
    with (DOCS / "parts" / "13-inputs.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


ROWS = read()
ROLE = {r["key"]: r["unit"].removeprefix("days ") for r in ROWS if r["unit"].startswith("days ")}


def values(case: str = "base", **changes: object) -> Values:
    v = {r["key"]: D(r[case]) for r in ROWS}
    unknown = set(changes) - set(v)
    if unknown:
        raise SystemExit(f"Unknown input: {', '.join(sorted(unknown))}")
    v.update({k: D(x) for k, x in changes.items()})
    return v


def rate(v: Values, role: str) -> Decimal:
    """Day rate of a role. A team is a mix of technical lead and developers."""
    team = v["mix_lead"] * v["r_lead"] + (1 - v["mix_lead"]) * v["r_dev"]
    mixed = {"team": team, "test_lead": (v["r_test"] + v["r_lead"]) / 2}
    return (mixed[role] if role in mixed else v[f"r_{role}"]) * v["rate_factor"]


def sizing(v: Values) -> Values:
    calls = v["peak_users"] / v["seconds_per_action"] * v["calls_per_action"]
    burst = calls * v["burst"]
    cpu = burst * v["cpu_ms"] / 1000
    planned = cpu / v["utilisation"]
    days = Decimal(22)
    calls_month = calls * 3600 * v["peak_hours_day"] * days
    return dict(
        calls=calls,
        burst_calls=burst,
        cpu=cpu,
        planned=planned,
        pods=(planned / v["pod_cpu"]).to_integral_value(ROUND_CEILING),
        calls_month=calls_month,
        out_gb=calls_month * v["kb_per_call"] / 1_000_000,
        events=v["peak_users"] / v["seconds_per_action"] * v["write_share"] * v["entries_per_write"],
        log_gb=v["log_entries"] * v["log_bytes"] / 1_000_000_000,
        docs_5y=v["doc_gb_year"] * 5,
        requesters=v["users"] - v["managers"] - v["procurement"] - v["accounting"],
    )


Line = tuple[str, str, Decimal]


def cloud_lines(v: Values) -> tuple[list[Line], list[Line]]:
    """USD per month for production and for test with development: name, calculation, amount."""
    h, s = v["c_hours"], sizing(v)
    peak_nodes = v["c_nodes"] + v["c_nodes_peak"]
    vcpu = 8 * (v["c_nodes"] + v["c_nodes_peak"] * v["c_peak_h"] / h)
    million = s["calls_month"] / 1_000_000
    n = lambda x, p=0: f"{x:,.{p}f}"  # noqa: E731
    prod = [
        ("Servers always on", f"{v['c_nodes']} × {v['aws_node_r']} × {h} h", v["c_nodes"] * v["aws_node_r"] * h),
        (
            "Servers at peak times",
            f"{v['c_nodes_peak']} × {v['aws_node_od']} × {v['c_peak_h']} h",
            v["c_nodes_peak"] * v["aws_node_od"] * v["c_peak_h"],
        ),
        ("Disks of the servers", f"{peak_nodes} × {v['c_disk']} GB × {v['aws_ebs']}", peak_nodes * v["c_disk"] * v["aws_ebs"]),
        ("Kubernetes control plane", f"{v['aws_eks']} × {h} h", v["aws_eks"] * h),
        ("PostgreSQL in two zones", f"{v['aws_db_r']} × {h} h", v["aws_db_r"] * h),
        ("Database storage", f"{v['c_db_gb']} GB × {v['aws_dbs_2']}", v["c_db_gb"] * v["aws_dbs_2"]),
        ("Database backups, three copies", f"3 × {v['c_dbb_gb']} GB × {v['aws_dbb']}", 3 * v["c_dbb_gb"] * v["aws_dbb"]),
        (
            "Documents: Paris, locked copy in Frankfurt, Canadian share in Montréal",
            f"{v['c_doc_gb']} GB × ({v['aws_s3']} + {v['aws_s3_fra']} + {v['canada_share']} × {v['aws_s3_can']})",
            v["c_doc_gb"] * (v["aws_s3"] + v["aws_s3_fra"] + v["canada_share"] * v["aws_s3_can"]),
        ),
        ("Copies to other regions", f"{v['c_dbb_gb']} GB × {v['aws_tr']}", v["c_dbb_gb"] * v["aws_tr"]),
        ("Load balancer", f"({v['aws_alb']} + {v['c_lcu']} × {v['aws_lcu']}) × {h} h", (v["aws_alb"] + v["c_lcu"] * v["aws_lcu"]) * h),
        (
            "NAT gateways in three zones",
            f"3 × {v['aws_nat']} × {h} h + {v['c_nat_gb']} GB × {v['aws_nat_gb']}",
            3 * v["aws_nat"] * h + v["c_nat_gb"] * v["aws_nat_gb"],
        ),
        ("Private endpoints", f"{v['c_vpce']} × 3 × {v['aws_vpce']} × {h} h", v["c_vpce"] * 3 * v["aws_vpce"] * h),
        (
            "Two VPN connections, public addresses",
            f"(2 × {v['aws_vpn']} + 5 × {v['aws_ip']}) × {h} h",
            (2 * v["aws_vpn"] + 5 * v["aws_ip"]) * h,
        ),
        ("Data sent to the users", f"{n(s['out_gb'])} GB × {v['aws_out']}", s["out_gb"] * v["aws_out"]),
        ("Encryption keys and secrets", f"10 × {v['aws_kms']} + 50 × {v['aws_secret']}", 10 * v["aws_kms"] + 50 * v["aws_secret"]),
        (
            "Technical logs, metrics, alarms",
            f"{v['c_logs']} GB × {v['aws_log']} + 200 × {v['aws_metric']} + 50 × {v['aws_alarm']}",
            v["c_logs"] * v["aws_log"] + 200 * v["aws_metric"] + 50 * v["aws_alarm"],
        ),
        (
            "Web application firewall",
            f"{v['aws_waf']} + 10 × {v['aws_waf_rule']} + {n(million)} million × {v['aws_waf_m']}",
            v["aws_waf"] + 10 * v["aws_waf_rule"] + million * v["aws_waf_m"],
        ),
        (
            "Threat detection",
            f"{n(vcpu)} × {v['aws_gd_cpu']} + 8 × {v['aws_gd_db']} + 50 GB × {v['aws_gd_gb']}",
            vcpu * v["aws_gd_cpu"] + 8 * v["aws_gd_db"] + 50 * v["aws_gd_gb"],
        ),
        ("Program images, audit trail, configuration checks", f"50 GB × {v['aws_ecr']} + {v['c_sec']}", 50 * v["aws_ecr"] + v["c_sec"]),
        (
            "Load tests and restore tests",
            f"{v['c_drill']} h × ({peak_nodes} × {v['aws_node_od']} + {v['aws_db_od']}) / 12",
            v["c_drill"] * (peak_nodes * v["aws_node_od"] + v["aws_db_od"]) / 12,
        ),
    ]
    dev = v["c_dev_h"]
    test = [
        ("Test: servers", f"3 × {v['aws_nodes_od']} × {h} h", 3 * v["aws_nodes_od"] * h),
        ("Test: PostgreSQL in two zones with storage", f"{v['aws_db_test']} × {h} h + 100 GB × {v['aws_dbs_2']}", v["aws_db_test"] * h + 100 * v["aws_dbs_2"]),
        ("Development: servers and PostgreSQL in office hours", f"{dev} h × (3 × {v['aws_nodes_od']} + {v['aws_db_dev']}) + 100 GB × {v['aws_dbs_1']}", dev * (3 * v["aws_nodes_od"] + v["aws_db_dev"]) + 100 * v["aws_dbs_1"]),
        ("Control planes, load balancers, NAT for both", f"2 × ({v['aws_eks']} + {v['aws_alb']} + {v['aws_nat']}) × {h} h", 2 * (v["aws_eks"] + v["aws_alb"] + v["aws_nat"]) * h),
    ]  # fmt: skip
    return prod, test


def support(v: Values, bill: Decimal) -> Decimal:
    """Business Support+ in USD per month: the first USD 10,000 cost more than the rest."""
    first = min(bill, Decimal(10_000))
    return first * v["aws_support"] + (bill - first) * v["aws_support2"]


def cloud_year(v: Values) -> tuple[Decimal, Decimal]:
    """EUR per month for production and for test with development, support included."""
    p, t = (sum((x[2] for x in lines), Decimal(0)) * v["cloud_factor"] for lines in cloud_lines(v))
    with_support = 1 + support(v, p + t) / (p + t)
    return p * with_support / v["usd"], t * with_support / v["usd"]


def hardware_lines(v: Values) -> list[Line]:
    server = v["hw_base"] + v["hw_cpu24"] + v["hw_192"] + 2 * v["hw_n384"] + 2 * v["hw_n192"] + 2 * v["hw_m2"] + v["hw_nic"] + v["hw_tpm"]
    backup = v["hw_base"] + v["hw_cpu16"] + v["hw_128"] + 2 * v["hw_m2"] + 4 * v["hw_hdd"] + v["hw_nic"] + v["hw_tpm"]
    n = v["n_main"] + v["n_second"]
    return [
        (f"Servers, {v['n_main']} + {v['n_second']}", f"{n} × {server:,.0f}", n * server),
        ("Backup server", f"1 × {backup:,.0f}", backup),
        ("Firewalls, two per site", f"{v['n_fw']} × {v['hw_fw']:,.2f}", v["n_fw"] * v["hw_fw"]),
        ("Switches, two per site", f"{v['n_sw']} × {v['hw_sw']:,.0f}", v["n_sw"] * v["hw_sw"]),
        ("Cables, optics, power, management network, spare parts", "lump sum", v["hw_misc"]),
    ]


def hardware(v: Values) -> Decimal:
    return sum((x[2] for x in hardware_lines(v)), Decimal(0)) * v["hw_factor"]


def onprem_lines(v: Values) -> list[Line]:
    """EUR per year for the infrastructure on premises."""
    n, tb = v["n_main"] + v["n_second"], (v["n_main"] + v["n_second"]) * 2 * D("3.84")
    return [
        ("Racks with power at two sites", f"2 × 12 × {v['rack']:,.0f}", 24 * v["rack"]),
        ("Connection between the sites", f"12 × {v['link']:,.0f}", 12 * v["link"]),
        ("Hardware maintenance", f"{v['hw_maint'] * 100:.0f} % of {hardware(v):,.0f}", v["hw_maint"] * hardware(v)),
        ("Kubernetes subscription", f"{n} × {v['k8s_sub']:,.0f}", n * v["k8s_sub"]),
        ("PostgreSQL support", f"USD {v['pg_support']:,.0f} / {v['usd']}", v["pg_support"] / v["usd"]),
        (
            "Storage support, two clusters",
            f"12 × (2 × {v['ceph_cluster']} + {tb:.0f} TB × {v['ceph_tb']})",
            12 * (2 * v["ceph_cluster"] + tb * v["ceph_tb"]),
        ),
        ("Third copy outside", f"12 × {v['o_copy_gb']:,.0f} GB × {v['ovh_gb']}", 12 * v["o_copy_gb"] * v["ovh_gb"]),
        ("Firewall updates, from year 2", f"{v['n_fw']} × {v['fw_renew']:,.0f}", v["n_fw"] * v["fw_renew"]),
    ]


def staff(v: Values, variant: str) -> list[tuple[str, Decimal, Decimal]]:
    """Name, full-time posts, EUR per year."""
    posts = [
        ("Platform team", v[f"fte_{variant}"], v["s_platform"]),
        ("Developers", v["fte_dev"], v["s_dev"]),
        ("Product owner", v["fte_owner"], v["s_owner"]),
        ("Tester", v["fte_test"], v["s_test"]),
        ("Tax rules and country changes", v["fte_tax"], v["s_tax"]),
        ("Second-level support", v["fte_support"], v["s_support"]),
    ]
    return [(name, n, n * salary * v["onco"]) for name, n, salary in posts]


def software(v: Values) -> tuple[Decimal, Decimal]:
    """Days and EUR, with project management and architecture."""
    base = sum((v[f"sw_{k}"] for k in SOFTWARE), Decimal(0))
    cost = sum((v[f"sw_{k}"] * rate(v, ROLE[f"sw_{k}"]) for k in SOFTWARE), Decimal(0))
    cost += base * (v["sw_pm"] * rate(v, "pm") + v["sw_arch"] * rate(v, "architect"))
    return base * (1 + v["sw_pm"] + v["sw_arch"]), cost


def platform(v: Values, variant: str) -> tuple[Decimal, Decimal]:
    keys = [f"p{'c' if variant == 'cloud' else 'o'}_{k}" for k in PLATFORM]
    return sum((v[k] for k in keys), Decimal(0)), sum((v[k] * rate(v, ROLE[k]) for k in keys), Decimal(0))


def rollout(v: Values) -> tuple[Decimal, Decimal]:
    """Days and EUR without legal advice and penetration test."""
    days = v["ent_large"] * v["days_large"] + v["ent_small"] * v["days_small"] + v["days_training"] + v["waves"] * v["days_wave"]
    return days * (1 + v["ro_pm"]), days * (rate(v, "erp") + v["ro_pm"] * rate(v, "pm"))


def model(v: Values, variant: str) -> dict[str, list[Decimal]]:
    """EUR per cost type for the years 0 to 5."""
    zero = Decimal(0)
    out: dict[str, list[Decimal]] = {}
    reserve = 1 + v["contingency"]
    ro = rollout(v)[1] * reserve
    once = (v["legal"] + v["pentest_first"]) * reserve
    out["Build: software"] = [software(v)[1] * reserve] + [zero] * 5
    out["Build: platform"] = [platform(v, variant)[1] * reserve] + [zero] * 5
    out["Build: hardware"] = [(hardware(v) if variant == "onprem" else zero) * reserve] + [zero] * 5
    out["Build: rollout, legal, first penetration test"] = [ro * v["rollout_y0"] + once, ro * (1 - v["rollout_y0"])] + [zero] * 4
    if variant == "cloud":
        prod, test = cloud_year(v)
        out["Build: infrastructure before year 1"] = [prod * v["c_pre_prod"] + test * v["c_pre_test"]] + [zero] * 5
        infra = [zero] + [12 * (prod + test)] * 5
    else:
        lines = [x[2] for x in onprem_lines(v)]
        year = sum(lines[:-1], zero)
        out["Build: infrastructure before year 1"] = [year * v["o_pre"] / 12] + [zero] * 5
        infra = [zero, year] + [year + lines[-1]] * 4
    out["Run: infrastructure, subscriptions, support of suppliers"] = infra
    s = staff(v, variant)
    out["Run: platform team and on-call duty"] = [zero] + [s[0][2] + 52 * v["oncall"]] * 5
    out["Run: application team and support"] = [zero] + [sum((x[2] for x in s[1:]), zero)] * 5
    out["Run: penetration test, timestamps"] = [zero] + [v["pentest"] + v["tsa"]] * 5
    return {k: [x * (1 + v["inflation"]) ** y for y, x in enumerate(r)] for k, r in out.items()}


def summary(v: Values, variant: str) -> dict[str, Decimal]:
    m = model(v, variant)
    build = sum((sum(r) for k, r in m.items() if k.startswith("Build")), Decimal(0))
    run = sum((sum(r) for k, r in m.items() if k.startswith("Run")), Decimal(0))
    npv = sum((x / (1 + v["discount"]) ** y for r in m.values() for y, x in enumerate(r)), Decimal(0))
    platform_only = sum((sum(m[k]) for k in ("Build: platform", "Build: hardware", "Build: infrastructure before year 1", "Run: infrastructure, subscriptions, support of suppliers", "Run: platform team and on-call duty")), Decimal(0))  # fmt: skip
    return dict(build=build, run=run / 5, total=build + run, npv=npv, setup=platform_only)


# ---------------------------------------------------------------- texts and tables


def k(x: Decimal) -> str:
    """EUR in thousands."""
    return f"{(x / 1000).quantize(Decimal(1), ROUND_HALF_UP):,}"


def m2(x: Decimal) -> str:
    return f"{(x / 1_000_000).quantize(Decimal('0.01'), ROUND_HALF_UP):,}"


def table(head: list[str], rows: list[list[str]], left: int = 1) -> str:
    line = lambda c: "| " + " | ".join(c) + " |"  # noqa: E731
    return "\n".join([line(head), line(["---"] * left + ["---:"] * (len(head) - left)), *map(line, rows)])


# Name, changes for the calculation, direction in words
SENSITIVITY: list[tuple[str, dict[str, object]]] = [
    ("Software takes 30 % more days", {"_software": D("1.3")}),
    ("One developer more in operation", {"fte_dev": 4}),
    ("One person more in the platform team", {"_platform": 1}),
    ("All day rates 15 % higher", {"rate_factor": D("1.15")}),
    ("Salaries 10 % higher", {"_salaries": D("1.1")}),
    ("Cloud use twice as high as planned", {"cloud_factor": 2}),
    ("Hardware 50 % more expensive", {"hw_factor": D("1.5")}),
    ("Euro 10 % weaker against the US dollar", {"usd": D("1.0662") * D("0.9")}),
    ("Prices and salaries rise 3 % per year", {"inflation": D("0.03")}),
    ("Twice as many documents", {"_documents": 2}),
    ("COMP already runs Kubernetes, PostgreSQL and two sites (see below)", {"_existing": 1}),
]


def changed(case: str, changes: dict[str, object]) -> Values:
    v = values(case)
    for key, x in changes.items():
        if key == "_software":
            v.update({f"sw_{s}": v[f"sw_{s}"] * D(x) for s in SOFTWARE})
        elif key == "_platform":
            v.update({p: v[p] + D(x) for p in ("fte_cloud", "fte_onprem")})
        elif key == "_salaries":
            v["onco"] *= D(x)
        elif key == "_documents":
            v.update({p: v[p] * D(x) for p in ("c_doc_gb", "o_copy_gb")})
        elif key == "_existing":  # contracts and link exist, the same team as in the cloud is enough
            v.update(k8s_sub=D(0), pg_support=D(0), ceph_cluster=D(0), ceph_tb=D(0), link=D(0), fte_onprem=v["fte_cloud"])
        else:
            v[key] = D(x)
    return v


def source(text: str) -> str:
    """Addresses become links with a readable name."""

    def link(m: re.Match[str]) -> str:
        url = m[0].rstrip(".,;)")
        host = url.split("/")[2].removeprefix("www.")
        names = {
            "pricing.us-east-1.amazonaws.com": "AWS price list",
            "documentation.onisep.fr": "Michael Page 2026",
            "prices.azure.com": "Azure price list",
        }
        return f"[{names.get(host, host)}]({url})" + m[0][len(url) :]

    return re.sub(r"https://\S+", link, text)


def number(x: str) -> str:
    return f"{D(x):,}"


def inputs(rows: list[dict[str, str]]) -> str:
    """One table per group of inputs."""
    groups: dict[str, list[list[str]]] = {}
    for row in rows:
        span = number(row["base"]) if row["low"] == row["high"] else f"{number(row['low'])} / {number(row['base'])} / {number(row['high'])}"
        groups.setdefault(row["group"], []).append([row["item"], span, UNITS.get(row["unit"], row["unit"]), source(row["source"])])
    return "\n\n".join(
        f"### {name}\n\n" + table(["Input", "Value (low / base / high)", "Unit", "Source"], x, 4) for name, x in groups.items()
    )


def build() -> dict[str, str]:
    """Everything that the texts may use as {{name}}."""
    b = {c: values(c) for c in CASES}
    v = b["base"]
    s = sizing(v)
    res = {(c, x): summary(b[c], x) for c in CASES for x in VARIANTS}
    t: dict[str, str] = {}
    for (c, x), r in res.items():
        t.update({f"{x}_{key}_{c}": m2(amount) for key, amount in r.items()})
        t[f"{x}_run_k_{c}"] = k(r["run"])
        t[f"{x}_build_k_{c}"] = k(r["build"])
    base = {x: res["base", x] for x in VARIANTS}
    t["diff_total"] = m2(base["onprem"]["total"] - base["cloud"]["total"])
    t["diff_run_k"] = k(base["onprem"]["run"] - base["cloud"]["run"])
    t["diff_build_k"] = k(base["onprem"]["build"] - base["cloud"]["build"])
    t["diff_percent"] = f"{(base['onprem']['total'] / base['cloud']['total'] - 1) * 100:.0f}"
    for x in VARIANTS:
        r = base[x]
        t[f"{x}_per_invoice"] = f"{r['total'] / 5 / v['invoices']:.2f}"
        t[f"{x}_run_per_invoice"] = f"{r['run'] / v['invoices']:.2f}"
        t[f"{x}_per_user"] = f"{r['total'] / 5 / v['users']:.0f}"
        t[f"{x}_software_share"] = f"{(1 - r['setup'] / r['total']) * 100:.0f}"

    t["result"] = table(
        ["", "Cloud", "On premises", "Difference"],
        [
            [
                name,
                *(f"{m2(res['base', x][key])} ({m2(res['low', x][key])} to {m2(res['high', x][key])})" for x in VARIANTS),
                m2(base["onprem"][key] - base["cloud"][key]),
            ]
            for key, name in (
                ("build", "Build costs, once"),
                ("run", "Running costs per year, average of years 1 to 5"),
                ("total", "Total for the build and five years"),
                ("npv", "Total, discounted to today"),
                ("setup", "of the total: only what depends on the variant"),
            )
        ],
    )
    types = list(model(v, "cloud"))
    for x in VARIANTS:
        m = model(v, x)
        rows = [[name, *(k(a) for a in m[name]), k(sum(m[name], Decimal(0)))] for name in types]
        sums = [sum((m[name][y] for name in types), Decimal(0)) for y in YEARS]
        rows.append(["**Total**", *(f"**{k(a)}**" for a in sums), f"**{k(sum(sums, Decimal(0)))}**"])
        t[f"years_{x}"] = table(["EUR thousand", "Year 0", *(f"Year {y}" for y in YEARS if y), "Total"], rows)

    t["load"] = table(
        ["Step", "Calculation", "Result"],
        [
            [
                "Actions per second",
                f"{v['peak_users']:,} users / {v['seconds_per_action']} s",
                f"{v['peak_users'] / v['seconds_per_action']:.0f}",
            ],
            ["Calls per second", f"× {v['calls_per_action']} calls per action", f"{s['calls']:.0f}"],
            ["Calls per second in a burst", f"× {v['burst']}", f"{s['burst_calls']:.0f}"],
            ["Processors in use", f"× {v['cpu_ms']} ms", f"{s['cpu']:.1f} vCPU"],
            ["Processors planned", f"/ {v['utilisation'] * 100:.0f} % use", f"{s['planned']:.0f} vCPU"],
            ["Instances of the service", f"/ {v['pod_cpu']} vCPU, rounded up", f"{s['pods']}"],
        ],
        2,
    )
    t.update(
        calls=f"{s['calls']:.0f}",
        burst_calls=f"{s['burst_calls']:.0f}",
        pods=f"{s['pods']}",
        requesters=f"{s['requesters']:,}",
        out_gb=f"{s['out_gb']:,.0f}",
        calls_month=f"{s['calls_month'] / 1_000_000:.0f}",
        log_gb=f"{s['log_gb']:.1f}",
        docs_5y=f"{s['docs_5y'] / 1000:.1f}",
        events=f"{s['events']:.0f}",
        train_hours=f"{(v['users'] - v['procurement'] - v['accounting']) * v['train_user_h'] + (v['procurement'] + v['accounting']) * v['train_expert_h']:,.0f}",
    )
    train = (v["users"] - v["procurement"] - v["accounting"]) * v["train_user_h"] + (v["procurement"] + v["accounting"]) * v[
        "train_expert_h"
    ]
    t.update(pentest=f"{v['pentest']:,}", tsa=f"{v['tsa']:,}")
    t["train_cost"] = m2(train * v["labour_hour"])

    days = lambda key: " / ".join(f"{b[c][key]:.0f}" for c in CASES)  # noqa: E731
    label = {r["key"]: r["item"] for r in ROWS}
    rows = [
        [label[f"sw_{x}"], days(f"sw_{x}"), f"{rate(v, ROLE[f'sw_{x}']):,.0f}", k(v[f"sw_{x}"] * rate(v, ROLE[f"sw_{x}"]))]
        for x in SOFTWARE
    ]
    plain = {c: sum((b[c][f"sw_{x}"] for x in SOFTWARE), Decimal(0)) for c in CASES}
    for share, role, name in (("sw_pm", "pm", "Project management, 15 %"), ("sw_arch", "architect", "Architecture and quality, 10 %")):
        rows.append(
            [
                name,
                " / ".join(f"{plain[c] * b[c][share]:.0f}" for c in CASES),
                f"{rate(v, role):,.0f}",
                k(plain["base"] * v[share] * rate(v, role)),
            ]
        )
    rows.append(["**Total before reserve**", " / ".join(f"{software(b[c])[0]:,.0f}" for c in CASES), "", f"**{k(software(v)[1])}**"])
    t["software"] = table(["Work package", "Days low / base / high", "EUR per day", "EUR thousand"], rows)
    t["software_days"] = f"{software(v)[0]:,.0f}"
    t["software_team"] = f"{software(v)[0] / 210:.0f}"
    t["software_net_k"] = k(software(v)[1])

    rows = [
        [
            label[f"pc_{x}"].removesuffix(": cloud"),
            days(f"pc_{x}"),
            days(f"po_{x}"),
            f"{rate(v, ROLE[f'pc_{x}']):,.0f}",
            k(v[f"pc_{x}"] * rate(v, ROLE[f"pc_{x}"])),
            k(v[f"po_{x}"] * rate(v, ROLE[f"po_{x}"])),
        ]
        for x in PLATFORM
    ]
    rows.append(
        [
            "**Total before reserve**",
            *(" / ".join(f"{platform(b[c], x)[0]:.0f}" for c in CASES) for x in VARIANTS),
            "",
            *(f"**{k(platform(v, x)[1])}**" for x in VARIANTS),
        ]
    )
    t["platform"] = table(
        ["Work package", "Days cloud", "Days on premises", "EUR per day", "Cloud, EUR thousand", "On premises, EUR thousand"], rows
    )

    rows = [[a, c, f"{x:,.0f}"] for a, c, x in hardware_lines(v)]
    t["hardware"] = table(["Item", "Calculation", "EUR"], rows + [["**Total before reserve**", "", f"**{hardware(v):,.0f}**"]], 2)
    server = v["hw_base"] + v["hw_cpu24"] + v["hw_192"] + 2 * v["hw_n384"] + 2 * v["hw_n192"] + 2 * v["hw_m2"] + v["hw_nic"] + v["hw_tpm"]
    t["server_price"] = f"{server:,.0f}"
    t["hardware_net_k"] = k(hardware(v))

    ro = rollout(v)
    t["rollout"] = table(
        ["Item", "Calculation", "EUR thousand"],
        [
            [
                "Large ENTs",
                f"{v['ent_large']} × {v['days_large']} days × {rate(v, 'erp'):.0f}",
                k(v["ent_large"] * v["days_large"] * rate(v, "erp")),
            ],
            [
                "Smaller ENTs",
                f"{v['ent_small']} × {v['days_small']} days × {rate(v, 'erp'):.0f}",
                k(v["ent_small"] * v["days_small"] * rate(v, "erp")),
            ],
            ["Training material", f"{v['days_training']} days × {rate(v, 'erp'):.0f}", k(v["days_training"] * rate(v, "erp"))],
            [
                "Extra support after each wave",
                f"{v['waves']} × {v['days_wave']} days × {rate(v, 'erp'):.0f}",
                k(v["waves"] * v["days_wave"] * rate(v, "erp")),
            ],
            [
                "Project management",
                f"{v['ro_pm'] * 100:.0f} % of the days × {rate(v, 'pm'):.0f}",
                k(ro[1] - ro[0] / (1 + v["ro_pm"]) * rate(v, "erp")),
            ],
            ["Legal advice, data protection, works councils", "lump sum", k(v["legal"])],
            ["First penetration test", "lump sum", k(v["pentest_first"])],
            ["**Total before reserve**", "", f"**{k(ro[1] + v['legal'] + v['pentest_first'])}**"],
        ],
        2,
    )

    prod, test = cloud_lines(v)
    total = sum((x[2] for x in prod + test), Decimal(0))
    rows = [[a, c, f"{x:,.0f}", f"{x * 12 / v['usd']:,.0f}"] for a, c, x in prod + test]
    rows.append(
        [
            "Business Support+",
            f"{v['aws_support'] * 100:.0f} % of {total:,.0f}",
            f"{support(v, total):,.0f}",
            f"{support(v, total) * 12 / v['usd']:,.0f}",
        ]
    )
    full = total + support(v, total)
    rows.append(["**Total**", "", f"**{full:,.0f}**", f"**{full * 12 / v['usd']:,.0f}**"])
    t["cloud_run"] = table(["Item", "Calculation (USD)", "USD per month", "EUR per year"], rows, 2)
    t["cloud_infra_k"] = k(full * 12 / v["usd"])

    lines = onprem_lines(v)
    rows = [[a, c, f"{x:,.0f}"] for a, c, x in lines]
    onprem_total = sum((x[2] for x in lines), Decimal(0))
    t["onprem_run"] = table(
        ["Item", "Calculation (EUR)", "EUR per year"], rows + [["**Total from year 2**", "", f"**{onprem_total:,.0f}**"]], 2
    )
    t["onprem_infra_k"] = k(onprem_total)

    st = {x: staff(v, x) for x in VARIANTS}
    rows = [[c[0], f"{c[1]}", f"{o[1]}", k(c[2]), k(o[2])] for c, o in zip(st["cloud"], st["onprem"], strict=True)]
    call = 52 * v["oncall"]
    rows.append(["Allowance for on-call duty", "", "", k(call), k(call)])
    rows.append(
        [
            "**Total**",
            *(f"**{sum((y[1] for y in st[x]), Decimal(0))}**" for x in VARIANTS),
            *(f"**{k(sum((y[2] for y in st[x]), Decimal(0)) + call)}**" for x in VARIANTS),
        ]
    )
    t["staff"] = table(["Team", "Posts, cloud", "Posts, on premises", "Cloud, EUR thousand", "On premises, EUR thousand"], rows)

    rows = []
    for name, ch in SENSITIVITY:
        w = changed("base", ch)
        a = {x: summary(w, x)["total"] for x in VARIANTS}
        f = lambda z: f"{'+' if z > 0 else ''}{m2(z)}" if abs(z) >= 5000 else "0.00"  # noqa: E731
        rows.append([name, *(f(a[x] - base[x]["total"]) for x in VARIANTS), m2(a["onprem"] - a["cloud"])])
    t["sensitivity"] = table(["Change", "Cloud", "On premises", "On premises less cloud afterwards"], rows)
    w = changed("base", {"_existing": 1})
    gap = summary(w, "onprem")["total"] - summary(w, "cloud")["total"]
    t["existing_gap"] = m2(abs(gap))
    t["existing_word"] = "more" if gap > 0 else "less"

    low, high = Decimal(1), Decimal(50)
    for _ in range(40):  # how many times the cloud bill may grow until both variants cost the same
        middle = (low + high) / 2
        cheaper = summary(changed("base", {"cloud_factor": middle}), "cloud")["total"] < base["onprem"]["total"]
        low, high = (middle, high) if cheaper else (low, middle)
    t["break_even"] = f"{low:.1f}"
    t["mbit"] = f"{s['burst_calls'] * v['kb_per_call'] * 8 / 1000:.0f}"

    aws = (v["c_nodes"] * v["aws_node_r"] + v["aws_db_r"] + v["aws_eks"]) * v["c_hours"] / v["usd"]
    az = (v["c_nodes"] * v["az_node"] / 12 + 16 * v["az_db"] / 12 + v["az_k8s"] * v["c_hours"]) / v["usd"]
    ovh = v["c_nodes"] * v["ovh_node"] + v["ovh_db"] + v["ovh_k8s"]
    t.update(basket_aws=f"{aws:,.0f}", basket_azure=f"{az:,.0f}", basket_ovh=f"{ovh:,.0f}")
    ai = v["requisitions"] / 1_000_000 * (v["ai_in"] * v["ai_pin"] + v["ai_out"] * v["ai_pout"]) * (1 + v["ai_eu"]) / v["usd"]
    t["ai_cost"] = f"{ai:,.0f}"

    t["inputs"] = inputs(ROWS)
    return t


def fill(name: str, t: dict[str, str], inputs: str = "13-inputs.csv") -> str:
    text = (DOCS / "parts" / name).read_text(encoding="utf-8")
    missing = set(re.findall(r"\{\{(\w+)\}\}", text)) - set(t)
    if missing:
        raise SystemExit(f"{name}: no value for {', '.join(sorted(missing))}")
    note = f"<!-- Generated by tools/{'buy' if inputs[:2] == '14' else 'business'}_case.py from docs/parts/{name} and docs/parts/{inputs}. Do not edit by hand. -->\n"
    return note + re.sub(r"\{\{(\w+)\}\}", lambda m: t[m[1]], text)


def main() -> None:
    args = sys.argv[1:]
    if "--set" in args:
        changes = dict(x.split("=", 1) for a, x in zip(args, args[1:], strict=False) if a == "--set")
        for x in VARIANTS:
            r = summary(values("base", **changes), x)
            print(f"{NAMES[x]:<12}" + "  ".join(f"{key} {m2(r[key])}" for key in r) + "  (EUR million)")
        return
    t = build()
    for name in ("12-it-setup.md", "13-business-case.md"):
        target, text = DOCS / name, fill(name, t)
        if "--check" not in args:
            target.write_text(text, encoding="utf-8")
        elif not target.exists() or target.read_text(encoding="utf-8") != text:
            raise SystemExit(f"{name} is out of date. Run: python tools/business_case.py")


if __name__ == "__main__":
    main()
