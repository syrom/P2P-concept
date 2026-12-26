"""Standard purchasing transactions as test data.

Each scenario holds the requisition, the scripted decisions per step, an optional stop point for the
initial data set, and the results the automated tests expect.
"""
from datetime import date, timedelta

from .errors import Denied, Invalid
from .engine import Engine


def line(desc, cat, qty, price, **kw):
    return dict(description=desc, category_code=cat, qty=qty, unit_price=price, **kw)


def item(item_id, qty):
    return dict(item_id=item_id, qty=qty)


OK = dict(accept=True)
# who, need, script (parameters per action; a list gives one entry per occurrence), extra (steps after completion), stop (left open at this step in the initial data)
SCENARIOS = {
    "S01": dict(name="One-off goods, direct expense", shows=["One-off", "Goods", "DPTMT approval", "EU VAT", "Standard invoice", "Automatic posting"], who="camille",
                need=dict(title="Safety vests for the new site", justification="Mandatory protection for visitors", supplier_id="S-SECUR", lines=[line("Safety vest, class 2", "SAFETY", 40, 29.5, local_acct="606330")]),
                expect=dict(status="Complete", approvers=["hugo"], tax_codes=["FR-I20"], posted_by="SYSTEM")),
    "S02": dict(name="Consulting from another EU country", shows=["One-off", "Service", "DPTMT approval", "Reverse charge", "Standard invoice"], who="camille",
                need=dict(title="Study on packaging waste", justification="Preparation of the 2027 site plan", supplier_id="S-BERATER", lines=[line("Expert days", "CONSULT", 15, 1200)]),
                expect=dict(status="Complete", approvers=["hugo"], tax_codes=["FR-RC20"], gross=18000)),
    "S03": dict(name="Laptops from a catalogue, capitalised", shows=["Framework contract", "Catalogue", "Asset", "Automatic order", "EU VAT"], who="camille",
                need=dict(title="Laptops for new colleagues", justification="Ten starters in January", lines=[item("LT-14", 10)]),
                expect=dict(status="Complete", approvers=["hugo"], assets=1, accounts=["218300", "445620", "404000"])),
    "S04": dict(name="Two VAT rates on one invoice", shows=["Framework contract", "Catalogue", "Several VAT rates", "Goods"], who="camille",
                need=dict(title="Books and paper for the training room", justification="Project management course", lines=[item("BOOK-PM", 25), item("PAP-A4", 40)]),
                expect=dict(status="Complete", tax_codes=["FR-I055", "FR-I20"], tax=262.0)),
    "S05": dict(name="Office rent, quarterly", shows=["Long-term contract", "Recurring invoice", "Service", "EU VAT"], who="marc",
                need=dict(title="Office rent Lyon", justification="Renewal of the existing lease for one year", supplier_id="S-IMMO", dptmt_code="FR-OPS", payment_type="RECURRING", ifrs16_scope=True, notice_days=180,
                          plan=(date(2026, 11, 1), 3, 4, 21000), category_code="RENT"),
                expect=dict(status="Running contract", approvers=["hugo", "isabelle"], accounts=["613200", "445660", "401000"])),
    "S06": dict(name="Annual insurance, prepaid", shows=["Long-term contract", "Advance for staggered service", "Prepaid expense", "VAT exempt"], who="sofia",
                need=dict(title="Property insurance 2026/27", justification="Cover for all French sites", supplier_id="S-ASSUR", dptmt_code="FR-FIN", plan=(date(2026, 11, 1), 12, 1, 36000), category_code="INSURANCE"),
                expect=dict(status="Complete", approvers=["philippe"], accounts=["486000", "401000"], deferrals=12)),
    "S07": dict(name="Forklift leasing by direct debit", shows=["Long-term contract", "Direct debit", "Lease review (IFRS 16)", "EU VAT"], who="sofia",
                need=dict(title="Leasing of three forklifts", justification="Replacement of old vehicles", supplier_id="S-LEASE", ent_code="DE01", dptmt_code="DE-OPS", payment_type="DIRECT_DEBIT", mandate_ref="SEPA-DE-0007", ifrs16_scope=True,
                          plan=(date(2026, 11, 1), 1, 36, 1450), category_code="LEASING"),
                expect=dict(status="Running contract", approvers=["anna", "karl"], accounts=["613500", "445660", "401000"], tax_codes=["DE-V19"])),
    "S08": dict(name="Card purchase, supplier charges no tax", shows=["Company card", "US use tax", "Goods", "Automatic posting"], who="mia",
                need=dict(title="Torque wrenches", justification="Maintenance of the loading dock", supplier_id="S-PRAIRIE", payment_type="CARD", lines=[line("Torque wrench", "SAFETY", 4, 180, local_acct="6110")]),
                expect=dict(status="Complete", accounts=["606300", "447100", "467000"], tax_codes=["TX-825"], self_assessed=59.40)),
    "S09": dict(name="Machine with 30 % advance", shows=["Advance payment", "Asset", "Final invoice deducts advance", "EU VAT"], who="lucia",
                need=dict(title="Hydraulic press", justification="The old press failed inspection", supplier_id="S-TALLER", advance_pct=30, lines=[line("Hydraulic press 60 t", "MACHINE", 1, 42000)]),
                expect=dict(status="Complete", approvers=["javier", "philippe"], accounts=["409100", "215400"], assets=1, payable_total=50820)),
    "S10": dict(name="Return and credit note", shows=["Credit note", "Return", "Catalogue", "Goods"], who="camille",
                need=dict(title="Chairs for the meeting room", justification="Replacement of broken chairs", lines=[item("CHAIR-E", 12)]),
                extra=[("return", dict(qtys={"1": 2}, note="Two chairs damaged"))],
                expect=dict(status="Complete", payable_total=2940)),
    "S11": dict(name="Project purchase across entities", shows=["PROJ_CODE approval", "Approvers chosen per requisition", "Cross-entity", "Service"], who="jonas",
                need=dict(title="Interface development for Atlas", justification="Connects the German plant", supplier_id="S-BERATER", coding_basis="PROJ", proj_code="P-ATLAS", approvers=["karl", "karen", "luc"], lines=[line("Developer days", "CONSULT", 30, 1100)]),
                expect=dict(status="Complete", approvers=["isabelle", "karl", "karen", "luc", "philippe"], tax_codes=["DE-V19"])),
    "S12": dict(name="Campaign in Québec", shows=["GST and QST", "PROJ_CODE mandatory", "Foreign currency", "Service"], who="emilie",
                need=dict(title="Launch campaign Montréal", justification="Brand launch in spring", supplier_id="S-AGENCE", proj_code="P-NORTH", lines=[line("Campaign concept and media", "MARKETING", 1, 18500)]),
                expect=dict(status="Complete", approvers=["olivier"], tax_codes=["CA-GST5", "QC-QST"], tax=2770.38)),
    "S13": dict(name="Invoice price above order", shows=["Price tolerance", "Purchaser decision", "Goods"], who="camille",
                need=dict(title="Protective helmets", justification="Renewal after five years", supplier_id="S-SECUR", lines=[line("Safety helmet", "SAFETY", 60, 42)]),
                script=dict(invoice=dict(price_factor=1.08), resolve=dict(OK, reason="Material surcharge agreed by e-mail")), stop="resolve",
                expect=dict(status="Complete", exceptions=["PRICE"])),
    "S14": dict(name="Budget exceeded, extra approval", shows=["Budget check", "Budget override", "DPTMT approval"], who="wei",
                need=dict(title="Refit of the Singapore office", justification="Lease condition from the landlord", supplier_id="S-LION", lines=[line("Office furniture set", "OFFICE", 1, 41000)]), stop="approve:3",
                expect=dict(status="Complete", approvers=["priya", "philippe", "luc"], tax_codes=["SG-T9"])),
    "S15": dict(name="Sourcing event with three offers", shows=["RFQ", "New approval after award", "Asset", "DPTMT approval"], who="camille",
                need=dict(title="Conveyor line for hall 3", justification="Capacity increase of 20 percent", lines=[line("Conveyor line, installed", "MACHINE", 1, 95000)]),
                script=dict(rfq_open=dict(suppliers=["S-CONV", "S-LOGI", "S-FORDER"]), rfq_bids=dict(bids={"S-CONV": ["92500", 70, 58], "S-LOGI": ["98400", 45, 92], "S-FORDER": ["104000", 40, 90]}),
                            rfq_award=dict(supplier_id="S-LOGI", reason="Best overall score, 25 days faster than the cheapest offer")), stop="rfq_award",
                expect=dict(status="Complete", approvers=["hugo", "isabelle", "hugo", "isabelle"], assets=1)),
    "S16": dict(name="Changed bank account on invoice", shows=["Fraud check", "Refused invoice", "Correct invoice follows"], who="camille",
                need=dict(title="First-aid kits", justification="Yearly replacement", supplier_id="S-SECUR", lines=[line("First-aid kit", "SAFETY", 30, 75)]),
                script=dict(invoice=[dict(wrong_iban=True), {}], resolve=dict(accept=False, reason="Supplier confirmed by phone that the account is false")), stop="resolve",
                expect=dict(status="Complete", exceptions=["BANK_MISMATCH"], refused=1)),
    "S17": dict(name="Duplicate invoice", shows=["Duplicate check", "Refused invoice"], who="jonas",
                need=dict(title="Cutting tools", justification="Stock for the first quarter", supplier_id="S-FORDER", lines=[line("Cutting tool set", "SAFETY", 5, 210, local_acct="4985")]),
                extra=[("duplicate", {}), ("resolve", dict(accept=False, reason="Already posted"))],
                expect=dict(status="Complete", exceptions=["DUPLICATE", "QUANTITY"], refused=1)),
    "S18": dict(name="Purchaser tries to order for herself", shows=["Segregation of duties", "Blocked attempt"], who="sofia",
                need=dict(title="Negotiation training", justification="Agreed in the yearly review", supplier_id="S-BUREAU", lines=[line("Training, two days", "CONSULT", 1, 1450)]),
                attempts={"order": "sofia"}, expect=dict(status="Complete", approvers=["philippe"], blocked=1)),
    "S19": dict(name="Rejected requisition", shows=["Rejection", "Budget released"], who="camille",
                need=dict(title="Espresso machine", justification="Team kitchen", supplier_id="S-BUREAU", lines=[line("Espresso machine", "OFFICE", 1, 2400)]),
                script=dict(approve=dict(approve=False, comment="Please use the existing machine on floor 2")), expect=dict(status="Rejected")),
    "S20": dict(name="Substitute approves", shows=["Delegation", "US sales tax", "Catalogue", "Automatic order"], who="mia",
                need=dict(title="Gloves and ladders", justification="New warehouse shift", lines=[item("GLV-50", 6), item("LAD-8", 3)]),
                expect=dict(status="Complete", approvers=["karen"], tax_codes=["TX-825"], tax=125.98)),
    "S21": dict(name="Two deliveries, two invoices", shows=["Partial receipt", "Partial invoice", "Accrual", "Goods"], who="jonas",
                need=dict(title="Work benches", justification="Second assembly line", supplier_id="S-FORDER", lines=[line("Work bench", "SAFETY", 8, 460, local_acct="4985")]),
                script=dict(receive=[dict(share=0.5), dict(share=0.5)]), stop="invoice:2",
                expect=dict(status="Complete", invoices=2, payable_total=4379.2)),
    "S22": dict(name="Budget blocked", shows=["Budget check", "Hard stop"], who="jonas",
                need=dict(title="Second measuring station", justification="Would double inspection speed", supplier_id="S-FORDER", lines=[line("Measuring station", "MACHINE", 1, 98000)]),
                expect=dict(status="Budget blocked")),
    "S23": dict(name="Import from the USA", shows=["Import VAT", "Foreign currency", "Goods"], who="camille",
                need=dict(title="Vibration sensors", justification="Early warning on hall 1 motors", supplier_id="S-SENSOR", lines=[line("Vibration sensor kit", "SAFETY", 20, 310, local_acct="606320")]),
                expect=dict(status="Complete", tax_codes=["FR-IM20"], gross=6200)),
    "S24": dict(name="No tax rule for this purchase", shows=["Tax review", "Accountant decision", "Foreign currency", "Service"], who="lucia",
                need=dict(title="Market study United Kingdom", justification="Possible sales office in 2027", supplier_id="S-LONDON", lines=[line("Market study", "CONSULT", 1, 6400)]),
                script=dict(resolve=dict(OK, rule_id="ES-RC21", reason="Service from outside the EU, place of supply is Spain")), stop="resolve",
                expect=dict(status="Complete", exceptions=["TAX_REVIEW"], tax_codes=["ES-RC21"])),
    "S25": dict(name="Invoice without order", shows=["No order, no payment", "Refused invoice"], who=None, script=dict(resolve=dict(accept=False, reason="No order exists. Please name the person who ordered.")), stop="resolve",
                expect=dict(status="Refused", exceptions=["NO_APPROVAL"], refused=1)),
    "S26": dict(name="Large purchase, three approval levels", shows=["Three approval levels", "Framework contract", "Catalogue", "Asset"], who="camille",
                need=dict(title="Laptops for the new office", justification="Equipment for one hundred workplaces", lines=[item("LT-14", 100)]),
                expect=dict(status="Complete", approvers=["hugo", "isabelle", "philippe"], levels=[1, 2, 3], assets=1)),
    "S27": dict(name="Substitute needs a second person", shows=["Delegation", "Second person", "Two approval levels", "US sales tax", "Goods"], who="mia",
                need=dict(title="Fall protection for the high-bay warehouse", justification="Safety inspection of October", supplier_id="S-LONESTAR", lines=[line("Safety net with frame", "SAFETY", 80, 400)]),
                expect=dict(status="Complete", approvers=["karen", "philippe"], levels=[1, 2])),
    "S28": dict(name="Substitute confirms the receipt", shows=["Receipt by substitute", "Segregation of duties", "Goods"], who="lena",
                need=dict(title="Safety shoes", justification="Yearly replacement for the warehouse team", supplier_id="S-FORDER", lines=[line("Safety shoes", "SAFETY", 20, 85, local_acct="4985")]),
                substitute=dict(task="RECEIPT", delegate_id="jonas", days=30), attempts={"receive": "anna"},
                expect=dict(status="Complete", received_by=["jonas"], blocked=1)),
}
DEFAULTS = dict(approve=dict(approve=True, comment=""), resolve=dict(accept=True, reason="Checked"), receive={}, invoice={}, order={}, post={})


def need_of(e: Engine, need):
    """Turns the short form of a long-term contract into lines and instalments."""
    d = dict(need)
    if d.get("plan"):
        start, months, count, amount = d.pop("plan")
        d["schedule"] = e.schedule(start, months, count, amount)
        cat = d.pop("category_code")
        d["lines"] = [line(d["title"], cat, count, amount)]
    return d


def start(e: Engine, code):
    s = SCENARIOS[code]
    e.tick(days=1)
    if sub := s.get("substitute"):
        period = dict(valid_from=e.now.date(), valid_to=e.now.date() + timedelta(days=sub["days"]))
        if not e.substitute(sub["task"], s["who"]):  # still in place when the scenario is played again
            e.answer_substitute(sub["delegate_id"], e.name_substitute(s["who"], dict(sub, **period)), True)
    if s["who"]:
        return e.submit(s["who"], need_of(e, s["need"]), code)
    from . import ubl
    from decimal import Decimal as D
    sup = e.row("supplier", "supplier_id", "S-LOGI")
    n = int(e.db.next_id("SN")[-4:])
    xml = ubl.build(dict(number=f"LM-{n:05d}", issue_date=e.now.date(), currency="EUR", supplier_name=sup["name"], supplier_tax_id=sup["tax_id"], ent_code="FR01", doc_type="INVOICE", iban=sup["iban"],
                         net=D(980), tax=D(196), lines=[dict(description="Repair of pallet truck", qty=D(1), unit_price=D(980), net=D(980), rate=D(20))]))
    inv = e.intake(xml, "APPROVED_PLATFORM")
    txn = e.row("invoice", "invoice_id", inv)["txn_id"]
    e.db.upd("txn", dict(txn_id=txn), scenario=code)
    return txn


def counter(e, txn, action):
    return int(e.db.state(f"n:{txn}:{action}", 0))


def next_step(e: Engine, txn):
    """Next step of the script: (action, params, open step or None). None when the scenario is complete."""
    s = SCENARIOS.get(e.db.val("SELECT scenario FROM txn WHERE txn_id = ?", txn)) or {}
    nxt = e.next_action(txn)
    done = counter(e, txn, "extra")
    if nxt and nxt.get("later"):
        return None if s else ("invoice", {}, nxt)
    if not nxt:
        extra = s.get("extra", [])
        return (*extra[done], None) if done < len(extra) else None
    p = s.get("script", {}).get(nxt["action"], DEFAULTS.get(nxt["action"], {}))
    if isinstance(p, list):
        p = p[min(counter(e, txn, nxt["action"]), len(p) - 1)]
    extra = s.get("extra", [])
    if done and done < len(extra) and extra[done][0] == nxt["action"]:
        p = extra[done][1]
    return nxt["action"], p, nxt


def advance(e: Engine, txn):
    """Plays one scripted step as the right person. Returns what was done, or None at the end."""
    step = next_step(e, txn)
    if not step:
        return None
    action, params, nxt = step
    s = SCENARIOS.get(e.db.val("SELECT scenario FROM txn WHERE txn_id = ?", txn)) or {}
    params = dict(params)
    if action == "rfq_open" and "suppliers" not in params:
        params["suppliers"] = ["S-CONV", "S-LOGI", "S-FORDER"]
    if action == "rfq_award" and "supplier_id" not in params:
        best = e.bid_scores(nxt["doc"])[0]
        params = dict(supplier_id=best["supplier_id"], reason=f"Highest score ({best['score']})")
    if action == "resolve":
        kinds = {r["kind"] for r in e.db.q("SELECT kind FROM invoice_exception WHERE invoice_id = ? AND status = 'OPEN'", nxt["doc"])} if nxt else set()
        if not s and kinds & {"DUPLICATE", "BANK_MISMATCH", "NO_APPROVAL"}:
            params = dict(accept=False, reason="Not payable")
        if params.get("rule_id") or "TAX_REVIEW" in kinds:
            code = params.get("rule_id")
            ent = e.db.val("SELECT ent_code FROM txn WHERE txn_id = ?", txn)
            params["rule_id"] = e.db.val("""SELECT rule_id FROM tax_rule JOIN ent USING (country) WHERE ent_code = ? AND (tax_code = ? OR (CAST(? AS VARCHAR) IS NULL AND treatment = 'REVERSE_CHARGE')) ORDER BY rule_id LIMIT 1""", ent, code, code)
    ent = e.db.val("SELECT ent_code FROM txn WHERE txn_id = ?", txn)
    if action == "return":
        actor = e.db.val("SELECT requester_id FROM requisition WHERE txn_id = ?", txn)
    elif action == "duplicate" or nxt["role"] == "SUPPLIER":
        actor = "SUPPLIER"
    else:
        actor = e.people_for(nxt, ent, txn)[0]
    tries = s.get("attempts", {})
    if tries.get(action) and not counter(e, txn, "try:" + action):
        e.db.set_state(f"n:{txn}:try:{action}", 1)
        try:
            e.perform(txn, tries[action], action, params)
        except Denied as x:
            e.denied(tries[action], txn, action, str(x))
            return dict(action=action, actor=tries[action], blocked=str(x))
        raise Invalid("The attempt should have been blocked")
    n = counter(e, txn, action)
    e.perform(txn, actor, action, params)
    e.db.set_state(f"n:{txn}:{action}", n + 1)
    extra, done = s.get("extra", []), counter(e, txn, "extra")
    if extra and done < len(extra) and extra[done][0] == action and (nxt is None or done):
        e.db.set_state(f"n:{txn}:extra", done + 1)
    return dict(action=action, actor=actor)


def one(e: Engine, what, *args):
    """One action in its own transaction, then all automatic steps that follow from it."""
    with e.db.tx():
        result = what(e, *args)
    e.flow.settle()
    return result


def play(e: Engine, txn, stop=None):
    """Runs to the end, or until the step 'action' (or its n-th occurrence, 'action:n') is open."""
    for _ in range(60):
        if reached(e, txn, stop) or not one(e, advance, txn):
            return
    raise RuntimeError(f"{txn} does not finish")


def reached(e, txn, stop):
    act, _, nth = (stop or "").partition(":")
    nxt = e.next_action(txn)
    return bool(stop and nxt and nxt["action"] == act and counter(e, txn, act) == int(nth or 1) - 1)


def load_demo(e: Engine, full=False):
    """Initial data set: every scenario once, day by day in parallel. Some stay open so that each role
    finds work; full=True plays all of them to the end (used by the tests)."""
    running = {}
    waiting = list(SCENARIOS)
    try:
        while waiting or running:
            e.same_day = False
            e.tick(days=1)
            e.same_day = True
            for code in waiting[:5]:
                running[one(e, start, code)] = None if full else SCENARIOS[code].get("stop")
            waiting = waiting[5:]
            for txn, stop in list(running.items()):
                if reached(e, txn, stop) or not one(e, advance, txn):
                    running.pop(txn)
        if not full:
            # Two fresh requisitions so that approvers and purchasers have simple cases to try.
            one(e, Engine.submit, "camille", dict(title="Whiteboards for project rooms", justification="Three new rooms", supplier_id="S-BUREAU", lines=[line("Whiteboard 180 x 120", "OFFICE", 3, 260)]))
            t = one(e, Engine.submit, "jonas", dict(title="Calibration of measuring devices", justification="Yearly calibration required by ISO 9001", supplier_id="S-BERATER", lines=[line("Calibration service", "CONSULT", 1, 3900)]))
            play(e, t, "order")
            soon = e.now.date() + timedelta(days=14)
            one(e, Engine.name_substitute, "hugo", dict(task="APPROVAL", delegate_id="isabelle", valid_from=soon, valid_to=soon + timedelta(days=13)))
        one(e, Engine.run_controls)
    finally:
        e.same_day = False
