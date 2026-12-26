"""Requisition, budget, approval, sourcing, order, receipt and contract rules.

Every action is checked for role, entity and segregation of duties, then logged with its BPMN step.
"""
import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal

from .tax import money

D0 = Decimal(0)
R2O, RFQ, RCV, INV, PAY, LTC, SUP = ("requisition_to_order", "sourcing_event", "receive_and_confirm", "invoice_to_voucher",
                                     "post_and_hand_over", "long_term_contract", "supervision")
PAY_NODE = dict(STANDARD="pay_standard", RECURRING="pay_standard", DIRECT_DEBIT="pay_direct_debit", CARD="pay_card")
GENESIS = "0" * 64
CONTROLLER = "luc"  # approves budget overruns; his manager steps in for his own requisitions


class Denied(Exception):
    """The person may not do this. Logged and raised as a finding."""


class Invalid(Exception):
    """The input or the state does not allow this."""


def jdump(x):
    return json.dumps(x, ensure_ascii=False, default=lambda v: float(v) if isinstance(v, Decimal) else str(v))


def event_hash(seq, at, *fields):
    """Same input format as event_hash() in db/postgres_hardening.sql."""
    body = json.dumps(["p2p.event.v1", seq, at.strftime("%Y-%m-%dT%H:%M:%S.%f"), *fields], ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


class Buying:
    same_day = False  # True while the demo data is loaded: several transactions share one day

    def __init__(self, db):
        self.db = db

    # ---- basics ------------------------------------------------------------
    @property
    def now(self) -> datetime:
        return datetime.fromisoformat(self.db.state("now"))

    def tick(self, minutes=7, days=0):
        """Demo clock: every action takes minutes, deliveries and invoices take days, nights and weekends are skipped."""
        if self.same_day:
            days, minutes = 0, 1
        n = self.now + timedelta(days=days, minutes=minutes)
        if days:
            n = n.replace(hour=9, minute=0)
        while n.weekday() > 4 or n.hour >= 18:
            n = (n + timedelta(days=1)).replace(hour=8, minute=0)
        self.db.set_state("now", n.isoformat())
        return n

    def policy(self, key):
        return self.db.val("SELECT num_value FROM policy WHERE policy_key = ?", key)

    def person(self, pid):
        return self.row("person", "person_id", pid)

    def row(self, table, key, value):
        r = self.db.one(f"SELECT * FROM {table} WHERE {key} = ?", value)
        if not r:
            raise Invalid(f"{value or key} does not exist")
        return r

    def eur(self, amount, currency):
        rate = self.db.val("SELECT eur_per_unit FROM fx_rate WHERE currency = ? ORDER BY rate_date DESC LIMIT 1", currency)
        if rate is None:
            raise Invalid(f"No exchange rate for {currency}")
        return money(amount * rate)

    def log(self, actor, role, action, txn=None, doc=None, proc=None, node=None, **detail):
        at = self.tick()
        last = self.db.one("SELECT seq, hash FROM event_log ORDER BY seq DESC LIMIT 1") or dict(seq=0, hash=GENESIS)
        fields = (actor, role, action, txn, doc, proc, node, jdump(detail), last["hash"])
        self.db.ins("event_log", seq=last["seq"] + 1, occurred_at=at, actor_id=actor, actor_role=role, action=action, txn_id=txn, doc_id=doc,
                    process_id=proc, node_id=node, detail=fields[7], prev_hash=last["hash"], hash=event_hash(last["seq"] + 1, at, *fields))

    def sys(self, action, txn, doc, proc, node, **detail):
        self.log("SYSTEM", "SYSTEM", action, txn, doc, proc, node, **detail)

    def alert(self, rule, severity, txn, detail):
        if not self.db.one("SELECT 1 FROM control_alert WHERE rule = ? AND txn_id IS NOT DISTINCT FROM ? AND detail = ?", rule, txn, detail):
            self.db.ins("control_alert", alert_id=self.db.next_id("AL"), rule=rule, severity=severity, txn_id=txn, detail=detail, status="OPEN",
                        reviewed_by=None, conclusion=None, created_at=self.now)

    def need_role(self, actor, role, ent):
        if not self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = ? AND ent_code = ?", actor, role, ent):
            raise Denied(f"{self.person(actor)['name']} does not hold the role {role.lower()} for {ent}")

    def outbox(self, txn, target, typ, ref, payload):
        self.db.ins("outbound_message", message_id=self.db.next_id("MSG"), txn_id=txn, target=target, message_type=typ, ref_id=ref,
                    payload=jdump(payload), status="CONFIRMED", created_at=self.now)

    def default_local(self, ent, group_acct):
        la = self.db.val("SELECT local_acct FROM local_acct WHERE ent_code = ? AND group_acct = ? ORDER BY is_default DESC LIMIT 1", ent, group_acct)
        if la is None:
            raise Invalid(f"No local account in {ent} for group account {group_acct}")
        return la

    # ---- budget ------------------------------------------------------------
    def budget_state(self, budget_id):
        b = self.row("budget", "budget_id", budget_id)
        s = {r["kind"]: r["s"] for r in self.db.q("SELECT kind, SUM(amount_eur) AS s FROM commitment WHERE budget_id = ? GROUP BY kind", budget_id)}
        b.update(requested=s.get("PRE_ENCUMBRANCE", D0), ordered=s.get("ENCUMBRANCE", D0), actual=s.get("ACTUAL", D0))
        b["available"] = b["amount_eur"] - b["requested"] - b["ordered"] - b["actual"]
        return b

    def move(self, budget_id, kind, doc_type, doc_id, amount):
        if budget_id and amount:
            self.db.ins("commitment", commitment_id=self.db.next_id("CM"), budget_id=budget_id, kind=kind, doc_type=doc_type, doc_id=doc_id,
                        amount_eur=amount, created_at=self.now)

    def balance(self, kind, doc_id, budget_id=None):
        return self.db.val("SELECT COALESCE(SUM(amount_eur), 0) FROM commitment WHERE kind = ? AND doc_id = ? AND (budget_id = ? OR CAST(? AS VARCHAR) IS NULL)", kind, doc_id, budget_id, budget_id)

    def budget_of_year(self, budget_id, year):
        """The same budget owner in another fiscal year, None when that budget is not open yet."""
        return self.db.val("SELECT n.budget_id FROM budget b JOIN budget n USING (dimension, code) WHERE b.budget_id = ? AND n.fiscal_year = ?", budget_id, year)

    # ---- approval route ----------------------------------------------------
    def limit(self, pid):
        day = self.now.date()
        return self.db.val("""SELECT MAX(limit_eur) FROM approval_limit WHERE person_id = ? AND valid_from <= ?
                              AND (valid_to IS NULL OR valid_to >= ?)""", pid, day, day) or D0

    def climb(self, start, amount, requester):
        """Managers from start upwards until one other than the requester has a sufficient limit."""
        out, p = [], start
        while p:
            if p != requester:
                out.append(p)
                if self.limit(p) >= amount:
                    return out
            p = self.person(p)["manager_id"]
        raise Invalid("No manager in the reporting line has a sufficient approval limit")

    def acting(self, approver, requester):
        day = self.now.date()
        d = self.db.val("SELECT delegate_id FROM delegation WHERE delegator_id = ? AND valid_from <= ? AND valid_to >= ?", approver, day, day)
        return d if d and d != requester else approver

    def route(self, basis, dptmt, proj, runtime, amount, requester, over_budget):
        """List of (approver, acting, basis). Nobody appears twice and never the requester."""
        steps = []
        if basis == "PROJ":
            owner = self.row("project", "proj_code", proj)["owner_id"]
            if owner == requester:
                owner = self.person(requester)["manager_id"]
            steps.append((owner, "PROJECT_OWNER"))
            allowed = {r["person_id"] for r in self.db.q("SELECT person_id FROM project_approver WHERE proj_code = ?", proj)}
            for p in runtime or []:
                if p not in allowed:
                    raise Invalid(f"{p} is not a possible approver for {proj}")
                steps.append((p, "PROJECT_RUNTIME"))
            if max(self.limit(p) for p, _ in steps if p != requester) < amount:
                steps.append((self.climb(owner, amount, requester)[-1], "LIMIT_HOLDER"))
        else:
            start = self.row("dptmt", "dptmt_code", dptmt)["manager_id"]
            steps += [(p, "DPTMT_HIERARCHY") for p in self.climb(start, amount, requester)]
        if over_budget:
            steps.append((CONTROLLER if requester != CONTROLLER else self.person(CONTROLLER)["manager_id"], "BUDGET_OVERRIDE"))
        seen, out = set(), []
        for p, b in steps:
            act = self.acting(p, requester)
            if p == requester or (act in seen and b != "BUDGET_OVERRIDE"):
                continue
            seen.add(act)
            out.append((p, act, b))
        return out

    # ---- requisition -------------------------------------------------------
    def coded_lines(self, ent, currency, raw):
        """Checks lines, derives accounts and returns (lines, framework contract or None)."""
        lines, sources = [], set()
        for i, l in enumerate(raw, 1):
            cur = currency
            if l.get("item_id"):
                item = self.db.one("""SELECT i.*, c.contract_id, k.supplier_id FROM catalogue_item i JOIN catalogue c USING (catalogue_id)
                                      JOIN contract k USING (contract_id) WHERE item_id = ?""", l["item_id"])
                if not item:
                    raise Invalid(f"Catalogue item {l['item_id']} does not exist")
                l = dict(l, description=item["name"], category_code=item["category_code"], unit=item["unit"], unit_price=item["price"])
                cur = item["currency"]
                sources.add((item["contract_id"], item["supplier_id"], cur))
            else:
                sources.add(None)
            cat = self.row("category", "category_code", l.get("category_code"))
            try:
                qty, price = Decimal(str(l["qty"])), Decimal(str(l["unit_price"]))
                valid = qty.is_finite() and price.is_finite() and qty > 0 and price >= 0
            except (ArithmeticError, KeyError):
                valid = False
            if not valid or not (l.get("description") or "").strip():
                raise Invalid(f"Line {i} needs a description, a quantity above zero and a price")
            ga = cat["group_acct"]
            if cat["treatment"] == "ASSET" and self.eur(price, cur) < self.policy("ASSET_MIN_EUR"):
                ga = "606300"  # low-value items go straight to P&L
            la = l.get("local_acct") or self.default_local(ent["ent_code"], ga)
            if not self.db.one("SELECT 1 FROM local_acct WHERE ent_code = ? AND local_acct = ? AND group_acct = ?", ent["ent_code"], la, ga):
                raise Invalid(f"Local account {la} does not belong to group account {ga} in {ent['ent_code']}")
            lines.append(dict(line_no=i, description=l["description"].strip(), category_code=cat["category_code"], item_id=l.get("item_id"), qty=qty,
                              unit=l.get("unit") or "each", unit_price=price, net_amount=money(qty * price), group_acct=ga, local_acct=la))
        if len(sources) > 1:
            raise Invalid("Order catalogue items of one contract at a time")
        return lines, sources.pop()

    def prepare(self, actor, d):
        """Validates a requisition, fills accounts and finds the approvers. Used for the preview and for submitting."""
        ent = self.row("ent", "ent_code", d.get("ent_code") or self.person(actor)["ent_code"])
        plan = d.get("schedule")
        self.need_role(actor, "PURCHASER" if plan else "REQUESTER", ent["ent_code"])
        if not (d.get("title") or "").strip() or not (d.get("justification") or "").strip():
            raise Invalid("Title and business reason are required")
        proj, basis = d.get("proj_code") or None, d.get("coding_basis") or "DPTMT"
        if ent["proj_code_mandatory"] and not proj:
            raise Invalid(f"{ent['ent_code']} requires a PROJ_CODE on every requisition")
        if basis == "PROJ" and not proj:
            raise Invalid("Choose a PROJ_CODE for approval by project")
        if basis not in ("DPTMT", "PROJ"):
            raise Invalid("Unknown approval basis")
        dptmt = d.get("dptmt_code") or self.person(actor)["dptmt_code"]
        if self.row("dptmt", "dptmt_code", dptmt)["ent_code"] != ent["ent_code"]:
            raise Invalid(f"Department {dptmt} does not belong to {ent['ent_code']}")
        if proj and not self.row("project", "proj_code", proj)["active"]:
            raise Invalid(f"{proj} is closed")
        if not d.get("lines"):
            raise Invalid("Add at least one line")
        supplier = self.row("supplier", "supplier_id", d["supplier_id"]) if d.get("supplier_id") else None
        currency = d.get("currency") or (supplier or ent)["currency"]
        lines, framework = self.coded_lines(ent, currency, d["lines"])
        contract_id = None
        total = sum(l["net_amount"] for l in lines)
        if framework:
            contract_id, sid, currency = framework
            supplier = self.row("supplier", "supplier_id", sid)
            k = self.row("contract", "contract_id", contract_id)
            if not k["start_date"] <= self.now.date() <= k["end_date"]:
                raise Invalid(f"Framework contract {contract_id} has expired")
            used = self.db.val("""SELECT COALESCE(SUM(total_net), 0) FROM requisition WHERE contract_id = ?
                                  AND status NOT IN ('REJECTED', 'BUDGET_BLOCKED')""", contract_id)
            if used + total > k["ceiling_amount"]:
                raise Invalid(f"Framework contract {contract_id} has only {k['ceiling_amount'] - used:,.2f} {currency} left")
        total_eur = self.eur(total, currency)
        year = self.now.year
        budget_eur = self.eur(sum((s["net_amount"] for s in plan if s["due_date"].year == year), D0), currency) if plan else total_eur
        dim, code = ("PROJ", proj) if basis == "PROJ" else ("DPTMT", dptmt)
        bid = self.db.val("SELECT budget_id FROM budget WHERE dimension = ? AND code = ? AND fiscal_year = ?", dim, code, year)
        state = self.budget_state(bid) if bid else None
        if not state:
            result = "NO_BUDGET"
        elif state["available"] >= budget_eur:
            result = "OK"
        else:
            result = "BLOCKED" if state["overrun_policy"] == "BLOCK" else "OVER"
        channel = "LONG_TERM" if plan else "CATALOGUE" if framework else "ONE_OFF"
        needs_rfq = channel == "ONE_OFF" and total_eur >= self.policy("RFQ_THRESHOLD_EUR")
        if not supplier and not needs_rfq:
            raise Invalid("Choose a supplier. Only purchases above the sourcing threshold get one through a sourcing event.")
        payment = d.get("payment_type") or "STANDARD"
        if payment not in PAY_NODE:
            raise Invalid(f"Unknown payment type {payment}")
        try:
            advance = Decimal(str(d.get("advance_pct") or 0))
        except ArithmeticError:
            advance = Decimal(-1)
        if not 0 <= advance < 100:
            raise Invalid("The advance must be between 0 and 99 percent")
        steps = [] if result == "BLOCKED" else self.route(basis, dptmt, proj, d.get("approvers"), total_eur, actor, result != "OK")
        head = dict(ent_code=ent["ent_code"], requester_id=actor, title=d["title"].strip(), justification=d["justification"].strip(), channel=channel,
                    coding_basis=basis, dptmt_code=dptmt, proj_code=proj, supplier_id=supplier and supplier["supplier_id"], contract_id=contract_id,
                    currency=currency, total_net=total, total_eur=total_eur, payment_type=payment, advance_pct=advance, budget_id=bid, budget_result=result)
        return dict(head=head, lines=lines, steps=steps, budget=state, budget_eur=budget_eur, needs_rfq=needs_rfq)

    def submit(self, actor, d, scenario=None):
        p = self.prepare(actor, d)
        h = p["head"]
        long_term = h["channel"] == "LONG_TERM"
        txn, pr = self.db.next_id("T"), self.db.next_id("PR")
        self.db.ins("txn", txn_id=txn, title=h["title"], ent_code=h["ent_code"], scenario=scenario, created_at=self.now)
        if long_term:
            h["contract_id"] = self.new_contract(actor, d, h)
        blocked = h["budget_result"] == "BLOCKED"
        self.db.ins("requisition", pr_id=pr, txn_id=txn, **h, status="BUDGET_BLOCKED" if blocked else "PENDING_APPROVAL", created_at=self.now)
        for l in p["lines"]:
            self.db.ins("requisition_line", pr_id=pr, **l)
        if long_term:
            self.log(actor, "PURCHASER", "Contract terms recorded", txn, h["contract_id"], LTC, "draft_contract", total=h["total_net"], currency=h["currency"])
        else:
            self.log(actor, "REQUESTER", "Requisition submitted", txn, pr, R2O, "capture", total=h["total_net"], currency=h["currency"])
            self.sys("Budget checked", txn, pr, R2O, "check_budget", result=h["budget_result"], available_eur=p["budget"] and p["budget"]["available"])
        if blocked:
            if long_term:
                self.db.upd("contract", dict(contract_id=h["contract_id"]), status="ENDED")
            self.sys("Stopped: budget exceeded", txn, pr, LTC if long_term else R2O, "end_declined" if long_term else "end_blocked")
            return txn
        self.move(h["budget_id"], "PRE_ENCUMBRANCE", "PR", pr, p["budget_eur"])
        self.write_route(txn, pr, 1, p["steps"], not long_term)
        return txn

    def write_route(self, txn, pr, rnd, steps, log):
        for i, (who, act, basis) in enumerate(steps, 1):
            self.db.ins("approval_step", step_id=self.db.next_id("AS"), pr_id=pr, round=rnd, seq=i, approver_id=who, acting_id=act, basis=basis,
                        status="PENDING" if i == 1 else "WAITING", decided_at=None, comment=None)
        if log:
            names = [f"{self.person(a)['name']} ({b.replace('_', ' ').lower()})" for _, a, b in steps]
            self.sys("Approval route built", txn, pr, R2O, "build_route", route=names, round=rnd)

    def decide(self, actor, txn, approve, comment=""):
        pr = self.row("requisition", "txn_id", txn)
        pid = pr["pr_id"]
        step = self.db.one("SELECT * FROM approval_step WHERE pr_id = ? AND status = 'PENDING'", pid)
        if not step:
            raise Invalid("Nothing is waiting for approval")
        if actor == pr["requester_id"]:
            raise Denied("Requesters cannot approve their own requisition")
        if actor != step["acting_id"]:
            raise Denied(f"This approval belongs to {self.person(step['acting_id'])['name']}")
        if not approve and not (comment or "").strip():
            raise Invalid("Give a reason for the rejection")
        long_term = pr["channel"] == "LONG_TERM"
        proc, node = (LTC, "approve_contract") if long_term else (R2O, "approve")
        self.db.upd("approval_step", dict(step_id=step["step_id"]), status="APPROVED" if approve else "REJECTED", decided_at=self.now, comment=comment or None)
        info = dict(comment=comment or None, basis=step["basis"])
        if step["acting_id"] != step["approver_id"]:
            info["substitute_for"] = self.person(step["approver_id"])["name"]
        self.log(actor, "APPROVER", "Approved" if approve else "Rejected", txn, pid, proc, node, **info)
        if not approve:
            self.db.con.execute("UPDATE approval_step SET status = 'CANCELLED' WHERE pr_id = ? AND status = 'WAITING'", [pid])
            self.db.upd("requisition", dict(pr_id=pid), status="REJECTED")
            self.move(pr["budget_id"], "PRE_ENCUMBRANCE", "PR", pid, -self.balance("PRE_ENCUMBRANCE", pid))
            if long_term:
                self.db.upd("contract", dict(contract_id=pr["contract_id"]), status="ENDED")
                self.sys("Contract declined, reservation released", txn, pr["contract_id"], LTC, "end_declined")
            else:
                self.sys("Budget reservation released", txn, pid, R2O, "release")
                self.sys("Requester informed", txn, pid, R2O, "end_rejected")
            return
        nxt = self.db.one("SELECT step_id FROM approval_step WHERE pr_id = ? AND status = 'WAITING' ORDER BY seq LIMIT 1", pid)
        if nxt:
            self.db.upd("approval_step", nxt, status="PENDING")
        else:
            self.after_approval(txn, pr)

    def after_approval(self, txn, pr):
        pid = pr["pr_id"]
        if pr["channel"] == "LONG_TERM":
            cid = pr["contract_id"]
            self.db.upd("requisition", dict(pr_id=pid), status="ORDERED")
            self.db.upd("contract", dict(contract_id=cid), status="ACTIVE")
            amount = self.balance("PRE_ENCUMBRANCE", pid)
            self.move(pr["budget_id"], "PRE_ENCUMBRANCE", "PR", pid, -amount)
            for y in self.db.q("SELECT EXTRACT(YEAR FROM due_date) AS y, SUM(net_amount) AS s FROM contract_schedule WHERE contract_id = ? GROUP BY 1 ORDER BY 1", cid):
                self.move(self.budget_of_year(pr["budget_id"], int(y["y"])), "ENCUMBRANCE", "CONTRACT", cid, self.eur(y["s"], pr["currency"]))
            n = self.db.val("SELECT COUNT(*) FROM contract_schedule WHERE contract_id = ?", cid)
            self.sys("Contract active, instalments planned", txn, cid, LTC, "plan", instalments=n)
        elif pr["channel"] == "CATALOGUE":
            self.db.upd("requisition", dict(pr_id=pid), status="APPROVED")
            self.create_po(txn, None)
        elif pr["total_eur"] >= self.policy("RFQ_THRESHOLD_EUR") and not self.db.one("SELECT 1 FROM rfq WHERE pr_id = ?", pid):
            self.db.upd("requisition", dict(pr_id=pid), status="SOURCING")
            self.sys("Sourcing required above threshold", txn, pid, RFQ, "start_rfq", threshold_eur=self.policy("RFQ_THRESHOLD_EUR"))
        else:
            self.db.upd("requisition", dict(pr_id=pid), status="APPROVED")

    # ---- sourcing ----------------------------------------------------------
    def buyer(self, actor, pr):
        self.need_role(actor, "PURCHASER", pr["ent_code"])
        if actor == pr["requester_id"]:
            raise Denied("Requesters cannot source or order their own requisition")

    def rfq_open(self, actor, txn, suppliers, days=10):
        pr = self.row("requisition", "txn_id", txn)
        self.buyer(actor, pr)
        suppliers = list(dict.fromkeys(suppliers))
        if len(suppliers) < 3:
            raise Invalid("Invite at least three suppliers")
        rid = self.db.next_id("RFQ")
        self.db.ins("rfq", rfq_id=rid, pr_id=pr["pr_id"], buyer_id=actor, due_date=self.now.date() + timedelta(days=int(days)), status="OPEN",
                    awarded_supplier_id=None, award_reason=None)
        for s in suppliers:
            self.row("supplier", "supplier_id", s)
            self.db.ins("rfq_bid", rfq_id=rid, supplier_id=s, net_amount=None, delivery_days=None, quality_score=None)
        self.log(actor, "PURCHASER", "Bidders and deadline chosen", txn, rid, RFQ, "prepare_rfq", bidders=suppliers)
        self.sys("Invitations sent", txn, rid, RFQ, "invite")

    def rfq_bids(self, txn, bids=None):
        """Simulated supplier side: offers arrive."""
        pr = self.row("requisition", "txn_id", txn)
        rid = self.db.val("SELECT rfq_id FROM rfq WHERE pr_id = ? AND status = 'OPEN'", pr["pr_id"])
        self.tick(days=5)
        for i, b in enumerate(self.db.q("SELECT supplier_id FROM rfq_bid WHERE rfq_id = ? ORDER BY supplier_id", rid)):
            sid, j = b["supplier_id"], i % 3
            net, days, q = (bids or {}).get(sid) or (money(pr["total_net"] * Decimal(["0.97", "1.02", "1.06"][j])), [40, 28, 21][j], [78, 84, 90][j])
            self.db.con.execute("UPDATE rfq_bid SET net_amount = ?, delivery_days = ?, quality_score = ? WHERE rfq_id = ? AND supplier_id = ?",
                                [Decimal(net), days, q, rid, sid])
            self.log(sid, "SUPPLIER", "Offer received", txn, rid, RFQ, "submit_bid", net=net, delivery_days=days)
        self.db.upd("rfq", dict(rfq_id=rid), status="BIDS_IN")

    def bid_scores(self, rfq_id):
        """Weighted comparison: price 60, delivery 20, quality 20. A proposal only; the purchaser decides."""
        bids = self.db.q("SELECT b.*, s.name FROM rfq_bid b JOIN supplier s USING (supplier_id) WHERE rfq_id = ?", rfq_id)
        done = [b for b in bids if b["net_amount"]]
        for b in done:
            price = float(min(x["net_amount"] for x in done) / b["net_amount"])
            delivery = min(x["delivery_days"] for x in done) / b["delivery_days"]
            b["score"] = round(60 * price + 20 * delivery + 0.2 * b["quality_score"], 1)
        return sorted(bids, key=lambda b: -b.get("score", 0))

    def rfq_award(self, actor, txn, supplier_id, reason):
        pr = self.row("requisition", "txn_id", txn)
        pid = pr["pr_id"]
        self.buyer(actor, pr)
        rid = self.db.val("SELECT rfq_id FROM rfq WHERE pr_id = ? AND status = 'BIDS_IN'", pid)
        bid = self.db.one("SELECT * FROM rfq_bid WHERE rfq_id = ? AND supplier_id = ?", rid, supplier_id)
        if not bid or not (reason or "").strip():
            raise Invalid("Choose a bidder and give a reason for the award")
        self.db.upd("rfq", dict(rfq_id=rid), status="AWARDED", awarded_supplier_id=supplier_id, award_reason=reason.strip())
        self.log(actor, "PURCHASER", "Offers compared, winner chosen", txn, rid, RFQ, "evaluate", supplier=supplier_id, reason=reason)
        self.sys("Award recorded", txn, rid, RFQ, "record_award", net=bid["net_amount"])
        old, new = pr["total_net"], bid["net_amount"]
        rest, lines = new, self.db.q("SELECT * FROM requisition_line WHERE pr_id = ? ORDER BY line_no", pid)
        for l in lines:
            net = rest if l is lines[-1] else money(l["net_amount"] * new / old)
            rest -= net
            self.db.upd("requisition_line", dict(pr_id=pid, line_no=l["line_no"]), net_amount=net, unit_price=money(net / l["qty"]))
        new_eur, approved_eur = self.eur(new, pr["currency"]), pr["total_eur"]
        self.move(pr["budget_id"], "PRE_ENCUMBRANCE", "PR", pid, new_eur - approved_eur)
        again = new_eur > approved_eur
        self.db.upd("requisition", dict(pr_id=pid), supplier_id=supplier_id, total_net=new, total_eur=new_eur, status="PENDING_APPROVAL" if again else "APPROVED")
        if again:
            over = bool(pr["budget_id"]) and self.budget_state(pr["budget_id"])["available"] < 0
            runtime = [r["approver_id"] for r in self.db.q("""SELECT approver_id FROM approval_step WHERE pr_id = ? AND round = 1
                                                              AND basis = 'PROJECT_RUNTIME' ORDER BY seq""", pid)]
            steps = self.route(pr["coding_basis"], pr["dptmt_code"], pr["proj_code"], runtime, new_eur, pr["requester_id"], over)
            self.write_route(txn, pid, 2, steps, True)

    # ---- order and receipt -------------------------------------------------
    def place_order(self, actor, txn):
        pr = self.row("requisition", "txn_id", txn)
        self.buyer(actor, pr)
        self.log(actor, "PURCHASER", "Order checked and placed", txn, pr["pr_id"], R2O, "place_order", supplier=pr["supplier_id"])
        self.create_po(txn, actor)

    def create_po(self, txn, buyer):
        pr = self.row("requisition", "txn_id", txn)
        pid = pr["pr_id"]
        s = self.row("supplier", "supplier_id", pr["supplier_id"])
        po = self.db.next_id("PO")
        self.db.ins("purchase_order", po_id=po, txn_id=txn, pr_id=pid, ent_code=pr["ent_code"], supplier_id=s["supplier_id"], buyer_id=buyer,
                    currency=pr["currency"], total_net=pr["total_net"], payment_type=pr["payment_type"], payment_terms_days=s["payment_terms_days"],
                    advance_pct=pr["advance_pct"], status="SENT", sent_at=self.now)
        copy = ("line_no", "description", "category_code", "qty", "unit", "unit_price", "net_amount", "group_acct", "local_acct")
        for l in self.db.q("SELECT * FROM requisition_line WHERE pr_id = ? ORDER BY line_no", pid):
            self.db.ins("po_line", po_id=po, **{k: l[k] for k in copy}, qty_received=D0, qty_invoiced=D0)
        self.db.upd("requisition", dict(pr_id=pid), status="ORDERED")
        self.move(pr["budget_id"], "PRE_ENCUMBRANCE", "PR", pid, -self.balance("PRE_ENCUMBRANCE", pid))
        self.move(pr["budget_id"], "ENCUMBRANCE", "PO", po, pr["total_eur"])
        self.outbox(txn, "SUPPLIER", "ORDER_" + s["order_channel"], po, dict(order=po, supplier=s["name"], total=pr["total_net"], currency=pr["currency"]))
        self.sys("Order created and sent", txn, po, R2O, "create_po", channel=s["order_channel"], automatic=buyer is None)
        self.sys("Order complete", txn, po, R2O, "end_ordered")

    def receive(self, actor, txn, qtys=None, share=None, note=None, returned=False):
        """Quantities per line; without quantities everything open (or a share of the order) is received."""
        po = self.row("purchase_order", "txn_id", txn)
        if actor != self.row("requisition", "txn_id", txn)["requester_id"]:
            raise Denied("Only the requester confirms the receipt")
        rec = {}
        for l in self.db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", po["po_id"]):
            left = l["qty"] - l["qty_received"]
            if qtys is not None:
                try:
                    q = Decimal(str(qtys.get(str(l["line_no"])) or 0))
                except ArithmeticError as e:
                    raise Invalid("Quantities must be numbers") from e
            else:
                q = left if share is None else (l["qty"] * Decimal(str(share))).quantize(Decimal("0.001"))
            if not q.is_finite() or q > left or q < (-l["qty_received"] if returned else 0):
                raise Invalid(f"Line {l['line_no']}: at most {(l['qty_received'] if returned else left):.0f} possible")
            if q:
                rec[l["line_no"]] = q
        if not rec:
            raise Invalid("Enter a quantity")
        self.tick(days=1)
        rid = self.db.next_id("GR")
        if not returned:
            self.log(po["supplier_id"], "SUPPLIER", "Delivered", txn, po["po_id"], RCV, "deliver")
        self.db.ins("receipt", receipt_id=rid, po_id=po["po_id"], received_by=actor, received_at=self.now, note=note)
        for n, q in rec.items():
            self.db.ins("receipt_line", receipt_id=rid, line_no=n, qty=q)
            self.db.con.execute("UPDATE po_line SET qty_received = qty_received + ? WHERE po_id = ? AND line_no = ?", [q, po["po_id"], n])
        self.log(actor, "REQUESTER", "Goods returned" if returned else "Receipt confirmed", txn, rid, RCV, "confirm", quantities=rec, note=note)
        full = not self.db.one("SELECT 1 FROM po_line WHERE po_id = ? AND qty_received < qty", po["po_id"])
        self.db.upd("purchase_order", dict(po_id=po["po_id"]), status="RECEIVED" if full else "PARTLY_RECEIVED")
        self.sys("Order and accrual updated", txn, po["po_id"], RCV, "update_order", complete=full)
        if full:
            self.sys("Fully received", txn, po["po_id"], RCV, "end_received")

    # ---- long-term contracts -----------------------------------------------
    def new_contract(self, actor, d, h):
        cid, plan = self.db.next_id("K"), d["schedule"]
        self.db.ins("contract", contract_id=cid, contract_type="LONG_TERM", title=h["title"], ent_code=h["ent_code"], supplier_id=h["supplier_id"],
                    owner_id=actor, category_code=d["lines"][0]["category_code"], dptmt_code=h["dptmt_code"], currency=h["currency"],
                    ceiling_amount=h["total_net"], start_date=plan[0]["service_from"], end_date=plan[-1]["service_to"],
                    notice_days=int(d.get("notice_days") or 90), payment_type=h["payment_type"], mandate_ref=d.get("mandate_ref") or None,
                    ifrs16_scope=bool(d.get("ifrs16_scope")), status="DRAFT")
        for i, s in enumerate(plan, 1):
            self.db.ins("contract_schedule", contract_id=cid, seq=i, **s, status="PLANNED", invoice_id=None)
        return cid

    @staticmethod
    def schedule(start: date, months_each: int, count: int, amount):
        """Equal instalments, due on the first day of each service period."""
        def add(m):
            y, m0 = divmod(start.month - 1 + m, 12)
            return date(start.year + y, m0 + 1, 1)
        return [dict(due_date=add(i * months_each), service_from=add(i * months_each), service_to=add((i + 1) * months_each) - timedelta(days=1),
                     net_amount=money(amount)) for i in range(count)]
