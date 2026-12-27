"""Generates the documents that must match the code: data model, process steps and test cases.

Run:  python tools/build_docs.py          writes the files
      python tools/build_docs.py --check  fails when a file is out of date
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "processes"), str(ROOT / "prototype")]
import row_rules  # noqa: E402
from app.scenarios import SCENARIOS  # noqa: E402
from build_processes import PROCESSES  # noqa: E402

DOCS = ROOT / "docs"

# What each step does and which control it carries: {process: {node: (what happens, control or rule)}}
STEPS = {
    "requisition_to_order": {
        "capture": (
            "Describes the need in words or picks catalogue items. Adds reason, DPTMT_CODE, PROJ_CODE, payment type.",
            "Accounts, budget and approvers are shown before submission. PROJ_CODE is enforced where the ENT requires it.",
        ),
        "check_budget": (
            "Compares the net amount in EUR with the free budget and reserves it.",
            "Over budget: extra approval or hard stop, set per budget.",
        ),
        "build_route": (
            "Builds the list of approvers from HRTB hierarchy or project.",
            "Never contains the requester. Applies approval levels and substitutes. A substitute never fills two places.",
        ),
        "approve": (
            "Approves or rejects, one person after the other.",
            "Only the named person or the active substitute, as of today. A rejection needs a reason.",
        ),
        "release": ("Frees the reserved budget and informs the requester.", "Runs on every rejection."),
        "sourcing": ("Starts the sourcing event.", "Required from the sourcing threshold when no contract covers the need."),
        "place_order": ("Checks supplier, price and terms and places the order.", "The requester cannot order for themselves."),
        "create_po": (
            "Creates the order, moves the budget from reserved to ordered, sends the order.",
            "Catalogue orders skip the purchaser because price and supplier are already contracted.",
        ),
    },
    "sourcing_event": {
        "prepare_rfq": ("Chooses at least three suppliers and a deadline.", "The minimum number of bidders is checked."),
        "invite": ("Sends the same request to every bidder.", "Invitations are logged."),
        "submit_bid": ("Sends price and delivery time.", "In production, offers stay sealed until the deadline."),
        "evaluate": ("Compares offers by weighted score and awards.", "An award needs a written reason, also when the best score wins."),
        "record_award": (
            "Stores the winner and compares the award with the approved amount.",
            "A higher amount goes back to the approvers.",
        ),
    },
    "receive_and_confirm": {
        "deliver": ("Delivers goods or performs the service, in one or several parts.", ""),
        "confirm": (
            "Confirms the quantity or the service performed. Can record a return.",
            "Only the requester or the named substitute, never an approver or the buyer of this purchase, and never more than ordered.",
        ),
        "update_order": ("Updates open quantities. Received but not invoiced feeds the accrual list.", "Basis for period-end accruals."),
    },
    "invoice_to_voucher": {
        "read_invoice": (
            "Stores the original file and its fingerprint, reads the structured data.",
            "The original is never changed. Unknown suppliers are rejected.",
        ),
        "determine_tax": (
            "Finds the tax treatment for each line from the dated rule table.",
            "Several treatments on one invoice are normal. No rule means a person decides.",
        ),
        "match": (
            "Compares invoice with order, receipt or contract instalment. Checks duplicates and bank account.",
            "Tolerances for price. No receipt, no payment.",
        ),
        "resolve_buyer": (
            "Accepts or refuses a price or quantity difference.",
            "Needs a reason. An accepted difference creates a finding for supervision.",
        ),
        "resolve_ap": (
            "Decides on tax, bank account, duplicate or missing order.",
            "Duplicates, changed bank accounts and invoices without order can only be refused.",
        ),
        "refuse": (
            "Refuses the invoice and informs the supplier.",
            "French invoices return the status 'Refusée' through the approved platform.",
        ),
        "review": (
            "Checks the coding, changes the local account if needed, releases.",
            "Not possible for the requester, an approver or whoever confirmed the receipt.",
        ),
        "hand_over": (
            "Creates the balanced posting and hands it over.",
            "Clean invoices up to the automatic limit arrive here without a person.",
        ),
    },
    "post_and_hand_over": {
        "pay_standard": ("Voucher for the normal PSFT pay cycle, also for recurring invoices.", "Due date from the agreed term."),
        "pay_direct_debit": ("Voucher marked as collected by the supplier, with mandate.", "PSFT must not pay it again."),
        "pay_card": ("Posts against the card clearing account.", "No supplier payment. PSFT clears the monthly card statement."),
        "pay_advance": (
            "Books the advance as a receivable from the supplier.",
            "The final invoice deducts it. An advance is never an expense.",
        ),
        "pay_credit": ("Creates a negative voucher linked to the original invoice.", "PSFT nets it with the next payment."),
        "send_psft": (
            "Loads voucher, accounting lines, payment data, tax per line and prepaid schedule.",
            "Each message has a unique key, so a repeat has no effect.",
        ),
        "read_answer": (
            "Reads the voucher number or the error from PSFT. Asset data follows once the voucher exists.",
            "Without a voucher number the invoice stays open and nothing reaches KYRIBA.",
        ),
        "correct_voucher": (
            "Removes the cause in PSFT, for example a missing payment address, and sends the voucher again.",
            "Needs a reason. The posting is closed: this step cannot change accounts or amounts.",
        ),
        "send_kyriba": ("Sends amount, currency and due date for the cash forecast.", "Information only. No payment order."),
    },
    "long_term_contract": {
        "draft_contract": (
            "Records terms, notice period, instalments, mandate, lease flag and how the price is set. A higher maximum for a running contract starts here too.",
            "Price models are listed under Long-term contracts. Leases are marked for IFRS 16 review.",
        ),
        "check_contract": (
            "Checks the budget of the first year and builds the approval route.",
            "A contract over a blocked budget ends here. A change is checked with the additional amount.",
        ),
        "approve_contract": (
            "Approves the maximum of the contract.",
            "The level follows from the maximum, not from one instalment or the expected total.",
        ),
        "release_contract": ("Gives the reserved budget back after a refusal.", ""),
        "plan": (
            "Creates the instalment plan and commits budget year by year, or puts an approved change in force.",
            "Later years are charged to their own budget. A new index value recalculates the open instalments.",
        ),
        "wait_due": ("Waits for the next due date.", "A missing invoice becomes visible."),
        "await_invoice": (
            "Takes the invoice of this instalment.",
            "One instalment at a time. An early invoice brings the due date forward, a second one waits.",
        ),
        "confirm_use": (
            "Contracts by use only: confirms that the service was received and the quantity is right.",
            "The contract owner or the substitute for receipts. A no becomes a deviation, which another purchaser decides.",
        ),
        "invoice": (
            "Processes the instalment invoice.",
            "Compared with the plan, the agreed range or the index formula, and with the approved maximum. No separate order or receipt.",
        ),
    },
    "paper_intake": {
        "recognise": (
            "Reads the words of the page, from the PDF text or with Tesseract, and proposes the invoice fields with a confidence.",
            "Works inside our own system, no page leaves it. Fields that are not found stay empty. The same file is taken only once.",
        ),
        "check_reading": (
            "Compares each field with the picture of the page, corrects it, and confirms or returns the page.",
            "No invoice exists without this step. Whoever types the supplier, the bank account, the currency or an amount by hand cannot release the invoice. The log keeps every corrected header field.",
        ),
        "send_back": ("Tells the supplier what is missing.", "Without a known order the accountant informs the sender by hand."),
    },
    "substitution": {
        "name_substitute": (
            "Names a substitute for approvals or for receipts, with first and last day.",
            "Only the absent person or their direct manager. At most 60 days at a time. The rules are listed under Substitutes.",
        ),
        "accept_substitute": ("Accepts or declines.", "Nobody becomes a substitute without agreeing. The rules are checked again."),
        "activate": (
            "Makes the substitution valid for its period and moves approvals that already wait.",
            "Every move is logged. Approvals go back when the period ends or somebody ends it early.",
        ),
    },
    "supervision": {
        "apply_substitutes": (
            "Starts and ends the substitutions of the day and moves open approvals.",
            "Requests without an answer end with their period.",
        ),
        "run_controls": (
            "Runs rule checks: order splitting, large approvals by substitutes, notice dates, payment terms, and compares the engine with the documents.",
            "The rules are listed in the controls section below.",
        ),
        "compare_psft": (
            "Compares all posted invoices with the vouchers in PSFT, in both directions, and takes over the payment status.",
            "A missing, unknown or different voucher becomes a finding.",
        ),
        "verify_chain": (
            "Recalculates every fingerprint in the event log and every seal.",
            "The first altered entry, or the first seal that no longer fits, is named and becomes a finding.",
        ),
    },
    "early_end": {
        "release_rest": (
            "Gives the unused budget back, cancels open approvals, bids and later instalments, and informs the supplier.",
            "Same reasoned step for a withdrawn requisition, a closed order and a terminated contract. What was delivered is still invoiced and paid.",
        ),
    },
    "log_seal": {
        "check_new": (
            "Recalculates the last seal and every entry after it.",
            "An altered log is never sealed. Supervision gets a finding.",
        ),
        "anchor": (
            "Seals the entries of each closed hour with one fingerprint.",
            "Planned: a qualified timestamp for each seal ([issue 9](https://github.com/syrom/P2P-concept/issues/9)). Without it, a seal proves nothing against a person who can also change the seals.",
        ),
    },
    "finding_review": {
        "review_alert": ("Reviews a finding and writes a conclusion.", "Supervision reads everything but cannot approve, order or post."),
        "corrective": ("Agrees the corrective action with the process owner.", ""),
        "record_conclusion": ("Stores the conclusion in the event log.", ""),
    },
}

# Requirement of the brief -> scenarios that show it
COVERAGE = [
    ("One-off purchase with a single order", "S01 S02 S13"),
    ("Framework contract with catalogue", "S03 S04 S10 S20 S26"),
    ("Long-term contract: rent, insurance, leasing", "S05 S06 S07"),
    ("Long-term contract by use: electricity, telephone", "S29 S30"),
    ("Long-term contract with an index clause", "S31"),
    ("Higher maximum for a running contract", "S32"),
    ("Service", "S02 S11 S12 S24"),
    ("Goods for immediate use, direct P&L", "S01 S04 S13 S21"),
    ("Asset, capitalised and depreciated", "S03 S09 S15 S26"),
    ("Standard invoice through the pay cycle", "S01 S02"),
    ("Recurring invoice", "S05"),
    ("Direct debit", "S07"),
    ("Credit card", "S08"),
    ("Advance, one-off", "S09"),
    ("Advance for staggered service delivery", "S06"),
    ("Supplier credit note", "S10"),
    ("PDF, scan or photo without embedded data", "S33 S34 S35"),
    ("Voucher refused by PSFT and sent again", "S36"),
    ("EU VAT, domestic", "S01 S09"),
    ("EU VAT, reverse charge", "S02 S24"),
    ("Import VAT", "S23"),
    ("Several VAT treatments on one invoice", "S04"),
    ("Canadian GST and QST", "S12 S33 S35"),
    ("US sales tax and use tax", "S08 S20 S34"),
    ("Rest of the world", "S14"),
    ("DPTMT_CODE approval along the hierarchy", "S01 S02 S03"),
    ("Approval levels 1, 2 and 3 by amount", "S01 S05 S26"),
    ("PROJ_CODE approval chosen per requisition, across ENTs", "S11"),
    ("PROJ_CODE mandatory for one ENT", "S12"),
    ("Local account chosen below one group account", "S01 S08 S17"),
    ("Budget and commitment check", "S14 S19 S22"),
    ("Sourcing event", "S15"),
    ("Segregation of duties", "S18"),
    ("Substitute for approvals, with a second person for the next level", "S20 S27"),
    ("Substitute for receipts", "S28"),
    ("Fraud and error checks", "S16 S17 S25"),
    ("Partial delivery and accrual", "S21"),
    ("Withdraw, send back, change and submit again", "S37 S38 S39"),
    ("Order closed before the rest arrives", "S40"),
    ("Cost of one line split between departments or projects", "S41"),
    ("Contract terminated before its end", "S42"),
    ("Purchase by the top manager", "S43"),
]
PEOPLE = {"Absent person", "Substitute", "Requester", "Approver", "Purchaser", "AP accountant", "Supervision"}
ENTS = {
    "camille": "FR01",
    "marc": "FR01",
    "sofia": "FR01",
    "mia": "US01",
    "lucia": "ES01",
    "jonas": "DE01",
    "lena": "DE01",
    "emilie": "CA01",
    "wei": "SG01",
}
OVERVIEW = [
    ("ENT", "TXN", "buys"),
    ("PERSON", "REQUISITION", "requests"),
    ("TXN", "REQUISITION", "starts with"),
    ("BUDGET", "COMMITMENT", "charged by"),
    ("REQUISITION", "APPROVAL_STEP", "needs"),
    ("REQUISITION", "COST_SHARE", "may be split by"),
    ("REQUISITION", "RFQ", "may need"),
    ("CONTRACT", "CATALOGUE", "opens"),
    ("CONTRACT", "CONTRACT_SCHEDULE", "plans"),
    ("PRICE_INDEX", "INDEX_VALUE", "has"),
    ("PRICE_INDEX", "CONTRACT", "adjusts"),
    ("CONTRACT", "REQUISITION", "covers"),
    ("REQUISITION", "PURCHASE_ORDER", "becomes"),
    ("PURCHASE_ORDER", "RECEIPT", "confirmed by"),
    ("PURCHASE_ORDER", "INVOICE", "billed by"),
    ("CONTRACT", "INVOICE", "billed by"),
    ("INVOICE", "INVOICE_TAX", "taxed per line"),
    ("INVOICE", "POSTING_LINE", "posted as"),
    ("INVOICE", "ASSET_CANDIDATE", "may create"),
    ("INVOICE", "OUTBOUND_MESSAGE", "handed over by"),
    ("TXN", "EVENT_LOG", "recorded in"),
    ("GROUP_ACCT", "LOCAL_ACCT", "has 1..n"),
    ("LOCAL_ACCT", "POSTING_LINE", "used in"),
]


def cell(s):
    return str(s).replace("|", "\\|")


def table(head, rows):
    return (
        "\n".join(
            ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
        )
        + "\n"
    )


def parse():
    """core.sql -> [(domain, [(table, description, [(column, type, key, target, description)])])]"""
    out, cur = [], None
    for ln in (ROOT / "db" / "core.sql").read_text(encoding="utf-8").splitlines():
        if m := re.match(r"-- @domain (.+)", ln):
            out.append((m[1], []))
        elif m := re.match(r"-- @table (\w+) \| (.+)", ln):
            cur = (m[1], m[2], [])
            out[-1][1].append(cur)
        elif m := re.match(r"CREATE TABLE (\w+)", ln):
            assert cur and cur[0] == m[1] and not cur[2], f"core.sql: {m[1]} has no @table line of its own"
        elif cur and (m := re.match(r"\s+PRIMARY KEY \((.+?)\)", ln)):
            pk = [c.strip() for c in m[1].split(",")]
            cur[2][:] = [(n, t, "PK, FK" if k == "FK" and n in pk else "PK" if n in pk else k, r, d) for n, t, k, r, d in cur[2]]
        elif cur and (m := re.match(r"\s+(\w+) (VARCHAR|INTEGER|BIGINT|BOOLEAN|DATE|TIMESTAMP|BYTEA|DECIMAL\(\d+,\d+\))(.*?)-- (.+)", ln)):
            ref = re.search(r"REFERENCES (\w+)", m[3])
            key = ", ".join(k for k, on in (("PK", "PRIMARY KEY" in m[3]), ("FK", ref)) if on)
            allowed = re.search(r"CHECK \(\w+ IN \((.+?)\)\)", m[3])
            cur[2].append(
                (
                    m[1],
                    m[2] + ("" if "NOT NULL" in m[3] or "PRIMARY KEY" in m[3] else ", optional"),
                    key,
                    ref and ref[1],
                    m[4] + (". Values: " + ", ".join(f"`{v}`" for v in re.findall(r"'(.+?)'", allowed[1])) if allowed else ""),
                )
            )
    return out


def er(tables):
    names = {t[0] for t in tables}
    lines, boxes = [], []
    for name, _, cols in tables:
        keys = [
            f"    {'string' if 'VARCHAR' in t else 'date' if 'DATE' in t else 'timestamp' if 'TIME' in t else 'int'} {n} {k}"
            for n, t, k, _, _ in cols
            if k
        ]
        boxes.append(f"  {name.upper()} {{\n" + "\n".join(keys) + "\n  }")
        for tgt in sorted({r for *_, r, _ in cols if r and r in names}):
            lines.append(f'  {tgt.upper()} ||--o{{ {name.upper()} : ""')
    return "```mermaid\nerDiagram\n" + ("  direction LR\n" if len(tables) > 7 else "") + "\n".join(lines + boxes) + "\n```\n"


def data_model():
    doms = parse()
    n = sum(len(t) for _, t in doms)
    o = [
        "# Data model",
        "",
        "Generated from [`db/core.sql`](../db/core.sql) by `tools/build_docs.py`. Change the SQL, not this file.",
        "",
        f"The model has {n} tables in {len(doms)} domains. The same SQL runs on PostgreSQL (target) and DuckDB (prototype). An automated test loads all prototype data into PostgreSQL with every foreign key and check active.",
        "",
        "## The whole in one picture",
        "",
        "One purchase is one transaction (`txn`). All its documents, postings and log entries carry this number, so audit can follow it from the first request to the PSFT voucher.",
        "",
        "```mermaid\nerDiagram\n" + "\n".join(f'  {a} ||--o{{ {b} : "{c}"' for a, b, c in OVERVIEW) + "\n```",
        "",
        "## Design rules",
        "",
        "- **Append-only facts.** Event log, budget movements, receipts, taxes and postings are only added, never changed. PostgreSQL triggers block changes, even for the application.",
        "- **Closed documents stay closed.** A posted or refused invoice is frozen with its lines, taxes, exceptions and postings. A decided requisition, a decided approval and a sent order are frozen too, except for the state and the received and invoiced quantities. Corrections are new documents that point to the old one.",
        "- **Two accounts on every line.** `group_acct` and `local_acct` are stored together. One group account has one or more local accounts per ENT.",
        "- **Tax per line and component.** `invoice_tax` holds one row per invoice line and tax type, so one invoice can mix rates and mechanisms.",
        "- **Dated rules.** Tax rules, approval levels, exchange rates and substitutes have dates. Several periods can stand side by side, and old documents keep the rule that applied then.",
        "- **Masters stay where they are.** PSFT owns suppliers and accounts, HRTB owns people and hierarchy. This system keeps read-only copies.",
        "- **Access by person.** Row-level security on every document table: purchasers and accountants see their ENTs, requesters their own purchases, approvers only what they approve. See [Technical specification](05-technical-specification.md#who-sees-which-rows).",
        "",
    ]
    for i, (dom, tables) in enumerate(doms):
        o += [f"## {dom}", ""]
        o += (
            [er(tables)]
            if i
            else [
                "Reference data is linked from every other domain, so the diagram shows only the links inside this domain.",
                "",
                er(tables),
            ]
        )
        for name, desc, cols in tables:
            o += [
                f"### `{name}`",
                "",
                desc + ".",
                "",
                table(["Column", "Type", "Key", "Meaning"], [(f"`{c}`", t, k + (f" to `{r}`" if r else ""), d) for c, t, k, r, d in cols]),
            ]
    o += [
        "## Row rules",
        "",
        "In PostgreSQL every person sees and changes only the rows of this list. It is generated from [`db/postgres_hardening.sql`](../db/postgres_hardening.sql). "
        "The rules come on top of the checks in the application: a person who may write a row still has to pass the segregation of duties and the locks on finished documents. "
        "The background worker of the system sees all rows, internal audit has an own role that reads all rows and writes none.",
        "",
        "| Table | Who sees a row | Who adds one | Who changes one |",
        "| --- | --- | --- | --- |",
        *row_rules.table((ROOT / "db" / "postgres_hardening.sql").read_text(encoding="utf-8")),
        "",
        "- `event_log`: entries are written only through a database function, which takes the person from the sign-in.",
        "- `outbound_message`: a person can only put a refused message back into the queue. `request_key`: only the stored answer can be changed.",
        "- `invoice`: the original file is hidden. Accountants of the entity and supervision get it through a function.",
        "- Tables that are not listed hold master data and settings. Every person reads them, only the background worker writes them.",
        "",
    ]
    o.append((DOCS / "parts" / "data-model-outro.md").read_text(encoding="utf-8"))
    return "\n".join(o)


def processes():
    o = [(DOCS / "parts" / "processes-intro.md").read_text(encoding="utf-8")]
    kind = dict(user="Person", service="Automatic", receive="External", call="Sub-process", timer="Timer")
    for pid, p in PROCESSES.items():
        nodes = {k: v for k, v in p["nodes"].items() if v[0] in kind}
        missing = set(nodes) ^ set(STEPS[pid])
        assert not missing, f"{pid}: steps without description or description without step: {missing}"
        o += [
            f"## {p['name']}",
            "",
            f"![{p['name']}](diagrams/process-{pid.replace('_', '-')}.svg)",
            "",
            f"Executable file: [`{pid}.bpmn`](../processes/{pid}.bpmn)",
            "",
            table(
                ["Step", "Who", "Type", "What happens", "Control or rule"],
                [
                    (v[1], "P2P system" if v[0] == "service" and v[2] in PEOPLE else v[2], kind[v[0]], *STEPS[pid][k])
                    for k, v in nodes.items()
                ],
            ),
        ]
    o.append((DOCS / "parts" / "processes-roles.md").read_text(encoding="utf-8"))
    return "\n".join(o)


def tests():
    o = [
        (DOCS / "parts" / "tests-intro.md").read_text(encoding="utf-8"),
        "## Test cases",
        "",
        table(
            ["No.", "Purchase", "ENT", "Shows", "Expected result"],
            [
                (
                    c,
                    s["name"],
                    ENTS.get(s["who"], "FR01") if "need" not in s or "ent_code" not in s["need"] else s["need"]["ent_code"],
                    ", ".join(s["shows"]),
                    expected(s["expect"]),
                )
                for c, s in SCENARIOS.items()
            ],
        ),
        "## Coverage of the brief",
        "",
    ]
    rows = []
    for req, codes in COVERAGE:
        codes = codes.split()
        assert set(codes) <= set(SCENARIOS), req
        rows.append((req, ", ".join(codes)))
    unused = set(SCENARIOS) - {c for _, cs in COVERAGE for c in cs.split()}
    assert not unused, f"scenarios without requirement: {unused}"
    return "\n".join(o + [table(["Requirement", "Test cases"], rows)])


def expected(x):
    names = dict(
        approvers="approvers",
        levels="approval levels",
        tax_codes="tax codes",
        gross="gross",
        tax="tax",
        assets="assets",
        payable_total="payable in total",
        exceptions="exceptions",
        refused="refused invoices",
        blocked="blocked attempts",
        accounts="group accounts",
        deferrals="months of prepaid release",
        self_assessed="self-assessed tax",
        attempts="attempts at PSFT",
        posted_by="posted by",
        received_by="receipt confirmed by",
        invoices="invoices",
        formats="format",
        checked="pages",
        split="cost per department",
    )
    return x["status"] + "".join(
        f"; {names[k]}: {', '.join(map(str, v)) if isinstance(v, list) else f'{v:,.2f}' if isinstance(v, float) or k in ('gross', 'payable_total') else v}"
        for k, v in x.items()
        if k != "status"
    )


def main():
    stale = []
    for name, build in {"03-data-model.md": data_model, "04-processes-and-roles.md": processes, "09-test-cases.md": tests}.items():
        text, f = build().rstrip() + "\n", DOCS / name
        if "--check" in sys.argv:
            stale += [name] if not f.exists() or f.read_text(encoding="utf-8") != text else []
        else:
            f.write_text(text, encoding="utf-8")
    if stale:
        sys.exit("Out of date, run python tools/build_docs.py: " + ", ".join(stale))


if __name__ == "__main__":
    main()
