"""Draws docs/diagrams/architecture.svg. Run: python tools/build_architecture.py"""

import sys
from html import escape
from pathlib import Path

INK, MUTED, LINE = "#1f2a30", "#55656d", "#b8c4c9"
LAYERS = [  # title, fill, y, height, boxes (name, detail)
    ("People", "#f3f6f7", 20, 84, [("Browser", "Requester, approver, purchaser, accountant, supervision")]),
    ("Access", "#eef3f8", 124, 84, [("Ingress and firewall", "TLS, rate limits"), ("Keycloak", "Single sign-on, roles and ENTs")]),
    (
        "Application",
        "#eaf4f1",
        228,
        200,
        [
            ("P2P service", "Python, FastAPI: buying, invoices, tax, budget, audit"),
            ("Python workers", "Checks, matching, posting, interfaces"),
            ("Flowable", "Java service: BPMN flows, DMN rules"),
            ("AI gateway", "Own GPUs or cloud, drafts only"),
        ],
    ),
    (
        "Data",
        "#f8f3ea",
        448,
        84,
        [("PostgreSQL", "Three nodes: business data, event log, outbox"), ("Object storage with lock", "Original invoices, daily seals")],
    ),
    (
        "Operations",
        "#f3f1f7",
        552,
        84,
        [("OpenTelemetry, Prometheus, Grafana", "Traces, metrics, alerts"), ("Backup and second site", "Point-in-time recovery")],
    ),
]
OUTSIDE = [
    ("HRTB", "People and hierarchy", "in"),
    ("PSFT", "Suppliers, accounts in; vouchers, assets out", "both"),
    ("KYRIBA", "Payment forecast", "out"),
    ("Approved e-invoicing platform", "French invoices in, status out", "both"),
    ("Suppliers", "Orders out, catalogues and offers in", "both"),
    ("Timestamp provider", "Qualified timestamp per day", "both"),
]
L, W, X2, W2 = 20, 780, 890, 290


def wrap(s, n):
    out = [""]
    for w in s.split():
        if out[-1] and len(out[-1]) + len(w) + 1 > n:
            out.append("")
        out[-1] = (out[-1] + " " + w).strip()
    return out


def box(x, y, w, h, name, detail):
    n = int(w / 6.6)
    rows = [(t, 14, 600, INK) for t in wrap(name, int(w / 8.4))] + [(t, 12, 400, MUTED) for t in wrap(detail, n)]
    y0 = y + h / 2 - len(rows) * 8.5 + 12
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fff" stroke="{LINE}"/>'
    return s + "".join(
        f'<text x="{x + w / 2}" y="{y0 + i * 17}" font-size="{z}" font-weight="{b}" fill="{c}" text-anchor="middle">{escape(t)}</text>'
        for i, (t, z, b, c) in enumerate(rows)
    )


o = [
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 656" font-family="Arial, Helvetica, sans-serif" role="img" aria-label="Technical setup of the P2P system">',
    '<defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L8 4L0 8z" fill="#55656d"/></marker></defs><rect width="1200" height="656" fill="#fff"/>',
]
for title, fill, y, h, boxes in LAYERS:
    o.append(
        f'<rect x="{L}" y="{y}" width="{W}" height="{h}" rx="8" fill="{fill}"/><text x="{L + 14}" y="{y + h / 2 + 5}" font-size="14" font-weight="600" fill="{INK}">{title}</text>'
    )
    cols = 2 if len(boxes) == 4 else len(boxes)
    w, bh = (W - 120 - 12 * cols) / cols, (h - 24 - (12 if len(boxes) == 4 else 0)) / (2 if len(boxes) == 4 else 1)
    for i, (a, b) in enumerate(boxes):
        o.append(box(L + 120 + (i % cols) * (w + 12), y + 12 + (i // cols) * (bh + 12), w, bh, a, b))
for y in (104, 208, 428):
    o.append(f'<path d="M470 {y + 2}V{y + 18}" stroke="{MUTED}" stroke-width="1.5" marker-end="url(#a)"/>')
o.append(
    f'<rect x="{X2}" y="20" width="{W2}" height="616" rx="8" fill="#f3f6f7"/><text x="{X2 + 14}" y="46" font-size="14" font-weight="600" fill="{INK}">Outside the system</text>'
)
for i, (a, b, d) in enumerate(OUTSIDE):
    y = 62 + i * 95
    o.append(box(X2 + 14, y, W2 - 28, 80, a, b))
    ends = {"in": 'marker-start="url(#a)"', "out": 'marker-end="url(#a)"', "both": 'marker-start="url(#a)" marker-end="url(#a)"'}[d]
    o.append(f'<path d="M846 {y + 40}H{X2 + 12}" stroke="{MUTED}" stroke-width="1.5" {ends}/>')
o.append(f'<path d="M846 102V577" stroke="{MUTED}" stroke-width="1.5"/><path d="M800 328H846" stroke="{MUTED}" stroke-width="1.5"/></svg>')
FILE, TEXT = Path(__file__).resolve().parents[1] / "docs" / "diagrams" / "architecture.svg", "\n".join(o) + "\n"
if "--check" not in sys.argv:
    FILE.write_text(TEXT, encoding="utf-8")
elif FILE.read_text(encoding="utf-8") != TEXT:
    sys.exit("Out of date: architecture.svg. Run python tools/build_architecture.py")
