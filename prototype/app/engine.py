"""Invoice, tax, posting, hand-over, catalogue and supervision rules on top of the buying rules."""

import hashlib
import json
import re
from datetime import timedelta
from decimal import Decimal

from . import einvoice, psft, tax
from .buying import FND, GENESIS, INV, PAY, PAY_NODE, R2O, RCV, RFQ, SEAL, SUP, Buying, event_hash, jdump, merkle, text_hash
from .contracts import D0, LTC, number
from .costs import CLOSED, spread
from .early_end import EarlyEnd
from .errors import Denied, Invalid
from .follow_up import FollowUp
from .pagewriter import page, scan
from .paper import PAP, Paper
from .seed import SENDS
from .substitutes import SUB
from .tax import money

NEVER_ACCEPT = {"DUPLICATE", "BANK_MISMATCH", "NO_APPROVAL"}
PAY_TEXT = {
    "pay_standard": "Voucher prepared for the pay cycle",
    "pay_direct_debit": "Voucher marked as direct debit",
    "pay_card": "Cleared against card account",
    "pay_advance": "Advance booked for later deduction",
    "pay_credit": "Credit note offset against payables",
}
STATUS = {
    "approve": "In approval",
    "rfq_open": "Sourcing",
    "rfq_bids": "Sourcing",
    "rfq_award": "Sourcing",
    "order": "To order",
    "receive": "Awaiting receipt",
    "invoice": "Awaiting invoice",
    "check": "Invoice to check",
    "resolve": "Invoice exception",
    "post": "Invoice to release",
    "system": "Being processed",
    "resend": "Voucher refused by PSFT",
    "confirm_use": "Service to confirm",
}
CLOSED_TEXT = {"REJECTED": "Rejected", "SENT_BACK": "Sent back", "WITHDRAWN": "Withdrawn", "BUDGET_BLOCKED": "Budget blocked"}


def plain(number):
    return re.sub(r"[^A-Za-z0-9]", "", number or "").upper()


class Engine(Paper, EarlyEnd, FollowUp, Buying):
    def caller(self, process, v):
        """The process and step that wait for the end of this process, or None."""
        if process == RFQ:
            return R2O, "sourcing"
        if process == PAY:
            return INV, "hand_over"
        if process == INV and self.row("invoice", "invoice_id", v["invoiceId"])["contract_seq"]:
            return LTC, "invoice"
        return None

    # ---- supplier side (simulated) -----------------------------------------
    def supplier_invoice(
        self, txn, kind="INVOICE", price_factor=1, wrong_iban=False, tax_rate=None, settle=None, sends=None, leaves_out=()
    ):
        """Builds the document a supplier would send, in the format of that supplier, then sends it through the normal intake.
        sends: PDF or SCAN for an invoice without embedded data. leaves_out: details missing on that page."""
        pr = self.row("requisition", "txn_id", txn)
        po = self.db.one("SELECT * FROM purchase_order WHERE txn_id = ?", txn)
        ent, s = self.row("ent", "ent_code", pr["ent_code"]), self.row("supplier", "supplier_id", pr["supplier_id"])
        factor = Decimal(str(price_factor))
        self.tick(days=1)
        doc = dict(
            number=f"{s['supplier_id'][2:6]}-{self.now:%y%m}-{self.db.next_id('SN')[-3:]}",
            issue_date=self.now.date(),
            currency=pr["currency"],
            supplier_name=s["name"],
            supplier_tax_id=s["tax_id"],
            ent_code=ent["ent_code"],
            buyer_name=ent["name"],
            buyer_tax_id=ent["tax_id"],
            doc_type=kind,
            ibans=[x for x in ["FR76 9999 9999 9999 9999 9999 999" if wrong_iban else s["iban"]] if x],
        )
        lines = []

        def add(cat_code, description, qty, price, po_line_no=None, net=None):
            net = money(qty * price) if net is None else net
            cat = self.row("category", "category_code", cat_code)
            rules = tax.rules_for(self.db, ent, self.place(ent, cat, pr), s, cat, self.now.date())
            shown = [x for x in tax.compute(rules, net, s) if x["treatment"] not in tax.SELF_ASSESSED]
            rate, amount = sum((x["rate"] for x in shown), D0), sum((x["tax_amount"] for x in shown), D0)
            if tax_rate is not None:
                rate = Decimal(str(tax_rate))
                amount = money(net * rate / 100)
            category = {"REVERSE_CHARGE": "AE", "ACQUISITION": "K", "IMPORT": "G", "EXEMPT": "E"}.get(
                rules[0]["treatment"] if rules else None, "S" if rate else "E"
            )
            lines.append(
                dict(
                    description=description,
                    qty=qty,
                    unit_price=price,
                    net=net,
                    rate=rate,
                    tax=amount,
                    po_line_no=po_line_no,
                    category=category if not rate else "S",
                )
            )

        if po:
            doc["order_ref"] = po["po_id"]
            for l in self.db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", po["po_id"]):
                if kind == "ADVANCE":
                    add(
                        l["category_code"],
                        f"Advance {po['advance_pct']:.0f} % on {l['description']}",
                        Decimal(1),
                        money(l["net_amount"] * po["advance_pct"] / 100),
                        l["line_no"],
                    )
                    continue
                qty = (l["qty_received"] - l["qty_invoiced"]) * (-1 if kind == "CREDIT_NOTE" else 1)
                if qty > 0:
                    whole = qty == l["qty"] and factor == 1  # keeps awarded totals exact
                    add(
                        l["category_code"],
                        l["description"],
                        qty,
                        money(l["unit_price"] * factor),
                        l["line_no"],
                        l["net_amount"] if whole else None,
                    )
            if kind == "CREDIT_NOTE":
                doc["corrects"] = self.db.val(
                    "SELECT supplier_invoice_no FROM invoice WHERE txn_id = ? AND doc_type = 'INVOICE' AND status = 'POSTED' LIMIT 1", txn
                )
            if kind == "INVOICE":
                for adv in self.open_advances(txn):
                    for l in self.db.q("SELECT * FROM invoice_line WHERE invoice_id = ? ORDER BY line_no", adv["invoice_id"]):
                        add(
                            l["category_code"],
                            f"Less advance invoice {adv['supplier_invoice_no']}",
                            Decimal(-1),
                            l["net_amount"],
                            net=-l["net_amount"],
                        )
        else:
            k = self.row("contract", "contract_id", pr["contract_id"])
            n = self.planned(k["contract_id"])
            doc["contract_ref"] = k["contract_id"]
            if settle is not None:  # correction of the last posted instalment
                last = self.db.one(
                    "SELECT s.*, supplier_invoice_no AS no FROM contract_schedule s JOIN invoice i USING (invoice_id) WHERE s.contract_id = ? ORDER BY seq DESC LIMIT 1",
                    k["contract_id"],
                )
                if not last or not settle:
                    raise Invalid("There is no posted instalment to correct")
                doc.update(
                    period=(last["service_from"], last["service_to"]),
                    doc_type="CREDIT_NOTE" if settle < 0 else "INVOICE",
                    corrects=last["no"] if settle < 0 else None,
                )
                add(
                    k["category_code"],
                    f"{k['title']}, correction {last['service_from']} to {last['service_to']}",
                    Decimal(1),
                    money(abs(settle)),
                )
            else:
                doc.update(
                    issue_date=max(n["due_date"], self.now.date()), period=(n["service_from"], n["service_to"])
                )  # future instalments are invoiced ahead, the demo clock stays
                add(
                    k["category_code"],
                    f"{k['title']}, {n['service_from']} to {n['service_to']}",
                    Decimal(1),
                    money(n["net_amount"] * factor),
                )
        if not lines:
            raise Invalid("Nothing is left to invoice")
        doc.update(lines=lines, net=sum(l["net"] for l in lines), tax=sum(l["tax"] for l in lines))
        card = po and po["payment_type"] == "CARD"
        if sends in ("PDF", "SCAN") and not card:
            doc.update(
                terms=(po or s)["payment_terms_days"],
                country=s["country"],
                state=s["state_province"],
                lines=[dict(l, po_line_no=None) for l in lines],
            )
            raw = page(doc, leaves_out)
            truth = {
                k: doc.get(k)
                for k in ("doc_type", "number", "issue_date", "currency", "ent_code", "order_ref", "contract_ref", "corrects", "net", "tax")
            }
            truth.update(
                supplier_id=s["supplier_id"],
                iban=next(iter(doc["ibans"]), None),
                gross=doc["net"] + doc["tax"],
                lines=[{k: l[k] for k in ("description", "qty", "unit_price", "net", "rate", "po_line_no")} for l in lines],
            )
            return self.receive_page(scan(raw, doc["number"]) if sends == "SCAN" else raw, "EMAIL", txn, truth)
        channel = "CARD_FEED" if card else {"FR": "APPROVED_PLATFORM", "DE": "PEPPOL", "ES": "PEPPOL"}.get(ent["country"], "EMAIL")
        return self.intake(einvoice.write(doc, "UBL" if card else SENDS.get(s["supplier_id"], "UBL")), channel, txn)

    def repeat_invoice(self, txn):
        """Simulated supplier error: the same invoice again, with a slightly different spelling of its number."""
        first = self.db.one("SELECT * FROM invoice WHERE txn_id = ? AND status = 'POSTED' ORDER BY invoice_id LIMIT 1", txn)
        if not first:
            raise Invalid("There is no posted invoice to repeat")
        self.tick(days=1)
        doc = self.document(first)
        return self.intake(
            einvoice.write(
                dict(doc, number=doc["number"].replace("-", " ")), doc["format"] if doc["format"] in einvoice.FORMATS else "UBL"
            ),
            first["intake_channel"],
            txn,
        )

    def open_advances(self, txn):
        return self.db.q(
            """SELECT * FROM invoice i WHERE txn_id = ? AND doc_type = 'ADVANCE' AND status = 'POSTED'
                            AND NOT EXISTS (SELECT 1 FROM advance_settlement a WHERE a.advance_invoice_id = i.invoice_id)""",
            txn,
        )

    # ---- intake and matching -----------------------------------------------
    def intake(self, raw, channel="EMAIL", txn=None, d=None):
        """Takes in the original bytes of an e-invoice: UBL, CII or a PDF with embedded XML. d: values of a page, confirmed by an accountant."""
        d = d or einvoice.read(raw)
        s = self.db.one("SELECT * FROM supplier WHERE tax_id = ?", d["supplier_tax_id"])
        if not s:
            raise Invalid(f"Supplier {d['supplier_name']} ({d['supplier_tax_id']}) is not in the PSFT supplier master")
        po = self.db.one("SELECT * FROM purchase_order WHERE po_id = ?", d["order_ref"])
        k = self.db.one("SELECT * FROM contract WHERE contract_id = ? AND contract_type = 'LONG_TERM'", d["contract_ref"])
        base = po or k
        if base and base["supplier_id"] != s["supplier_id"]:
            raise Invalid("The order or contract belongs to another supplier")
        ent = self.db.one("SELECT * FROM ent WHERE ent_code = ?", base["ent_code"] if base else d["ent_code"]) or self.db.one(
            "SELECT * FROM ent WHERE tax_id = ?", d["buyer_tax_id"]
        )
        if not ent:
            raise Invalid("The invoice names no order, contract or entity of the group")
        if d["buyer_tax_id"] and d["buyer_tax_id"] != ent["tax_id"]:
            raise Invalid(
                f"The invoice is addressed to {d['buyer_name']} ({d['buyer_tax_id']}), not to {ent['name']} ({ent['tax_id']}). Ask the supplier for a corrected invoice"
            )
        if not txn and po:
            txn = po["txn_id"]
        elif not txn and k:
            txn = self.db.val("SELECT txn_id FROM requisition WHERE contract_id = ?", k["contract_id"])
        elif not txn:
            txn = self.db.next_id("T")
            self.db.ins(
                "txn",
                txn_id=txn,
                title=f"Invoice {d['number']} without order",
                ent_code=ent["ent_code"],
                scenario=None,
                created_at=self.now,
            )
        credit = d["doc_type"] == "CREDIT_NOTE"
        inst = self.due_instalment(k) if k and not self.settles(k, d) else None
        by_use = bool(inst) and k["price_model"] == "VARIABLE"  # somebody must say whether the quantity is right
        sign = -1 if credit else 1
        gross = sign * d["gross"]  # as stated by the supplier, up to one cent away from net and tax
        doc_type = "CARD_CHARGE" if channel == "CARD_FEED" and not credit else d["doc_type"]
        ptype = base["payment_type"] if base else "STANDARD"
        debit = inst and ptype == "DIRECT_DEBIT"
        due = inst["due_date"] if debit else d["issue_date"] + timedelta(days=(po or s)["payment_terms_days"])
        inv = self.db.next_id("INV")
        self.db.ins(
            "invoice",
            invoice_id=inv,
            txn_id=txn,
            doc_type=doc_type,
            supplier_invoice_no=d["number"],
            ent_code=ent["ent_code"],
            supplier_id=s["supplier_id"],
            po_id=po and po["po_id"],
            contract_id=k and k["contract_id"],
            contract_seq=inst and inst["seq"],
            corrects_invoice_id=self.db.val(
                "SELECT invoice_id FROM invoice WHERE supplier_id = ? AND supplier_invoice_no = ? AND status = 'POSTED'",
                s["supplier_id"],
                d["corrects"],
            ),
            issue_date=d["issue_date"],
            tax_point=d["tax_point"] or (d["period"][1] if d["period"] else d["issue_date"]),
            due_date=due,
            currency=d["currency"],
            net_amount=sign * d["net"],
            tax_charged=sign * d["tax"],
            gross_amount=gross,
            advance_deducted=-sum((l["net"] for l in d["lines"] if self.deducts(d, l, po)), D0),
            payable_amount=gross,
            iban=next((x for x in d["ibans"] if plain(x) == plain(s["iban"])), next(iter(d["ibans"]), None)),
            payment_type=ptype,
            intake_channel=channel,
            status="TO_CONFIRM" if by_use else "RECEIVED",
            posted_by=None,
            received_at=self.now,
            source_format=d["format"],
            source_profile=d["profile"],
            source_file=raw,
            source_sha256=hashlib.sha256(raw).hexdigest(),
        )
        if d.get("reading_id"):  # before the process starts, because its first step reads the confirmed values
            self.db.upd("invoice_reading", dict(reading_id=d["reading_id"]), invoice_id=inv)
        if inst:
            self.sys("Instalment due", txn, k["contract_id"], LTC, "wait_due", instalment=inst["seq"], due=inst["due_date"])
            self.flow.signal(LTC, "await_invoice", txnId=txn, invoiceId=inv, byUse=by_use)
        else:
            self.flow.start(INV, txnId=txn, invoiceId=inv)
        return inv

    def due_instalment(self, k):
        """The instalment this invoice belongs to. None while the contract is not active or another invoice for it is open."""
        busy = self.db.one(
            "SELECT 1 FROM invoice WHERE contract_id = ? AND contract_seq IS NOT NULL AND status NOT IN ('POSTED', 'REFUSED')",
            k["contract_id"],
        )
        return self.planned(k["contract_id"]) if k["status"] == "ACTIVE" and not busy else None

    @staticmethod
    def deducts(d, l, po):
        """An earlier advance deducted on the final invoice: a negative line without order line. A discount on the whole invoice is not one."""
        return bool(po and d["doc_type"] != "CREDIT_NOTE" and l["net"] < 0 and not l["po_line_no"] and not l["extra"])

    def step_read_invoice(self, v):
        """Turns the original document into invoice lines with category and accounts."""
        i = self.row("invoice", "invoice_id", v["invoiceId"])
        inv, d, doc_type = i["invoice_id"], self.document(i), i["doc_type"]
        po = self.db.one("SELECT * FROM purchase_order WHERE po_id = ?", i["po_id"])
        k = self.db.one("SELECT * FROM contract WHERE contract_id = ?", i["contract_id"])
        sign = -1 if doc_type == "CREDIT_NOTE" else 1
        title = {"ADVANCE": "Advance invoice read", "CREDIT_NOTE": "Credit note read", "CARD_CHARGE": "Card charge read"}.get(
            doc_type, "Invoice read"
        )
        self.sys(
            title,
            i["txn_id"],
            inv,
            INV,
            "read_invoice",
            number=d["number"],
            channel=i["intake_channel"],
            format=i["source_format"],
            profile=i["source_profile"],
            gross=i["gross_amount"],
            currency=d["currency"],
        )
        polines = {l["line_no"]: l for l in self.db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", po["po_id"])} if po else {}
        for n, l in enumerate(d["lines"], 1):
            pl = polines.get(l["po_line_no"])
            fallback = k["category_code"] if k else next(iter(polines.values()))["category_code"] if polines else "OFFICE"
            cat = (pl or {}).get("category_code") or fallback
            advance = doc_type == "ADVANCE" or self.deducts(d, l, po)
            ga = (
                self.account("ADVANCE", i["ent_code"])[0]
                if advance
                else pl["group_acct"]
                if pl
                else self.row("category", "category_code", cat)["group_acct"]
            )
            self.db.ins(
                "invoice_line",
                invoice_id=inv,
                line_no=n,
                po_line_no=l["po_line_no"],
                description=l["description"],
                category_code=cat,
                qty=l["qty"],
                unit_price=sign * l["unit_price"],
                net_amount=sign * l["net"],
                tax_charged_rate=l["rate"],
                group_acct=ga,
                local_acct=pl["local_acct"] if pl and not advance else self.default_local(i["ent_code"], ga),
            )

    def place(self, ent, category, pr):
        """Where the supply takes place for tax: at the delivery address, or at the seat of the entity."""
        site = (
            self.db.one("SELECT country, region FROM site WHERE site_id = ?", pr["site_id"])
            if pr and category["place_of_supply"] == "SITE"
            else None
        )
        return site or dict(country=ent["country"], region=ent["state_province"])

    def set_tax(self, i, lines, rules):
        """Stores the tax per line and component. Returns the expected tax when the invoice shows another amount."""
        s = self.row("supplier", "supplier_id", i["supplier_id"])
        rows = [dict(t, line_no=l["line_no"]) for l in lines for t in tax.compute(rules[l["line_no"]], l["net_amount"], s)]
        expected = tax.difference(lines, rows, i["tax_charged"], self.policy("TAX_TOL"))
        self.db.con.execute("DELETE FROM invoice_tax WHERE invoice_id = ?", [i["invoice_id"]])
        for t in tax.settle(lines, rows, i["tax_charged"], expected is None):
            self.db.ins("invoice_tax", invoice_id=i["invoice_id"], **t)
        return expected

    def line_rules(self, i, lines):
        pr = self.db.one("SELECT * FROM requisition WHERE txn_id = ?", i["txn_id"])
        ent, s = self.row("ent", "ent_code", i["ent_code"]), self.row("supplier", "supplier_id", i["supplier_id"])
        cats = {l["line_no"]: self.row("category", "category_code", l["category_code"]) for l in lines}
        return {n: tax.rules_for(self.db, ent, self.place(ent, c, pr), s, c, i["tax_point"]) for n, c in cats.items()}

    def taxes(self, inv, line_no=None):
        extra = " AND line_no = ?" if line_no else ""
        return self.db.q(
            f"SELECT * FROM invoice_tax WHERE invoice_id = ?{extra} ORDER BY line_no, component",  # noqa: S608  fixed addition
            inv,
            *([line_no] if line_no else []),
        )

    def invoice_lines(self, inv):
        return self.db.q("SELECT * FROM invoice_line WHERE invoice_id = ? ORDER BY line_no", inv)

    def add_exceptions(self, inv, found):
        for kind, detail, owner in found:
            self.db.ins(
                "invoice_exception",
                exception_id=self.db.next_id("EX"),
                invoice_id=inv,
                kind=kind,
                detail=detail,
                owner_role=owner,
                status="OPEN",
                resolved_by=None,
                resolution=None,
            )

    def open_exceptions(self, inv):
        return self.db.q("SELECT * FROM invoice_exception WHERE invoice_id = ? AND status = 'OPEN' ORDER BY exception_id", inv)

    def step_determine_tax(self, v):
        """Tax per line from the rules, compared with the tax charged."""
        inv = v["invoiceId"]
        i = self.row("invoice", "invoice_id", inv)
        txn, lines, s = i["txn_id"], self.invoice_lines(inv), self.row("supplier", "supplier_id", i["supplier_id"])
        rules = self.line_rules(i, lines)
        no_rule = [n for n, found in rules.items() if not found]
        expected = None if no_rule else self.set_tax(i, lines, rules)
        self.sys(
            "Tax determined per line",
            txn,
            inv,
            INV,
            "determine_tax",
            codes=sorted({r["tax_code"] for found in rules.values() for r in found}),
            tax_point=i["tax_point"],
            lines_without_rule=no_rule,
        )
        if no_rule:
            self.add_exceptions(
                inv,
                [("TAX_REVIEW", f"No tax rule for a purchase from {s['country']} by {i['ent_code']}. Choose the tax code.", "ACCOUNTANT")],
            )
        elif expected is not None:
            self.add_exceptions(
                inv, [("TAX_MISMATCH", f"The supplier charged {i['tax_charged']:.2f} tax, the rules expect {expected:.2f}.", "ACCOUNTANT")]
            )

    @staticmethod
    def pay_kind(i):
        return i["doc_type"] if i["doc_type"] in ("ADVANCE", "CREDIT_NOTE") else i["payment_type"]

    def step_match(self, v):
        """Duplicate, bank, price, quantity and contract checks. Small clean invoices are released without a person."""
        inv = v["invoiceId"]
        i = self.row("invoice", "invoice_id", inv)
        txn, lines, found, s = i["txn_id"], self.invoice_lines(inv), [], self.row("supplier", "supplier_id", i["supplier_id"])
        for o in self.db.q(
            "SELECT invoice_id, supplier_invoice_no FROM invoice WHERE supplier_id = ? AND invoice_id <> ? AND status <> 'REFUSED'",
            i["supplier_id"],
            inv,
        ):
            if plain(o["supplier_invoice_no"]) == plain(i["supplier_invoice_no"]):
                found.append(("DUPLICATE", f"Same number as {o['invoice_id']} ({o['supplier_invoice_no']}).", "ACCOUNTANT"))
                self.alert("Duplicate invoice", "MEDIUM", txn, f"{inv} repeats {o['invoice_id']}")
        if i["iban"] and plain(i["iban"]) != plain(s["iban"]):
            found.append(
                (
                    "BANK_MISMATCH",
                    "The bank account on the invoice differs from the PSFT supplier master. Call the supplier on a known number.",
                    "ACCOUNTANT",
                )
            )
            self.alert("Bank account differs", "HIGH", txn, f"{inv} from {s['name']} shows another bank account")
        if i["po_id"]:
            found += [f for l in lines for f in self.match_line(i, l)] if i["doc_type"] != "ADVANCE" else []
        elif i["contract_id"]:
            found += self.match_contract(i, self.document(i))
            if i["service_ok"] is False:
                found.append(("SERVICE", "The contract owner did not confirm the service or the quantity.", "PURCHASER"))
        else:
            found.append(("NO_APPROVAL", "No order or contract covers this invoice.", "ACCOUNTANT"))
            self.alert("Invoice without order", "MEDIUM", txn, f"{inv} from {s['name']} has no order")
        d = self.document(i)
        if d["due"] != d["gross"]:
            found.append(
                (
                    "AMOUNT",
                    f"The invoice asks for {d['due']:.2f} of {d['gross']:.2f}. This system pays the full amount. Refuse it if a part is already paid.",
                    "ACCOUNTANT",
                )
            )
        self.add_exceptions(inv, found)
        open_ = self.open_exceptions(inv)
        self.sys(
            "Matched with contract" if i["contract_id"] else "Matched with order and receipt",
            txn,
            inv,
            INV,
            "match",
            exceptions=[x["kind"] for x in open_],
        )
        auto = (
            not open_
            and not self.typed_by(inv)
            and self.eur(abs(i["gross_amount"]), i["currency"], i["issue_date"]) <= self.policy("AUTO_POST_EUR")
        )
        self.db.upd(
            "invoice",
            dict(invoice_id=inv),
            status="EXCEPTION" if open_ else "RELEASED" if auto else "READY",
            posted_by="SYSTEM" if auto else None,
        )
        return dict(
            exceptions=bool(open_), exceptionOwner=open_[0]["owner_role"] if open_ else None, autoPost=auto, paymentType=self.pay_kind(i)
        )

    def match_line(self, i, l):
        if not l["po_line_no"]:
            return (
                []
                if self.is_prepaid(l["group_acct"]) or (l["net_amount"] < 0 and i["doc_type"] != "CREDIT_NOTE")
                else [("AMOUNT", f"Line {l['line_no']} is not part of the order.", "PURCHASER")]
            )
        pl = self.db.one("SELECT * FROM po_line WHERE po_id = ? AND line_no = ?", i["po_id"], l["po_line_no"])
        if not pl:
            return [("AMOUNT", f"Order line {l['po_line_no']} does not exist.", "PURCHASER")]
        if i["doc_type"] == "CREDIT_NOTE":
            back = pl["qty_invoiced"] - pl["qty_received"]
            return (
                [("QUANTITY", f"{pl['description']}: credited {l['qty']:.0f}, returned {back:.0f}.", "PURCHASER")]
                if l["qty"] != back
                else []
            )
        out, diff = [], l["unit_price"] - pl["unit_price"]
        if diff * 100 > pl["unit_price"] * self.policy("PRICE_TOL_PCT") or self.eur(
            diff * l["qty"], i["currency"], i["issue_date"]
        ) > self.policy("PRICE_TOL_EUR"):
            out.append(
                ("PRICE", f"{pl['description']}: invoiced {l['unit_price']:.2f}, ordered {pl['unit_price']:.2f} per unit.", "PURCHASER")
            )
        if pl["qty_invoiced"] + l["qty"] > pl["qty_received"]:
            out.append(
                (
                    "QUANTITY",
                    f"{pl['description']}: invoiced {pl['qty_invoiced'] + l['qty']:.0f}, received {pl['qty_received']:.0f}.",
                    "PURCHASER",
                )
            )
        return out

    # ---- decisions by accountant and purchaser -------------------------------
    def not_involved(self, txn, actor, approvers=True):
        if self.db.one("SELECT 1 FROM requisition WHERE txn_id = ? AND requester_id = ?", txn, actor):
            raise Denied("Requesters cannot decide on invoices for their own purchase")
        if approvers and self.db.one(
            "SELECT 1 FROM approval_step JOIN requisition USING (pr_id) WHERE txn_id = ? AND acting_id = ?", txn, actor
        ):
            raise Denied("Whoever approved a purchase cannot post its invoice")
        if self.db.one("SELECT 1 FROM receipt JOIN purchase_order USING (po_id) WHERE txn_id = ? AND received_by = ?", txn, actor):
            raise Denied("Whoever confirmed the receipt cannot decide on the invoice")
        if self.db.one("SELECT 1 FROM invoice WHERE txn_id = ? AND service_by = ?", txn, actor):
            raise Denied("Whoever confirmed the service cannot decide on the invoice")

    def resolve(self, actor, inv, accept, reason, rule_id=None):
        """Decides all open exceptions of the invoice that belong to one role."""
        i = self.row("invoice", "invoice_id", inv)
        open_ = self.open_exceptions(inv)
        role, txn = open_[0]["owner_role"], i["txn_id"]
        mine = [e for e in open_ if e["owner_role"] == role]
        self.need_role(actor, role, i["ent_code"])
        self.not_involved(txn, actor, role == "ACCOUNTANT")
        if not (reason or "").strip():
            raise Invalid("Give a reason for the decision")
        kinds = {e["kind"] for e in open_}
        if accept and kinds & NEVER_ACCEPT:
            raise Invalid("Duplicates, changed bank accounts and invoices without order can only be refused")
        if accept and i["contract_id"] and self.above_ceiling(i):
            raise Invalid("The contract would exceed its approved maximum. Request a higher maximum first, or refuse the invoice")
        if accept and "TAX_REVIEW" in {e["kind"] for e in mine}:
            rule = self.db.one("SELECT * FROM tax_rule WHERE rule_id = ?", rule_id)
            if not rule or rule["place_country"] != self.row("ent", "ent_code", i["ent_code"])["country"]:
                raise Invalid("Choose a tax code of the buying entity")
            if not rule["valid_from"] <= i["tax_point"] <= (rule["valid_to"] or i["tax_point"]):
                raise Invalid(f"This tax code does not apply on {i['tax_point']}")
            lines = self.invoice_lines(inv)
            if self.set_tax(i, lines, {n: found or [rule] for n, found in self.line_rules(i, lines).items()}) is not None:
                raise Invalid("This tax code does not fit the tax charged on the invoice")
        for e in mine:
            self.db.upd(
                "invoice_exception",
                dict(exception_id=e["exception_id"]),
                status="ACCEPTED" if accept else "REFUSED",
                resolved_by=actor,
                resolution=reason.strip(),
            )
        node = "resolve_ap" if role == "ACCOUNTANT" else "resolve_buyer"
        self.log(
            actor,
            role,
            "Exception accepted" if accept else "Exception refused",
            txn,
            inv,
            INV,
            node,
            kinds=sorted(e["kind"] for e in mine),
            reason=reason,
        )
        if not accept:
            self.db.con.execute("UPDATE invoice_exception SET status = 'REFUSED' WHERE invoice_id = ? AND status = 'OPEN'", [inv])
            self.db.upd("invoice", dict(invoice_id=inv), status="REFUSED")
            return self.flow.complete(INV, node, txnId=txn, invoiceId=inv, accepted=False)
        same = i["contract_id"] and "AMOUNT" not in {
            x[0] for x in self.match_contract(i, self.document(i))
        }  # index recorded or contract changed meanwhile
        if kinds & {"PRICE", "AMOUNT"} and role == "PURCHASER" and not same:
            self.alert("Price difference accepted", "LOW", txn, f"{inv}: {reason}")
        rest = [e for e in open_ if e["owner_role"] != role]
        if not rest:
            self.db.upd("invoice", dict(invoice_id=inv), status="READY")
        self.flow.complete(
            INV, node, txnId=txn, invoiceId=inv, accepted=True, moreOpen=bool(rest), exceptionOwner=rest[0]["owner_role"] if rest else None
        )

    def step_refuse(self, v):
        inv = v["invoiceId"]
        i = self.row("invoice", "invoice_id", inv)
        reason = self.db.val(
            "SELECT resolution FROM invoice_exception WHERE invoice_id = ? AND status = 'REFUSED' AND resolution IS NOT NULL LIMIT 1", inv
        )
        target = "APPROVED_PLATFORM" if i["intake_channel"] == "APPROVED_PLATFORM" else "SUPPLIER"
        self.outbox(i["txn_id"], target, "INVOICE_REFUSED", inv, dict(number=i["supplier_invoice_no"], status="Refusée", reason=reason))
        self.sys("Refusal sent to supplier", i["txn_id"], inv, INV, "refuse", reason=reason)
        self.sys("Invoice closed as refused", i["txn_id"], inv, INV, "end_refused")
        return self.instalments(i["contract_seq"] and i["contract_id"])

    def recode(self, actor, inv, line_no, local_acct):
        """1:n mapping: the accountant may switch to another local account of the same group account."""
        i = self.row("invoice", "invoice_id", inv)
        self.need_role(actor, "ACCOUNTANT", i["ent_code"])
        self.not_involved(i["txn_id"], actor)
        if i["status"] not in ("READY", "EXCEPTION"):
            raise Invalid("The invoice is closed")
        l = self.db.one("SELECT * FROM invoice_line WHERE invoice_id = ? AND line_no = ?", inv, line_no)
        if not l or not self.db.one(
            "SELECT 1 FROM local_acct WHERE ent_code = ? AND local_acct = ? AND group_acct = ?", i["ent_code"], local_acct, l["group_acct"]
        ):
            raise Invalid("Local and group account do not belong together")
        self.db.upd("invoice_line", dict(invoice_id=inv, line_no=line_no), local_acct=local_acct)
        self.log(
            actor, "ACCOUNTANT", "Local account changed", i["txn_id"], inv, INV, "review", line=line_no, old=l["local_acct"], new=local_acct
        )

    # ---- posting -------------------------------------------------------------
    def is_prepaid(self, ga):
        return self.db.val("SELECT acct_type FROM group_acct WHERE group_acct = ?", ga) == "PREPAID"

    def post(self, actor, inv):
        """The accountant releases the invoice."""
        i = self.row("invoice", "invoice_id", inv)
        if i["status"] != "READY":
            raise Invalid("The invoice is not ready for posting")
        self.need_role(actor, "ACCOUNTANT", i["ent_code"])
        self.not_involved(i["txn_id"], actor)
        if self.typed_by(inv) == actor:
            raise Denied(
                "You typed the supplier, the bank account or an amount of this invoice by hand. Another accountant has to release it"
            )
        self.log(actor, "ACCOUNTANT", "Reviewed and released", i["txn_id"], inv, INV, "review")
        self.db.upd("invoice", dict(invoice_id=inv), status="RELEASED", posted_by=actor)
        self.flow.complete(INV, "review", txnId=i["txn_id"], invoiceId=inv, paymentType=self.pay_kind(i))

    def book(self, v):
        """Voucher lines, asset candidates, quantities, instalment and budget. The same for every kind of payment."""
        inv = v["invoiceId"]
        i = self.row("invoice", "invoice_id", inv)
        txn, ent, cur = i["txn_id"], i["ent_code"], i["currency"]
        pr = self.db.one("SELECT * FROM requisition WHERE txn_id = ?", txn)
        lines, book, costs, assets, expense = self.invoice_lines(inv), {}, {}, [], 0
        shares = self.shares(pr["pr_id"]) if pr else []

        def add(ga, la, amount, text, coding=((None, None),)):
            """coding: department, project and amount of each share, or nothing for balance sheet lines."""
            for dptmt, proj, *part in coding:
                key = (ga, la, dptmt, proj, text)
                book[key] = book.get(key, D0) + (part[0] if part else amount)

        for l in lines:
            taxes = self.taxes(inv, l["line_no"])
            cat = self.row("category", "category_code", l["category_code"])
            ga, la = l["group_acct"], l["local_acct"]
            asset = self.db.val("SELECT acct_type FROM group_acct WHERE group_acct = ?", ga) == "ASSET"
            # Tax shown by the supplier and self-assessed tax are cost unless deducted
            cost = l["net_amount"] + sum(
                (
                    t["charged_amount"] - t["recoverable_amount"] + (t["tax_amount"] if t["treatment"] in tax.SELF_ASSESSED else D0)
                    for t in taxes
                ),
                D0,
            )
            if not self.is_prepaid(ga):
                costs[l["po_line_no"]] = costs.get(l["po_line_no"], D0) + cost
                if asset and i["doc_type"] != "CREDIT_NOTE":
                    assets.append((l, cat, cost))
                expense += not asset
                if cat["treatment"] == "PREPAID":
                    self.defer(i, cost, ga)
                    ga, la = self.account("PREPAID", ent)
            add(ga, la, cost, l["description"], self.coding(pr, shares, l["po_line_no"], cost))
            for t in taxes:
                case = dict(line_kind="ASSET" if asset else "EXPENSE", tax_code=t["tax_code"], treatment=t["treatment"])
                add(*self.account("TAX_RECOVERABLE", ent, **case), t["recoverable_amount"], f"{t['tax_code']} recoverable")
                if t["treatment"] in tax.SELF_ASSESSED:
                    add(*self.account("TAX_DUE", ent, **case), -t["tax_amount"], f"{t['tax_code']} due, self-assessed")
        diff = i["gross_amount"] - sum(book.values())
        if abs(diff) > einvoice.CENT:  # an error in this program or in the rules, never a matter of rounding
            raise Invalid(f"The posting of {inv} differs by {diff:.2f} from the invoice. Only one cent may be booked as rounding")
        if diff:
            add(*self.account("ROUNDING", ent), diff, "Rounding", self.coding(pr, [], None, diff))
        add(
            *self.account("PAYABLE", ent, line_kind="ASSET" if assets and not expense else "EXPENSE", payment_type=i["payment_type"]),
            -i["gross_amount"],
            i["supplier_invoice_no"],
        )
        for n, ((ga, la, dptmt, proj, text), amount) in enumerate(((k, v) for k, v in book.items() if v), 1):
            self.db.ins(
                "posting_line",
                invoice_id=inv,
                seq=n,
                side="D" if amount > 0 else "C",
                local_acct=la,
                group_acct=ga,
                amount=abs(amount),
                text=text,
                dptmt_code=dptmt,
                proj_code=proj,
            )
        for l, cat, cost in assets:
            self.db.ins(
                "asset_candidate",
                asset_id=self.db.next_id("FA"),
                invoice_id=inv,
                line_no=l["line_no"],
                ent_code=ent,
                asset_class=cat["asset_class"],
                description=l["description"],
                cost=cost,
                currency=cur,
                in_service_date=i["issue_date"],
                useful_life_months=cat["useful_life_months"],
            )
        if i["po_id"] and i["doc_type"] != "ADVANCE":
            for l in lines:
                if l["po_line_no"]:
                    self.db.con.execute(
                        "UPDATE po_line SET qty_invoiced = qty_invoiced + ? WHERE po_id = ? AND line_no = ?",
                        [-l["qty"] if i["doc_type"] == "CREDIT_NOTE" else l["qty"], i["po_id"], l["po_line_no"]],
                    )
        for adv in self.open_advances(txn) if i["advance_deducted"] else []:
            self.db.ins("advance_settlement", advance_invoice_id=adv["invoice_id"], final_invoice_id=inv, net_amount=adv["net_amount"])
        self.db.upd("invoice", dict(invoice_id=inv), status="POSTED")
        if i["contract_seq"]:
            self.db.upd("contract_schedule", dict(contract_id=i["contract_id"], seq=i["contract_seq"]), status="POSTED", invoice_id=inv)
            if not self.planned(i["contract_id"]):
                k = self.row("contract", "contract_id", i["contract_id"])
                self.db.upd("contract", dict(contract_id=k["contract_id"]), status="TERMINATED" if k["terminated_to"] else "ENDED")
        self.charge_budget(i, pr, shares, costs, lines)
        if i["contract_id"]:
            self.watch_ceiling(i["contract_id"])
        node = {"ADVANCE": "pay_advance", "CREDIT_NOTE": "pay_credit"}.get(i["doc_type"]) or PAY_NODE[i["payment_type"]]
        self.sys(PAY_TEXT[node], txn, inv, PAY, node, payable=i["payable_amount"], currency=cur)
        return self.instalments(i["contract_seq"] and i["contract_id"])

    step_pay_standard = step_pay_direct_debit = step_pay_card = step_pay_advance = step_pay_credit = book

    def defer(self, i, cost, expense_acct):
        """Spreads a prepaid expense over the months it covers: of the instalment, else as stated on the invoice, else twelve."""
        n = self.db.one(
            "SELECT service_from, service_to FROM contract_schedule WHERE contract_id = ? AND seq = ?", i["contract_id"], i["contract_seq"]
        )
        a, z = (n["service_from"], n["service_to"]) if n else self.document(i)["period"] or (i["issue_date"], None)
        months = (z.year - a.year) * 12 + z.month - a.month + 1 if z else 12
        part, rest = money(cost / months), cost
        for m in range(months):
            y, mm = divmod(a.month - 1 + m, 12)
            amount = rest if m == months - 1 else part
            rest -= amount
            self.db.ins("deferral", invoice_id=i["invoice_id"], period=f"{a.year + y}-{mm + 1:02d}", amount=amount, group_acct=expense_acct)

    def charge_budget(self, i, pr, shares, costs, lines):
        """Turns the order commitment into actual cost. Advances are balance sheet only."""
        if not pr or i["doc_type"] == "ADVANCE" or not (pr["budget_id"] or shares):
            return
        doc, budget = i["po_id"] or i["contract_id"], pr["budget_id"]
        if i["contract_id"]:
            inst = self.db.one(
                "SELECT due_date, net_amount FROM contract_schedule WHERE contract_id = ? AND seq = ?", doc, i["contract_seq"]
            )
            year = (inst["due_date"] if inst else i["issue_date"]).year
            budget = self.budget_of_year(budget, year)
        if i["doc_type"] != "CREDIT_NOTE":
            if i["po_id"]:
                price = {
                    l["line_no"]: l["unit_price"] for l in self.db.q("SELECT line_no, unit_price FROM po_line WHERE po_id = ?", i["po_id"])
                }
                planned = {}
                for l in lines:
                    if (n := l["po_line_no"]) in price:
                        planned[n] = planned.get(n, D0) + price[n] * l["qty"]
                done = not self.db.one(
                    """SELECT 1 FROM po_line JOIN purchase_order USING (po_id)
                       WHERE po_id = ? AND qty_invoiced < CASE WHEN status = 'CLOSED' THEN qty_received ELSE qty END""",
                    i["po_id"],
                )
            else:
                # The expected amount is released, whatever was invoiced. A correction releases nothing.
                planned = {None: inst["net_amount"] if inst else D0}
                done = not self.db.one(
                    "SELECT 1 FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED' AND EXTRACT(YEAR FROM due_date) = ?",
                    doc,
                    year,
                )
            open_ = {budget: self.balance("ENCUMBRANCE", doc, budget)} if i["contract_id"] else self.balances("ENCUMBRANCE", doc)
            if done:
                parts = open_
            else:
                parts = spread(budget, shares, planned, self.eur(sum(planned.values(), D0), i["currency"], i["issue_date"]))
                parts = {b: min(x, open_.get(b, D0)) for b, x in parts.items()}
            self.move_all({b: -x for b, x in parts.items()}, "ENCUMBRANCE", "INVOICE", doc)
        parts = spread(budget, shares, costs, self.eur(sum(costs.values(), D0), i["currency"], i["issue_date"]))
        self.move_all(parts, "ACTUAL", "INVOICE", i["invoice_id"])

    def voucher(self, i):
        """What PSFT needs for one invoice. Upper case: staging tables of Voucher Build. p2p: facts of this system without a staging field known to us."""
        q, inv, card = self.db.q, i["invoice_id"], i["payment_type"] == "CARD"
        k = self.db.one("SELECT mandate_ref, ifrs16_scope FROM contract WHERE contract_id = ?", i["contract_id"]) or {}
        unit = self.db.val("SELECT psft_business_unit FROM ent WHERE ent_code = ?", i["ent_code"])
        key = dict(BUSINESS_UNIT=unit, VCHR_BLD_KEY=inv)
        return {
            "VCHR_HDR_STG": dict(
                key,
                INVOICE_ID=i["supplier_invoice_no"],
                INVOICE_DT=i["issue_date"],
                VENDOR_ID=i["supplier_id"],
                GROSS_AMT=i["gross_amount"],
                TXN_CURRENCY_CD=i["currency"],
            ),
            "VCHR_LINE_STG": [
                dict(key, VOUCHER_LINE_NUM=l["line_no"], DESCR=l["description"], MERCHANDISE_AMT=l["net_amount"], PO_ID=i["po_id"])
                for l in self.invoice_lines(inv)
            ],
            "VCHR_DIST_STG": [
                dict(
                    key,
                    DISTRIB_LINE_NUM=p["seq"],
                    ACCOUNT=p["local_acct"],
                    ALTACCT=p["group_acct"],
                    DEPTID=p["dptmt_code"],
                    PROJECT_ID=p["proj_code"],
                    MONETARY_AMOUNT=p["amount"] if p["side"] == "D" else -p["amount"],
                )
                for p in q("SELECT * FROM posting_line WHERE invoice_id = ? ORDER BY seq", inv)
            ],
            "VCHR_PYMNT_STG": []
            if card
            else [
                dict(
                    key,
                    PYMNT_CNT=1,
                    SCHEDULED_PAY_DT=i["due_date"],
                    PYMNT_GROSS_AMT=i["payable_amount"],
                    PYMNT_METHOD=i["payment_type"],
                    PYMNT_HOLD="N",
                )
            ],
            "p2p": dict(
                payable_amount=i["payable_amount"],
                mandate=k.get("mandate_ref"),
                lease_accounting_review=bool(k.get("ifrs16_scope")),
                tax=q(
                    "SELECT line_no, component, tax_code, treatment, rate, base_amount, tax_amount, charged_amount, recoverable_amount FROM invoice_tax WHERE invoice_id = ? ORDER BY line_no, component",
                    inv,
                ),
                prepaid_schedule=q("SELECT period, amount, group_acct FROM deferral WHERE invoice_id = ? ORDER BY period", inv),
            ),
        }

    def voucher_message(self, inv):
        return self.db.one("SELECT * FROM outbound_message WHERE ref_id = ? AND message_type = 'VOUCHER'", inv)

    def step_send_psft(self, v):
        """Loads the voucher into the staging tables. After a refusal the same message goes out again under the same key."""
        i = self.row("invoice", "invoice_id", v["invoiceId"])
        inv, txn = i["invoice_id"], i["txn_id"]
        if not self.voucher_message(inv):
            self.outbox(txn, "PSFT", "VOUCHER", inv, self.voucher(i), "QUEUED")
        m = self.voucher_message(inv)
        self.db.upd("outbound_message", dict(message_id=m["message_id"]), status="SENT", attempts=m["attempts"] + 1, sent_at=self.now)
        self.sys("Voucher data loaded", txn, inv, PAY, "send_psft", attempt=m["attempts"] + 1)

    def step_read_answer(self, v):
        """PSFT returns a voucher number or an error. Asset data follows once the voucher exists."""
        i = self.row("invoice", "invoice_id", v["invoiceId"])
        inv, txn, m = i["invoice_id"], i["txn_id"], self.voucher_message(i["invoice_id"])
        number, error = psft.voucher_build(self.db, m["payload"], m["attempts"])
        self.db.upd(
            "outbound_message",
            dict(message_id=m["message_id"]),
            status="FAILED" if error else "CONFIRMED",
            error=error,
            answered_at=self.now,
        )
        if error:
            self.sys("Voucher refused by PSFT", txn, inv, PAY, "read_answer", error=error)
            return dict(voucherOk=False)
        unit = json.loads(m["payload"])["VCHR_HDR_STG"]["BUSINESS_UNIT"]
        self.db.ins(
            "psft_voucher",
            invoice_id=inv,
            message_id=m["message_id"],
            business_unit=unit,
            voucher_id=number,
            confirmed_at=self.now,
            payment_status="NONE" if i["payment_type"] == "CARD" else "OPEN",
            paid_on=None,
        )
        assets = self.db.q("SELECT * FROM asset_candidate WHERE invoice_id = ? ORDER BY asset_id", inv)
        for a in assets:
            self.outbox(
                txn,
                "PSFT",
                "ASSET",
                inv,
                dict(
                    BUSINESS_UNIT=unit,
                    VOUCHER_ID=number,
                    DESCR=a["description"],
                    COST=a["cost"],
                    PROFILE_ID=a["asset_class"],
                    LIFE=a["useful_life_months"],
                    IN_SERVICE_DT=a["in_service_date"],
                ),
            )
        self.sys("Voucher confirmed by PSFT", txn, inv, PAY, "read_answer", business_unit=unit, voucher=number, assets=len(assets))
        return dict(voucherOk=True)

    def resend(self, actor, inv, reason):
        """The cause has been removed in PSFT. The posting itself is closed and stays as it is."""
        i = self.row("invoice", "invoice_id", inv)
        self.need_role(actor, "ACCOUNTANT", i["ent_code"])
        self.not_involved(i["txn_id"], actor)
        if not (reason or "").strip():
            raise Invalid("Write what was corrected in PSFT")
        self.db.upd("outbound_message", dict(message_id=self.voucher_message(inv)["message_id"]), status="QUEUED")
        self.log(actor, "ACCOUNTANT", "Voucher sent again", i["txn_id"], inv, PAY, "correct_voucher", reason=reason.strip())
        self.flow.complete(
            PAY, "correct_voucher", txnId=i["txn_id"], invoiceId=inv, **self.instalments(i["contract_seq"] and i["contract_id"])
        )

    def step_send_kyriba(self, v):
        """KYRIBA gets a forecast, never a payment order."""
        i = self.row("invoice", "invoice_id", v["invoiceId"])
        inv, txn = i["invoice_id"], i["txn_id"]
        mandate = self.db.val("SELECT mandate_ref FROM contract WHERE contract_id = ?", i["contract_id"])
        self.outbox(
            txn,
            "KYRIBA",
            "PAYMENT_FORECAST",
            inv,
            dict(
                entity=i["ent_code"],
                value_date=i["due_date"],
                amount=-i["payable_amount"],
                currency=i["currency"],
                method=i["payment_type"],
                mandate=mandate,
            ),
        )
        self.sys("Payment forecast sent", txn, inv, PAY, "send_kyriba", value_date=i["due_date"])
        self.sys("Hand-over complete", txn, inv, PAY, "end_handed")
        self.sys("Invoice completed", txn, inv, INV, "end_posted", automatic=i["posted_by"] == "SYSTEM")
        if i["contract_seq"] and not self.planned(i["contract_id"]):
            self.sys("Last instalment processed", txn, i["contract_id"], LTC, "end_contract")

    def step_compare_psft(self, v):
        """Once a day: every posted invoice against the vouchers PSFT shows for this source, in both directions. Takes over the payment status."""
        ours = {
            r["invoice_id"]: r
            for r in self.db.q(
                "SELECT i.invoice_id, txn_id, supplier_id, gross_amount, currency, voucher_id, payment_status FROM invoice i LEFT JOIN psft_voucher USING (invoice_id) WHERE i.status = 'POSTED'"
            )
        }
        theirs, paid = {r["build_key"]: r for r in psft.vouchers(self.db, self.now.date())}, 0
        for inv, p in sorted(theirs.items()):
            i, name = ours.get(inv), f"{p['business_unit']} {p['voucher_id']}"
            if not i or not i["voucher_id"]:
                self.alert(
                    "Voucher without invoice",
                    "HIGH",
                    i and i["txn_id"],
                    f"PSFT shows voucher {name} for {inv}. This system knows no such voucher",
                )
            elif (i["voucher_id"], i["supplier_id"], i["gross_amount"], i["currency"]) != (
                p["voucher_id"],
                p["supplier_id"],
                p["gross"],
                p["currency"],
            ):
                self.alert(
                    "Voucher differs from invoice",
                    "HIGH",
                    i["txn_id"],
                    f"{inv}: {i['supplier_id']}, {i['gross_amount']} {i['currency']}. PSFT voucher {name}: {p['supplier_id']}, {p['gross']} {p['currency']}",
                )
            elif p["paid_on"] and i["payment_status"] == "OPEN":
                self.db.upd("psft_voucher", dict(invoice_id=inv), payment_status="PAID", paid_on=p["paid_on"])
                paid += 1
        for inv in sorted(ours.keys() - theirs.keys()):
            i = ours[inv]
            if i["voucher_id"] or self.db.val("SELECT MAX(occurred_at) FROM event_log WHERE doc_id = ?", inv) < self.now - timedelta(
                days=1
            ):  # a day without progress
                self.alert("Voucher missing in PSFT", "HIGH", i["txn_id"], f"{inv} is posted here, but PSFT shows no voucher")
        self.sys("Vouchers compared with PSFT", None, None, SUP, "compare_psft", invoices=len(ours), vouchers=len(theirs), newly_paid=paid)

    # ---- what is open --------------------------------------------------------
    def next_action(self, txn):
        """The open step of a transaction: who must act and on what. None when complete."""
        pr = self.db.one("SELECT * FROM requisition WHERE txn_id = ?", txn)
        inv = self.db.one("SELECT * FROM invoice WHERE txn_id = ? AND status NOT IN ('POSTED', 'REFUSED') ORDER BY invoice_id LIMIT 1", txn)

        def a(act, role, label, proc, node, person=None, doc=None, **kw):
            return dict(action=act, role=role, label=label, process=proc, node=node, person=person, doc=doc, **kw)

        def system(proc, node, doc):
            return a("system", "SYSTEM", "Being processed", proc, node, doc=doc)

        if inv and inv["status"] in ("RECEIVED", "RELEASED"):
            return system(INV, "match" if inv["status"] == "RECEIVED" else "hand_over", inv["invoice_id"])
        if inv and inv["status"] == "TO_CONFIRM":
            return a(
                "confirm_use",
                "PURCHASER",
                "Confirm service and quantity",
                LTC,
                "confirm_use",
                doc=inv["invoice_id"],
                people=self.confirmers(pr),
            )
        if inv and inv["status"] == "READY":
            return a("post", "ACCOUNTANT", "Review and release invoice", INV, "review", doc=inv["invoice_id"])
        if inv:
            owner = self.db.val(
                "SELECT owner_role FROM invoice_exception WHERE invoice_id = ? AND status = 'OPEN' ORDER BY exception_id LIMIT 1",
                inv["invoice_id"],
            )
            return a(
                "resolve",
                owner,
                "Decide on invoice exception",
                INV,
                "resolve_ap" if owner == "ACCOUNTANT" else "resolve_buyer",
                doc=inv["invoice_id"],
            )
        if m := self.db.one(
            """SELECT i.invoice_id, m.status FROM invoice i LEFT JOIN outbound_message m ON m.ref_id = i.invoice_id AND m.message_type = 'VOUCHER'
                               WHERE i.txn_id = ? AND i.status = 'POSTED' AND NOT EXISTS (SELECT 1 FROM psft_voucher p WHERE p.invoice_id = i.invoice_id) ORDER BY 1 LIMIT 1""",
            txn,
        ):
            return (
                a("resend", "ACCOUNTANT", "Correct in PSFT and send again", PAY, "correct_voucher", doc=m["invoice_id"])
                if m["status"] == "FAILED"
                else system(PAY, "send_psft", m["invoice_id"])
            )
        if r := self.db.one(
            "SELECT reading_id, status FROM invoice_reading WHERE txn_id = ? AND status IN ('RECEIVED', 'OPEN') ORDER BY reading_id LIMIT 1",
            txn,
        ):
            return (
                a("check", "ACCOUNTANT", "Compare with the page", PAP, "check_reading", doc=r["reading_id"])
                if r["status"] == "OPEN"
                else system(PAP, "recognise", r["reading_id"])
            )
        if not pr or pr["status"] in CLOSED_TEXT:
            return None
        pid, long_term = pr["pr_id"], pr["channel"] == "LONG_TERM"
        if pr["status"] in ("SUBMITTED", "AWARDED", "ORDERING"):
            return system(
                LTC if long_term else R2O,
                dict(SUBMITTED="check_contract" if long_term else "check_budget", AWARDED="sourcing").get(
                    pr["status"], "plan" if long_term else "create_po"
                ),
                pid,
            )
        if pr["status"] == "PENDING_APPROVAL":
            who = next(seat[1] for step, seat in self.seating(pr) if step["status"] == "PENDING")
            return a(
                "approve",
                "APPROVER",
                "Approve contract" if long_term else "Approve requisition",
                LTC if long_term else R2O,
                "approve_contract" if long_term else "approve",
                who,
                pid,
            )
        if pr["status"] == "SOURCING":
            r = self.db.one("SELECT * FROM rfq WHERE pr_id = ?", pid)
            if not r:
                return a("rfq_open", "PURCHASER", "Select bidders", RFQ, "prepare_rfq", doc=pid)
            if r["status"] == "PREPARED":
                return system(RFQ, "invite", r["rfq_id"])
            if r["status"] == "OPEN":
                return a("rfq_bids", "SUPPLIER", "Submit offers", RFQ, "submit_bid", doc=r["rfq_id"])
            return a("rfq_award", "PURCHASER", "Compare offers and award", RFQ, "evaluate", doc=r["rfq_id"])
        if pr["status"] == "APPROVED":
            return a("order", "PURCHASER", "Place order", R2O, "place_order", doc=pid)
        if long_term:
            n = self.planned(pr["contract_id"])
            return n and a(
                "invoice",
                "SUPPLIER",
                f"Invoice for instalment {n['seq']}",
                LTC,
                "wait_due",
                doc=pr["contract_id"],
                due=n["due_date"],
                later=n["due_date"] > self.now.date(),
            )
        po = self.row("purchase_order", "txn_id", txn)
        closed = po["status"] == "CLOSED"
        if (
            po["advance_pct"]
            and not closed
            and not self.db.one("SELECT 1 FROM invoice WHERE txn_id = ? AND doc_type = 'ADVANCE' AND status <> 'REFUSED'", txn)
        ):
            return a("invoice", "SUPPLIER", "Advance invoice", INV, "start_invoice", doc=po["po_id"], kind="ADVANCE")
        t = self.db.one(
            """SELECT BOOL_OR(qty_invoiced > qty_received) AS credit, BOOL_OR(qty_received > qty_invoiced) AS bill, BOOL_OR(qty_received < qty) AS missing
                           FROM po_line WHERE po_id = ?""",
            po["po_id"],
        )
        if t["credit"]:
            return a("invoice", "SUPPLIER", "Credit note for returned goods", INV, "start_invoice", doc=po["po_id"], kind="CREDIT_NOTE")
        if t["bill"]:
            return a("invoice", "SUPPLIER", "Invoice", INV, "start_invoice", doc=po["po_id"], kind="INVOICE")
        returned = self.db.one("SELECT 1 FROM receipt_line JOIN receipt USING (receipt_id) WHERE po_id = ? AND qty < 0", po["po_id"])
        if t["missing"] and not returned and not closed:
            return a("receive", "REQUESTER", "Confirm receipt", RCV, "confirm", doc=po["po_id"], people=self.receivers(pr))
        return None

    def status(self, txn, nxt):
        pr = self.db.val("SELECT status FROM requisition WHERE txn_id = ?", txn)
        if pr in CLOSED_TEXT:
            return CLOSED_TEXT[pr]
        if not nxt:
            if self.db.one(
                "SELECT 1 FROM requisition JOIN contract USING (contract_id) WHERE txn_id = ? AND contract.status = 'TERMINATED'", txn
            ):
                return "Terminated"
            if pr == "ORDERED" and self.db.one(
                "SELECT 1 FROM requisition JOIN contract USING (contract_id) WHERE txn_id = ? AND contract_type = 'AMENDMENT'", txn
            ):
                return "Complete"
            if self.db.one("SELECT 1 FROM invoice WHERE txn_id = ? AND status = 'POSTED'", txn):
                return "Complete"
            return "Order closed" if self.db.one("SELECT 1 FROM purchase_order WHERE txn_id = ? AND status = 'CLOSED'", txn) else "Refused"
        return "Running contract" if nxt.get("later") else STATUS[nxt["action"]]

    def people_for(self, nxt, ent, txn):
        """Persons who may carry out the open step."""
        if nxt.get("people"):
            return nxt["people"]
        if nxt["person"] or nxt["role"] in ("SUPPLIER", "SYSTEM"):
            return [nxt["person"]] if nxt["person"] else []
        bad = {r["p"] for r in self.db.q("SELECT requester_id AS p FROM requisition WHERE txn_id = ?", txn)}
        bad |= {r["p"] for r in self.db.q("SELECT received_by AS p FROM receipt JOIN purchase_order USING (po_id) WHERE txn_id = ?", txn)}
        bad |= {r["p"] for r in self.db.q("SELECT service_by AS p FROM invoice WHERE txn_id = ? AND service_by IS NOT NULL", txn)}
        if nxt["role"] == "ACCOUNTANT":
            bad |= {
                r["p"] for r in self.db.q("SELECT acting_id AS p FROM approval_step JOIN requisition USING (pr_id) WHERE txn_id = ?", txn)
            }
        if nxt["action"] == "post":
            bad.add(self.typed_by(nxt["doc"]))
        return [
            r["person_id"]
            for r in self.db.q("SELECT person_id FROM role_assignment WHERE role = ? AND ent_code = ? ORDER BY person_id", nxt["role"], ent)
            if r["person_id"] not in bad
        ]

    def perform(self, txn, actor, action, p):
        """One entry point for all steps on a transaction."""
        self.row("txn", "txn_id", txn)
        nxt = self.next_action(txn)
        if action == "return":
            if nxt:
                raise Invalid("Finish the open step first")
            try:
                q = {str(k): -abs(Decimal(str(v or 0))) for k, v in (p.get("qtys") or {}).items()}
            except ArithmeticError as e:
                raise Invalid("Quantities must be numbers") from e
            return self.receive(actor, txn, q, note=p.get("note"), returned=True)
        if action == "duplicate":
            return self.repeat_invoice(txn)
        if action == "settlement":
            k = self.db.one(
                "SELECT k.price_model FROM contract k JOIN requisition USING (contract_id) WHERE txn_id = ? AND contract_type = 'LONG_TERM'",
                txn,
            )
            if not k or k["price_model"] == "FIXED" or nxt and not nxt.get("later"):
                raise Invalid("Corrections come for contracts by use or with an index, when no other step is open")
            return self.supplier_invoice(txn, settle=number(p.get("amount"), "Enter the amount of the correction"))
        if action in ("withdraw", "close_order", "terminate"):
            return self.end_early(actor, txn, action, p)
        if action == "recode":
            return self.recode(actor, p.get("invoice_id"), int(p.get("line_no") or 0), p.get("local_acct"))
        if not nxt or nxt["action"] != action:
            raise Invalid("This step is not open")
        steps = {
            "approve": lambda: self.decide(actor, txn, bool(p.get("approve", True)), p.get("comment", ""), bool(p.get("back"))),
            "confirm_use": lambda: self.confirm_use(actor, nxt["doc"], bool(p.get("ok")), p.get("note")),
            "rfq_open": lambda: self.rfq_open(actor, txn, p.get("suppliers") or [], p.get("days", 10)),
            "rfq_bids": lambda: self.rfq_bids(txn, p.get("bids")),
            "rfq_award": lambda: self.rfq_award(actor, txn, p.get("supplier_id"), p.get("reason")),
            "order": lambda: self.place_order(actor, txn),
            "receive": lambda: self.receive(actor, txn, p.get("qtys"), p.get("share"), p.get("note")),
            "invoice": lambda: self.supplier_invoice(
                txn,
                nxt.get("kind", "INVOICE"),
                p.get("price_factor", 1),
                bool(p.get("wrong_iban")),
                p.get("tax_rate"),
                sends=p.get("sends"),
                leaves_out=p.get("leaves_out") or (),
            ),
            "check": lambda: self.check_page(actor, nxt["doc"], p),
            "resolve": lambda: self.resolve(actor, nxt["doc"], bool(p.get("accept")), p.get("reason", ""), p.get("rule_id")),
            "post": lambda: self.post(actor, nxt["doc"]),
            "resend": lambda: self.resend(actor, nxt["doc"], p.get("reason")),
        }
        return steps[action]()

    # ---- catalogues ------------------------------------------------------------
    def catalogue(self, actor, cat_id, source):
        c = self.db.one(
            "SELECT c.*, k.ent_code, k.currency FROM catalogue c JOIN contract k USING (contract_id) WHERE catalogue_id = ?", cat_id
        )
        if not c or c["source"] != source:
            raise Invalid("This catalogue is not maintained this way")
        self.need_role(actor, "PURCHASER", c["ent_code"])
        return c

    def sync_catalogue(self, actor, cat_id):
        self.catalogue(actor, cat_id, "API")
        n = 0
        for o in vendor_api(self.db.q("SELECT sku, price FROM catalogue_item WHERE catalogue_id = ? ORDER BY sku", cat_id)):
            item = self.db.one("SELECT * FROM catalogue_item WHERE catalogue_id = ? AND sku = ?", cat_id, o["sku"])
            if o["price"] == item["price"] or self.db.one(
                "SELECT 1 FROM catalogue_change WHERE item_id = ? AND new_price = ?", item["item_id"], o["price"]
            ):
                continue
            small = abs(o["price"] / item["price"] - 1) * 100 <= self.policy("CATALOGUE_TOL_PCT")
            self.db.ins(
                "catalogue_change",
                change_id=self.db.next_id("CC"),
                item_id=item["item_id"],
                old_price=item["price"],
                new_price=o["price"],
                source="API",
                status="ACCEPTED" if small else "PROPOSED",
                decided_by=None,
                created_at=self.now,
            )
            if small:
                self.db.upd("catalogue_item", dict(item_id=item["item_id"]), price=o["price"])
            n += 1
        self.db.upd("catalogue", dict(catalogue_id=cat_id), last_sync=self.now)
        self.log(actor, "PURCHASER", "Catalogue updated from supplier", doc=cat_id, changes=n)
        return n

    def decide_change(self, actor, change_id, accept):
        c = self.row("catalogue_change", "change_id", change_id)
        item = self.row("catalogue_item", "item_id", c["item_id"])
        self.catalogue(actor, item["catalogue_id"], "API")
        if c["status"] != "PROPOSED":
            raise Invalid("The change is already decided")
        self.db.upd("catalogue_change", dict(change_id=change_id), status="ACCEPTED" if accept else "REJECTED", decided_by=actor)
        if accept:
            self.db.upd("catalogue_item", dict(item_id=c["item_id"]), price=c["new_price"])
        self.log(
            actor,
            "PURCHASER",
            "Price change accepted" if accept else "Price change rejected",
            doc=c["item_id"],
            old=c["old_price"],
            new=c["new_price"],
        )

    def save_item(self, actor, cat_id, d):
        c = self.catalogue(actor, cat_id, "MANUAL")
        sku, name = (d.get("sku") or "").strip().upper(), (d.get("name") or "").strip()
        try:
            price = money(str(d.get("price") or 0))
        except ArithmeticError:
            price = D0
        if not sku or not name or price <= 0:
            raise Invalid("Article number, name and a price above zero are required")
        cat = self.row("category", "category_code", d.get("category_code"))["category_code"]
        old = self.db.one("SELECT * FROM catalogue_item WHERE item_id = ?", sku)
        if old and old["catalogue_id"] != cat_id:
            raise Invalid("This article number belongs to another catalogue")
        if old:
            self.db.upd("catalogue_item", dict(item_id=sku), name=name, price=price, category_code=cat)
        else:
            self.db.ins(
                "catalogue_item",
                item_id=sku,
                catalogue_id=cat_id,
                sku=sku,
                name=name,
                category_code=cat,
                unit="each",
                price=price,
                currency=c["currency"],
                lead_days=5,
                active=True,
            )
        self.log(actor, "PURCHASER", "Catalogue item saved", doc=sku, price=price)

    # ---- supervision -----------------------------------------------------------
    def supervisor(self, actor):
        if not self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'SUPERVISOR'", actor):
            raise Denied("Only supervision may do this")

    def denied(self, actor, txn, action, reason):
        """Called after the rollback, so that the attempt itself stays on record."""
        self.log(actor, "NONE", "Blocked attempt", txn, attempted=action, cause=reason)
        self.alert("Blocked attempt", "HIGH", txn, f"{self.pseudonym(actor)} tried '{action}'. {reason}")

    def verify_chain(self, new_only=False):
        """Every entry against its fingerprint and the entry before, every seal against the entries it covers.
        new_only: the last seal and what came after it, for the hourly run."""
        q = self.db.q
        seals = q("SELECT * FROM ledger_anchor ORDER BY first_seq")[-1 if new_only else 0 :]
        start = seals[0]["first_seq"] if seals and new_only else 1
        prev = self.db.val("SELECT hash FROM event_log WHERE seq = ?", start - 1) or GENESIS
        n, hashes, texts = 0, {}, {(t["seq"], t["field"]): t for t in q("SELECT * FROM event_text WHERE seq >= ?", start)}

        def broken(seq, reason):
            return dict(ok=False, broken_seq=seq, reason=reason, checked=n, seals=0)

        for e in q("SELECT * FROM event_log WHERE seq >= ? ORDER BY seq", start):
            fields = [
                e[k] for k in ("actor_id", "actor_role", "action", "txn_id", "doc_id", "process_id", "node_id", "detail", "prev_hash")
            ]
            if e["prev_hash"] != prev or e["hash"] != event_hash(e["seq"], e["occurred_at"], *fields):
                return broken(e["seq"], "ENTRY")
            for k, v in json.loads(e["detail"]).items():
                if isinstance(v, dict) and "sha256" in v:  # a typed text: unchanged, or deleted after its period and not before
                    t = texts.get((e["seq"], k))
                    if text_hash(t["salt"], t["text"]) != v["sha256"] if t else not self.expired(e["occurred_at"]):
                        return broken(e["seq"], "TEXT")
            prev, n = e["hash"], n + 1
            hashes[e["seq"]] = prev
        # A chain that was rewritten from some entry on fits again. The seals tell.
        for s in seals:
            covered = [hashes.get(x) for x in range(s["first_seq"], s["last_seq"] + 1)]
            if s["first_seq"] != start or None in covered or merkle(covered) != s["root_hash"]:
                return broken(s["first_seq"], "SEAL")
            start = s["last_seq"] + 1
        return dict(ok=True, broken_seq=None, reason=None, checked=n, seals=len(seals))

    def expired(self, at):
        return at.year + int(self.policy("TEXT_RETENTION_YEARS")) < self.now.year

    def delete_expired_texts(self):
        """Typed texts leave after their period. The fingerprint stays in the log, so the chain remains valid."""
        old = [
            r["seq"]
            for r in self.db.q("SELECT t.seq, occurred_at FROM event_text t JOIN event_log USING (seq) ORDER BY t.seq")
            if self.expired(r["occurred_at"])
        ]
        if old:
            self.db.con.execute("DELETE FROM event_text WHERE seq BETWEEN ? AND ?", [old[0], old[-1]])
            self.sys("Expired texts deleted", None, None, SUP, "run_controls", texts=len(old), first_entry=old[0], last_entry=old[-1])

    def readable(self, events):
        """Log entries for the screen: names for pseudonyms, and the typed texts where they still exist."""
        texts = {(t["seq"], t["field"]): t["text"] for e in events for t in self.db.q("SELECT * FROM event_text WHERE seq = ?", e["seq"])}
        for e in events:
            e["actor_id"] = self.person_of(e["actor_id"])
            d = json.loads(e.get("detail") or "{}")
            for k, v in d.items():
                if isinstance(v, dict) and "sha256" in v:
                    v = texts.get((e["seq"], k), "Deleted after the retention period")
                d[k] = (
                    self.named(v)
                    if isinstance(v, str)
                    else [self.named(x) for x in v]
                    if isinstance(v, list) and all(isinstance(x, str) for x in v)
                    else v
                )
            e["detail"] = jdump(d)
        return events

    def run_controls(self, actor="SYSTEM"):
        """Starts the daily supervision run and the hourly sealing. In operation a scheduler starts each of them."""
        if actor != "SYSTEM":
            self.supervisor(actor)
        self.flow.start(SUP, actor=actor)
        self.flow.start(SEAL, actor=actor)
        return self.verify_chain()

    def open_steps(self):
        """Every place a process should wait at, read from the documents: {(process, step, key)}."""
        q, out = self.db.q, set()
        for r in q(
            "SELECT txn_id, channel, status, (SELECT MAX(status) FROM rfq WHERE rfq.pr_id = requisition.pr_id) AS rfq FROM requisition"
        ):
            node = {
                "PENDING_APPROVAL": (LTC, "approve_contract") if r["channel"] == "LONG_TERM" else (R2O, "approve"),
                "APPROVED": (R2O, "place_order"),
                "SOURCING": (RFQ, {None: "prepare_rfq", "OPEN": "submit_bid"}.get(r["rfq"], "evaluate")),
            }.get(r["status"])
            if node:
                out.add((*node, r["txn_id"]))
        out |= {(RCV, "deliver", r["txn_id"]) for r in q("SELECT txn_id FROM purchase_order WHERE status NOT IN ('RECEIVED', 'CLOSED')")}
        out |= {
            (LTC, "wait_due", r["txn_id"])
            for r in q("""SELECT txn_id FROM requisition JOIN contract k USING (contract_id) WHERE channel = 'LONG_TERM' AND k.status = 'ACTIVE'
                    AND NOT EXISTS (SELECT 1 FROM invoice i WHERE i.contract_id = k.contract_id AND contract_seq IS NOT NULL AND i.status <> 'REFUSED'
                                    AND NOT EXISTS (SELECT 1 FROM psft_voucher p WHERE p.invoice_id = i.invoice_id))""")
        }
        out |= {
            (PAY, "correct_voucher", r["ref_id"])
            for r in q("SELECT ref_id FROM outbound_message WHERE message_type = 'VOUCHER' AND status = 'FAILED'")
        }
        out |= {(LTC, "confirm_use", r["txn_id"]) for r in q("SELECT txn_id FROM invoice WHERE status = 'TO_CONFIRM'")}
        for r in q("SELECT invoice_id, status FROM invoice WHERE status IN ('READY', 'EXCEPTION')"):
            node = (
                "review"
                if r["status"] == "READY"
                else "resolve_ap"
                if self.open_exceptions(r["invoice_id"])[0]["owner_role"] == "ACCOUNTANT"
                else "resolve_buyer"
            )
            out.add((INV, node, r["invoice_id"]))
        out |= {(PAP, "check_reading", r["reading_id"]) for r in q("SELECT reading_id FROM invoice_reading WHERE status = 'OPEN'")}
        out |= {(SUB, "accept_substitute", r["delegation_id"]) for r in q("SELECT delegation_id FROM delegation WHERE status = 'PROPOSED'")}
        return out | {(FND, "review_alert", r["alert_id"]) for r in q("SELECT alert_id FROM control_alert WHERE status = 'OPEN'")}

    def retry_command(self, actor, seq):
        """Gives a command that the process engine did not take another try, after its cause has been removed."""
        self.supervisor(actor)
        c = self.db.one("SELECT * FROM process_command WHERE seq = ? AND status = 'FAILED'", seq)
        if not c:
            raise Invalid("This command has not failed")
        self.db.upd("process_command", dict(seq=seq), status="QUEUED")
        self.log(
            actor,
            "SUPERVISOR",
            "Command repeated",
            c["business_key"] if c["business_key"].startswith("T-") else None,
            None,
            c["process_id"],
            c["node_id"],
            command=seq,
        )
        self.flow.repeat(seq)

    def compare_with_engine(self):
        """Raises a finding for each step that is open in only one of the two. Purchases that just moved are left for the next run."""
        if not self.flow.waiting:
            return
        (seq, there), here = self.flow.waiting, self.open_steps()
        moved = {
            r["k"]
            for r in self.db.q(
                "SELECT txn_id AS k FROM event_log WHERE seq > ? UNION SELECT business_key FROM process_command WHERE status = 'QUEUED'",
                seq,
            )
        }
        moved |= {r["doc_id"] for r in self.db.q("SELECT doc_id FROM event_log WHERE seq > ? AND process_id IN (?, ?)", seq, SUB, PAP)}
        moved |= {
            r["alert_id"]
            for r in self.db.q("SELECT alert_id FROM control_alert a WHERE txn_id IN (SELECT txn_id FROM event_log WHERE seq > ?)", seq)
        }
        for place in sorted(here ^ there, key=str):
            process, node, key = place
            txn = self.db.val("SELECT txn_id FROM invoice WHERE invoice_id = ?", key) or (
                key if self.db.one("SELECT 1 FROM txn WHERE txn_id = ?", key) else None
            )
            if key not in moved and txn not in moved:
                self.alert(
                    "Process out of step",
                    "HIGH",
                    txn,
                    f"{process}.{node} for {key} is open only in {'P2P' if place in here else 'Flowable'}",
                )

    def step_run_controls(self, v):
        actor, today = v.get("actor") or "SYSTEM", self.now.date()
        role = "SYSTEM" if actor == "SYSTEM" else "SUPERVISOR"
        thr = self.policy("RFQ_THRESHOLD_EUR")
        since = today - timedelta(days=int(self.policy("SPLIT_WINDOW_DAYS")))
        for r in self.db.q(
            f"""SELECT requester_id, supplier_id, COUNT(*) AS n, SUM(total_eur) AS s, MAX(txn_id) AS txn FROM requisition
                              WHERE channel = 'ONE_OFF' AND supplier_id IS NOT NULL AND status NOT IN {CLOSED} AND total_eur < ?
                              AND CAST(created_at AS DATE) >= ? GROUP BY requester_id, supplier_id HAVING COUNT(*) > 1 AND SUM(total_eur) >= ?""",  # noqa: S608  fixed list of states
            thr,
            since,
            thr,
        ):
            self.alert(
                "Possible order splitting",
                "HIGH",
                r["txn"],
                f"{self.pseudonym(r['requester_id'])}: {r['n']} requisitions with {r['supplier_id']}, together EUR {r['s']:,.2f}, each below the sourcing threshold",
            )
        self.watch_colleagues(thr, since)
        for r in self.db.q(
            f"""SELECT q.requester_id, q.supplier_id, l.level, l.above_eur, COUNT(*) AS n, SUM(q.total_eur) AS s, MAX(q.txn_id) AS txn
                              FROM requisition q JOIN approval_level l ON l.ent_code = q.ent_code AND l.valid_from <= ? AND (l.valid_to IS NULL OR l.valid_to >= ?)
                              WHERE q.supplier_id IS NOT NULL AND q.status NOT IN {CLOSED} AND q.total_eur <= l.above_eur AND CAST(q.created_at AS DATE) >= ?
                              GROUP BY 1, 2, 3, 4 HAVING COUNT(*) > 1 AND SUM(q.total_eur) > l.above_eur ORDER BY 1, 2, 3""",  # noqa: S608  fixed list of states
            today,
            today,
            since,
        ):
            self.alert(
                "Possible splitting below an approval level",
                "HIGH",
                r["txn"],
                f"{self.pseudonym(r['requester_id'])}: {r['n']} requisitions with {r['supplier_id']}, together EUR {r['s']:,.2f}, each without approval level {r['level']} (above EUR {r['above_eur']:,.0f})",
            )
        for r in self.db.q(
            """SELECT q.txn_id, q.total_eur, s.level, s.approver_id, s.acting_id FROM approval_step s JOIN requisition q USING (pr_id)
                              WHERE s.status = 'APPROVED' AND s.acting_id <> s.approver_id AND q.total_eur > (SELECT MIN(above_eur) FROM approval_level l
                              WHERE l.ent_code = q.ent_code AND l.level > 1 AND l.valid_from <= ? AND (l.valid_to IS NULL OR l.valid_to >= ?)) ORDER BY s.step_id""",
            today,
            today,
        ):
            self.alert(
                "Large approval by a substitute",
                "LOW",
                r["txn_id"],
                f"{self.pseudonym(r['acting_id'])} approved EUR {r['total_eur']:,.2f} for {self.pseudonym(r['approver_id'])}",
            )
        for k in self.db.q("SELECT * FROM contract WHERE status = 'ACTIVE' AND terminated_to IS NULL"):
            notice = k["end_date"] - timedelta(days=k["notice_days"])
            if today <= notice <= today + timedelta(days=60):
                self.alert("Contract notice date", "LOW", None, f"{k['title']}: decide on renewal by {notice}")
                self.notice_due(k, notice)
        for s in self.db.q("SELECT * FROM supplier WHERE payment_terms_days > ?", self.policy("TERMS_MAX_DAYS")):
            self.alert("Payment term above maximum", "MEDIUM", None, f"{s['name']}: {s['payment_terms_days']} days")
        self.apply_index()
        self.remind()
        self.compare_with_engine()
        self.delete_expired_texts()
        self.log(
            actor,
            role,
            "Automatic controls run",
            proc=SUP,
            node="run_controls",
            open_findings=self.db.val("SELECT COUNT(*) FROM control_alert WHERE status = 'OPEN'"),
        )

    def check_log(self, v, proc, node, new_only):
        actor, chain = v.get("actor") or "SYSTEM", self.verify_chain(new_only)
        self.log(actor, "SYSTEM" if actor == "SYSTEM" else "SUPERVISOR", "Event log verified", proc=proc, node=node, **chain)
        if not chain["ok"]:
            self.alert(
                "Event log altered",
                "HIGH",
                None,
                f"The entries from {chain['broken_seq']} on do not match their seal"
                if chain["reason"] == "SEAL"
                else f"Entry {chain['broken_seq']} does not match its fingerprint",
            )
        return dict(chainOk=chain["ok"])

    def step_verify_chain(self, v):
        """The whole log with all seals, once a day."""
        return self.check_log(v, SUP, "verify_chain", False)

    def step_check_new(self, v):
        """The entries since the last seal, every hour."""
        return self.check_log(v, SEAL, "check_new", True)

    def step_anchor(self, v):
        """Seals the closed hours. An altered log is never sealed."""
        if not v["chainOk"]:
            return
        actor, first, n = v.get("actor") or "SYSTEM", (self.db.val("SELECT MAX(last_seq) FROM ledger_anchor") or 0) + 1, 0
        for r in self.db.q(
            "SELECT date_trunc('hour', occurred_at) AS h, MAX(seq) AS s FROM event_log WHERE seq >= ? AND occurred_at < date_trunc('hour', CAST(? AS TIMESTAMP)) GROUP BY 1 ORDER BY 1",
            first,
            self.now,
        ):
            root = merkle(
                [x["hash"] for x in self.db.q("SELECT hash FROM event_log WHERE seq BETWEEN ? AND ? ORDER BY seq", first, r["s"])]
            )
            self.db.ins("ledger_anchor", anchor_hour=r["h"], first_seq=first, last_seq=r["s"], root_hash=root, sealed_at=self.now)
            first, n = r["s"] + 1, n + 1
        self.log(actor, "SYSTEM" if actor == "SYSTEM" else "SUPERVISOR", "Closed hours sealed", proc=SEAL, node="anchor", hours=n)

    def review_alert(self, actor, alert_id, confirmed, conclusion):
        self.supervisor(actor)
        a = self.row("control_alert", "alert_id", alert_id)
        if a["status"] != "OPEN" or not (conclusion or "").strip():
            raise Invalid("Write a conclusion for an open finding")
        self.db.upd(
            "control_alert",
            dict(alert_id=alert_id),
            status="REVIEWED",
            reviewed_by=actor,
            conclusion=("Confirmed: " if confirmed else "No issue: ") + conclusion.strip(),
        )
        self.log(
            actor,
            "SUPERVISOR",
            "Finding reviewed",
            a["txn_id"],
            alert_id,
            FND,
            "corrective" if confirmed else "review_alert",
            confirmed=confirmed,
            conclusion=conclusion,
        )
        self.flow.complete(FND, "review_alert", alertId=alert_id, confirmed=confirmed)
        if confirmed:
            self.flow.complete(FND, "corrective", alertId=alert_id)

    def step_record_conclusion(self, v):
        self.sys(
            "Conclusion recorded", self.row("control_alert", "alert_id", v["alertId"])["txn_id"], v["alertId"], FND, "record_conclusion"
        )

    def tamper(self, actor, on):
        """Demonstration: changes one stored approval behind the application's back, or restores it."""
        self.supervisor(actor)
        saved = self.db.state("tamper")
        if on and not saved:
            e = self.db.one("SELECT seq, detail FROM event_log WHERE action = 'Approved' ORDER BY seq LIMIT 1")
            if not e:
                raise Invalid("There is no approval to alter yet")
            self.db.set_state("tamper", json.dumps([e["seq"], e["detail"]]))
            self.db.upd("event_log", dict(seq=e["seq"]), detail='{"comment": "altered"}')
        elif saved and not on:
            seq, detail = json.loads(saved)
            self.db.upd("event_log", dict(seq=seq), detail=detail)
            self.db.con.execute("DELETE FROM demo_state WHERE k = 'tamper'")
        return self.verify_chain()

    def accruals(self):
        """Received but not invoiced, to be accrued at period end."""
        rows = self.db.q("""SELECT p.txn_id, p.po_id, p.ent_code, s.name AS supplier, l.description, l.qty_received - l.qty_invoiced AS qty, l.unit_price, p.currency, l.group_acct, l.local_acct
                            FROM po_line l JOIN purchase_order p USING (po_id) JOIN supplier s USING (supplier_id) WHERE l.qty_received > l.qty_invoiced ORDER BY p.po_id, l.line_no""")
        for r in rows:
            r["amount"] = money(r["qty"] * r.pop("unit_price"))
            r["amount_eur"] = self.eur(r["amount"], r["currency"])
        return rows


def vendor_api(items):
    """Stand-in for the supplier's catalogue interface: one small and one large price change against the list price."""
    new = {"DOCK-1": Decimal("151.98"), "MON-27": Decimal("315.00")}
    return [dict(sku=i["sku"], price=new.get(i["sku"], i["price"])) for i in items]
