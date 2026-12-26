"""Invoices without embedded data: PDFs with text, scans and photos.

The reader proposes, an accountant compares with the page and confirms. Only then does an invoice exist, and it
takes the same way as an e-invoice. Nobody can confirm a page without looking at the fields: missing values stay empty.
"""

import hashlib
import io
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from functools import lru_cache

from . import einvoice, pdfread
from .contracts import D0
from .errors import Denied, Invalid

PAP = "paper_intake"
HEAD = (
    "doc_type",
    "number",
    "issue_date",
    "currency",
    "supplier_id",
    "ent_code",
    "order_ref",
    "contract_ref",
    "corrects",
    "iban",
    "net",
    "tax",
    "gross",
)
LINE = ("description", "qty", "unit_price", "net", "rate", "po_line_no")
AMOUNTS = {"net", "tax", "gross", "qty", "unit_price", "rate"}
SENSITIVE = {
    "supplier_id",
    "iban",
    "currency",
    "net",
    "tax",
    "gross",
    "doc_type",
    "order_ref",
    "contract_ref",
}  # typed by hand: another accountant releases the invoice
GST, QST = re.compile(r"\d{9} ?RT ?\d{4}"), re.compile(r"\d{10} ?TQ ?\d{4}")
BANK = re.compile(
    r"\biban\b|routing|\baba\b|\bach\b|account (?:no|number)|bank (?:details|account)|wire transfer|transit|coordonn[ée]es bancaires|compte bancaire|\bRIB\b|virement|bankverbindung|cuenta bancaria",
    re.I,
)
# Canada and Québec: from these totals the page needs more details for the tax credit (SOR/91-45 s. 3, T-0.1 r. 2 s. 201R3 to 201R5)
CAD_NUMBERS, CAD_BUYER = 100, 500
METHOD = {"TEXT": "PDF with text", "OCR": "Scan or photo", "NONE": "Typed from the page"}


@lru_cache(maxsize=16)
def words(raw):
    """Reading a scan takes seconds. The result is kept, so that the page is read before the database is locked."""
    return pdfread.pages(raw)


def is_page(raw):
    """True for a picture or a PDF without embedded invoice data. Raises ValueError for files nobody can open."""
    if pdfread.is_image(raw):
        return True
    if raw.lstrip()[:5] != b"%PDF-":
        return False
    return not einvoice.has_data(raw)


def value(k, x):
    """One value from the form or the proposal in its stored form: text, or None when empty."""
    if x is None or not str(x).strip():
        return None
    x = " ".join(str(x).split())
    if k in AMOUNTS:
        if re.fullmatch(
            r"\d+,\d{1,3}" if k == "rate" else r"\d+,\d{1,2}", x
        ):  # a decimal comma. 1,234 stays refused, because it can mean both
            x = x.replace(",", ".")
        try:
            n = Decimal(x)
        except InvalidOperation as e:
            raise Invalid("Amounts and quantities must be numbers") from e
        if not n.is_finite() or abs(n) > 10**12:
            raise Invalid("Amounts and quantities must be numbers")
        return f"{n.normalize():f}"
    if k == "po_line_no":
        if not re.fullmatch(r"\d{1,6}", x):
            raise Invalid("The order line must be a number")
        return str(int(x))
    return re.sub(r"\s", "", x).upper() if k == "iban" else x[:300]


def shown(raw, n, turn, dpi=110):
    """The page as the reader saw it: upright, as PNG."""
    im = pdfread.turned(pdfread.picture(pdfread.open_file(raw)[n], dpi), turn)
    im.thumbnail((1400, 2000))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class Paper:
    # ---- arrival and reading ---------------------------------------------------
    def receive_page(self, raw, channel="EMAIL", txn=None, truth=None):
        """Takes in a file without invoice data and lets the reader work on it."""
        pdfread.open_file(raw)  # refuses damaged and oversized files at once
        sha = hashlib.sha256(raw).hexdigest()
        if same := self.db.val("SELECT reading_id FROM invoice_reading WHERE source_sha256 = ? AND status <> 'RETURNED'", sha):
            raise Invalid(f"This file has already arrived as {same}")
        rid = self.db.next_id("RD")
        self.db.ins(
            "invoice_reading",
            reading_id=rid,
            txn_id=txn,
            ent_code=self.db.val("SELECT ent_code FROM txn WHERE txn_id = ?", txn),
            source_file=raw,
            source_sha256=sha,
            channel=channel,
            method="NONE",
            proposal="{}",
            confirmed=None,
            second_person=False,
            status="RECEIVED",
            invoice_id=None,
            received_at=self.now,
            checked_by=None,
            checked_at=None,
        )
        if truth:  # simulated suppliers only: what stands on the page, for the scripted accountant
            self.db.set_state("page:" + rid, json.dumps(truth, default=str))
        self.flow.start(PAP, readingId=rid)
        return rid

    def step_recognise(self, v):
        """Reads the page. Whatever is not found stays empty."""
        r = self.row("invoice_reading", "reading_id", v["readingId"])
        q, pages = self.db.q, words(r["source_file"])
        p = pdfread.propose(
            pages,
            q("SELECT * FROM supplier"),
            q("SELECT * FROM ent"),
            order=lambda c: self.db.one("SELECT 1 FROM purchase_order WHERE po_id = ?", c),
            contract=lambda c: self.db.one("SELECT 1 FROM contract WHERE contract_id = ? AND contract_type = 'LONG_TERM'", c),
        )
        f, text = p["fields"], " ".join(w[0] for x in pages for w in x["words"])
        method = "NONE" if not text else "OCR" if any(x["method"] == "OCR" for x in pages) else "TEXT"
        found, known = (
            "".join(re.findall(r"\w", text)).upper(),
            q("SELECT supplier_invoice_no AS no FROM invoice WHERE supplier_id = ? AND status = 'POSTED'", f["supplier_id"]["value"]),
        )
        fixes = [
            x["no"]
            for x in known
            if x["no"] != f["number"]["value"] and len(x["no"]) > 4 and "".join(re.findall(r"\w", x["no"])).upper() in found
        ]
        f["corrects"] = pdfread.field(fixes[0], 0.9) if fixes and f["doc_type"]["value"] == "CREDIT_NOTE" else pdfread.field(None)
        txn = r["txn_id"] or self.txn_of(f["order_ref"]["value"], f["contract_ref"]["value"])
        self.order_lines(f["order_ref"]["value"], p["lines"])
        p.update(
            pages=[dict(method=x["method"], turn=x["turn"]) for x in pages],
            gst=bool(GST.search(text)),
            qst=bool(QST.search(text)),
            bank=bool(BANK.search(text)),
        )
        self.db.upd(
            "invoice_reading",
            dict(reading_id=r["reading_id"]),
            method=method,
            proposal=json.dumps(p, default=str),
            txn_id=txn,
            status="OPEN",
            ent_code=self.db.val("SELECT ent_code FROM txn WHERE txn_id = ?", txn),
        )
        unsure = sorted(
            k
            for k, x in f.items()
            if x["value"] is None
            and k in ("number", "issue_date", "currency", "supplier_id", "net", "tax", "gross")
            or x["value"] is not None
            and x["conf"] < pdfread.SURE
        )
        self.sys(
            "Page read", txn, r["reading_id"], PAP, "recognise", method=method, pages=len(pages), uncertain=unsure, lines=len(p["lines"])
        )

    def txn_of(self, order, contract):
        return self.db.val("SELECT txn_id FROM purchase_order WHERE po_id = ?", order) or self.db.val(
            "SELECT txn_id FROM requisition WHERE contract_id = ?", contract
        )

    def order_lines(self, order, lines):
        """Proposes the order line for each printed line: by similar text and equal price."""
        free = self.db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", order)
        for l in lines:

            def fit(p, l=l):
                price = l["unit_price"]["value"]
                return SequenceMatcher(None, p["description"].lower(), str(l["description"]["value"] or "").lower()).ratio() + (
                    0.5 if price == p["unit_price"] else 0
                )

            best = max(free, key=fit, default=None)
            hit = best and fit(best) >= 0.6 and l["net"]["value"] is not None and l["net"]["value"] > 0
            l["po_line_no"] = pdfread.field(best["line_no"], min(0.95, fit(best))) if hit else pdfread.field(None)
            if hit:
                free.remove(best)

    # ---- what the accountant sees ------------------------------------------------
    def reading(self, rid):
        r = self.row("invoice_reading", "reading_id", rid)
        p, c = json.loads(r["proposal"]), json.loads(r["confirmed"] or "null")
        sup, ent = (
            self.db.one(f"SELECT * FROM {t} WHERE {k} = ?", (c or {}).get(k) or (p.get("fields") or {}).get(k, {}).get("value"))  # noqa: S608  names from the program
            for t, k in (("supplier", "supplier_id"), ("ent", "ent_code"))
        )
        r.pop("source_file")
        return r | dict(
            proposal=p,
            confirmed=c,
            hints=self.page_hints(r, p, sup, ent) if p else [],
            sure=pdfread.SURE,
            order_lines=self.db.q(
                "SELECT po_id, line_no, description, qty, unit_price FROM po_line JOIN purchase_order USING (po_id) WHERE txn_id = ? ORDER BY line_no",
                r["txn_id"],
            ),
        )

    def proposed(self, rid):
        """The proposal as if it was confirmed unchanged."""
        p = json.loads(self.row("invoice_reading", "reading_id", rid)["proposal"])
        return {k: x["value"] for k, x in p["fields"].items()} | dict(lines=[{k: l[k]["value"] for k in LINE} for l in p["lines"]])

    def page_hints(self, r, p, sup, ent):
        """Remarks for the accountant. They never block."""
        out, f = [], p["fields"]
        gross, country = Decimal(f["gross"]["value"] or 0), ent and ent["country"]
        if r["method"] == "NONE":
            out.append("The page could not be read automatically. Please type the values from the page.")
        if not f["order_ref"]["value"] and not f["contract_ref"]["value"]:
            out.append("No order or contract number of this system was found on the page.")
        if p["bank"] and not f["iban"]["value"]:
            out.append(
                "The page seems to show a bank account that was not read. Compare it with the supplier data in PSFT, and enter the IBAN if there is one."
            )
        if country == "CA" and r["method"] != "NONE":
            if gross >= CAD_NUMBERS and not p["gst"] and sup and sup["country"] == "CA":
                out.append("The supplier's GST number was not found. From CAD 100 the tax credit needs it on the invoice.")
            if gross >= CAD_NUMBERS and not p["qst"] and sup and sup["state_province"] == ent["state_province"] == "QC":
                out.append("The supplier's QST number was not found. From CAD 100 the tax credit in Québec needs it on the invoice.")
            if gross >= CAD_BUYER:
                out.append(
                    "From CAD 500 the invoice must also show our name, the terms of payment and a description. Please check the page."
                )
        if country in ("DE", "FR") and sup and sup["country"] == country:
            out.append("Supplier and buyer are in the same country. An e-invoice may be mandatory here. Please ask the supplier for one.")
        return out

    def sees_page(self, actor, ent):
        return bool(
            self.db.one(
                "SELECT 1 FROM role_assignment WHERE person_id = ? AND (role = 'SUPERVISOR' OR role = 'ACCOUNTANT' AND (ent_code = ? OR CAST(? AS VARCHAR) IS NULL))",
                actor,
                ent,
                ent,
            )
        )

    def imports(self, actor):
        with self.db.lock:
            return bool(self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'ACCOUNTANT'", actor))

    def may_import(self, actor):
        """Any accountant may hand in an invoice, like a supplier by e-mail. It goes to the entity it belongs to."""
        if not self.imports(actor):
            raise Denied("Only accountants import invoices")

    def free_pages(self, actor):
        """Open pages that belong to no order or contract yet. Every accountant can take them."""
        return (
            self.db.q(
                "SELECT reading_id, received_at, method FROM invoice_reading WHERE status = 'OPEN' AND txn_id IS NULL ORDER BY reading_id"
            )
            if self.sees_page(actor, None)
            else []
        )

    # ---- decision ------------------------------------------------------------------
    def may_check(self, actor, r, ent=None):
        ent = ent or r["ent_code"]
        if ent:
            self.need_role(actor, "ACCOUNTANT", ent)
        elif not self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'ACCOUNTANT'", actor):
            raise Denied("Only accountants check invoice pages")
        if r["txn_id"]:
            self.not_involved(r["txn_id"], actor)
        if r["status"] != "OPEN":
            raise Invalid("This page has already been checked")

    def check_page(self, actor, rid, p):
        r = self.row("invoice_reading", "reading_id", rid)
        return self.confirm_page(actor, r, p.get("values")) if p.get("accept", True) else self.return_page(actor, r, p.get("reason"))

    def confirm_page(self, actor, r, values):
        """The accountant vouches for the values. From here on the page counts like an e-invoice."""
        self.may_check(actor, r)
        rid, proposal = r["reading_id"], json.loads(r["proposal"])
        try:
            c = {k: value(k, values.get(k)) for k in HEAD}
            c["lines"] = [x for x in ({k: value(k, l.get(k)) for k in LINE} for l in values["lines"][:500]) if any(x.values())]
        except (AttributeError, KeyError, TypeError) as e:
            raise Invalid("The confirmed values are incomplete") from e
        d = self.as_invoice(c)
        txn = self.txn_of(c["order_ref"], c["contract_ref"])
        ent = self.db.val("SELECT ent_code FROM txn WHERE txn_id = ?", txn) or c["ent_code"]
        self.may_check(actor, dict(r, txn_id=txn or r["txn_id"]), ent)
        was = {k: value(k, proposal["fields"][k]["value"]) for k in HEAD}
        changed = [k for k in HEAD if c[k] != was[k]]
        read = [{k: value(k, l[k]["value"]) for k in LINE} for l in proposal["lines"]]
        second = bool(SENSITIVE & set(changed))
        self.db.upd(
            "invoice_reading",
            dict(reading_id=rid),
            confirmed=json.dumps(c),
            status="CONFIRMED",
            second_person=second,
            checked_by=actor,
            checked_at=self.now,
            txn_id=txn,
            ent_code=ent,
        )
        inv = self.intake(
            self.db.val("SELECT source_file FROM invoice_reading WHERE reading_id = ?", rid),
            r["channel"],
            None,
            dict(d, profile=METHOD[r["method"]], reading_id=rid),
        )
        txn = self.db.val("SELECT txn_id FROM invoice WHERE invoice_id = ?", inv)
        self.db.upd("invoice_reading", dict(reading_id=rid), txn_id=txn)

        def shown(k, x):
            return "none" if x is None else "…" + x[-4:] if k == "iban" else x  # the log gets no complete bank account

        self.log(
            actor,
            "ACCOUNTANT",
            "Page compared and confirmed",
            txn,
            rid,
            PAP,
            "check_reading",
            invoice=inv,
            corrected=[f"{k}: {shown(k, was[k])} > {shown(k, c[k])}" for k in changed],
            lines_corrected=sum(a != b for a, b in zip(c["lines"], read)) + abs(len(c["lines"]) - len(read)),
            second_person=second,
        )
        self.flow.complete(PAP, "check_reading", readingId=rid, confirmed=True)
        return inv

    def return_page(self, actor, r, reason):
        self.may_check(actor, r)
        if not (reason or "").strip():
            raise Invalid("Tell the supplier what is missing or wrong")
        rid = r["reading_id"]
        self.db.upd("invoice_reading", dict(reading_id=rid), status="RETURNED", checked_by=actor, checked_at=self.now)
        if r["txn_id"]:
            self.outbox(r["txn_id"], "SUPPLIER", "PAGE_RETURNED", rid, dict(reason=reason.strip()))
        self.log(actor, "ACCOUNTANT", "Page not accepted", r["txn_id"], rid, PAP, "check_reading", reason=reason.strip())
        self.flow.complete(PAP, "check_reading", readingId=rid, confirmed=False)

    def step_send_back(self, v):
        r = self.row("invoice_reading", "reading_id", v["readingId"])
        self.sys(
            "Page sent back to the supplier" if r["txn_id"] else "Page closed, the sender must be told by hand",
            r["txn_id"],
            r["reading_id"],
            PAP,
            "send_back",
        )

    # ---- the confirmed values as an invoice ------------------------------------------
    def as_invoice(self, c):
        """The same dictionary as einvoice.read(), after the same arithmetic checks."""
        need = dict(
            number="Enter the invoice number",
            issue_date="Enter the invoice date",
            currency="Enter the currency with three letters",
            supplier_id="Choose the supplier",
            ent_code="Choose the entity",
            net="Enter net amount, tax and total",
            tax="Enter net amount, tax and total",
            gross="Enter net amount, tax and total",
        )
        for k, text in need.items():
            if c[k] is None:
                raise Invalid(text)
        if c["doc_type"] not in ("INVOICE", "CREDIT_NOTE", "ADVANCE"):
            raise Invalid("Choose the type of document")
        if not self.db.one("SELECT 1 FROM fx_rate WHERE currency = ?", c["currency"]):
            raise Invalid("Enter the currency with three letters")
        try:
            day = date.fromisoformat(c["issue_date"])
        except ValueError as e:
            raise Invalid("Enter the invoice date") from e
        if day > self.now.date():
            raise Invalid("The invoice date lies in the future")
        s, ent = (
            self.db.one("SELECT * FROM supplier WHERE supplier_id = ?", c["supplier_id"]),
            self.db.one("SELECT * FROM ent WHERE ent_code = ?", c["ent_code"]),
        )
        if not s:
            raise Invalid("Choose the supplier")
        if not ent:
            raise Invalid("Choose the entity")
        if (
            c["order_ref"]
            and not self.db.one("SELECT 1 FROM purchase_order WHERE po_id = ?", c["order_ref"])
            or c["contract_ref"]
            and not self.db.one("SELECT 1 FROM contract WHERE contract_id = ? AND contract_type = 'LONG_TERM'", c["contract_ref"])
        ):
            raise Invalid("The order or contract number does not exist. Correct it, or leave the field empty")
        net, tax, gross = Decimal(c["net"]), Decimal(c["tax"]), Decimal(c["gross"])
        if gross <= 0 or net < 0 or tax < 0:
            raise Invalid("Enter amounts without a minus sign. The type of document says whether it is a credit note")
        if not c["lines"]:
            raise Invalid("Enter at least one line")
        lines, single = [], (tax * 100 / net).quantize(Decimal("0.00001")).normalize() if net else D0
        for l in c["lines"]:
            if not (l["description"] and l["qty"] and l["net"]) or not Decimal(l["qty"]):
                raise Invalid("Each line needs a description, a quantity and a net amount")
            qty, amount = Decimal(l["qty"]), Decimal(l["net"])
            price = Decimal(l["unit_price"]) if l["unit_price"] else amount / qty
            if abs(price * qty - amount) > Decimal("0.05"):  # a discount on the line
                price = amount / qty
            lines.append(
                dict(
                    description=l["description"],
                    qty=qty,
                    unit_price=price,
                    net=amount,
                    rate=Decimal(l["rate"]) if l["rate"] else single,
                    category=None,
                    po_line_no=int(l["po_line_no"]) if l["po_line_no"] else None,
                    extra=False,
                )
            )
        d = dict(
            format="PAGE",
            profile="",
            period=None,
            type_code=None,
            number=c["number"],
            issue_date=day,
            tax_point=None,
            currency=c["currency"],
            order_ref=c["order_ref"],
            contract_ref=c["contract_ref"],
            corrects=c["corrects"],
            supplier_tax_id=s["tax_id"],
            supplier_name=s["name"],
            buyer_tax_id=ent["tax_id"],
            buyer_name=ent["name"],
            ent_code=ent["ent_code"],
            ibans=[c["iban"]] if c["iban"] else [],
            net=net,
            tax=tax,
            gross=gross,
            due=gross,
            lines=lines,
            doc_type=c["doc_type"],
        )
        try:
            einvoice.check_sums(d, [])
        except ValueError as e:
            raise Invalid(str(e)) from e
        return d

    def document(self, i):
        """The content of an invoice: from its file, or from the values confirmed by an accountant."""
        if i["source_format"] != "PAGE":
            return einvoice.read(i["source_file"])
        return self.as_invoice(json.loads(self.db.val("SELECT confirmed FROM invoice_reading WHERE invoice_id = ?", i["invoice_id"])))

    def typed_by(self, inv):
        """Who typed an amount, the bank account or the supplier of this invoice by hand. This person does not release it."""
        return self.db.val("SELECT checked_by FROM invoice_reading WHERE invoice_id = ? AND second_person", inv)
