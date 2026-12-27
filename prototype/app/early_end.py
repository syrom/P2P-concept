"""Ending early: withdraw a requisition, close an order, terminate a contract.

The person decides and gives a reason. The process early_end then releases the budget and informs the supplier.
"""

from datetime import date, timedelta
from decimal import Decimal

from .contracts import LTC
from .errors import Denied, Invalid

EARLY = "early_end"
R2O, RCV = "requisition_to_order", "receive_and_confirm"
D0 = Decimal(0)


class EarlyEnd:
    def early(self, txn, nxt):
        """What can still be ended early and who may do it: {action, people}, or None."""
        pr = self.db.one("SELECT * FROM requisition WHERE txn_id = ?", txn)
        if not pr or nxt and nxt["action"] == "system":
            return None
        if pr["status"] in ("PENDING_APPROVAL", "SOURCING", "APPROVED"):
            return dict(action="withdraw", people=[pr["requester_id"]])
        if pr["status"] != "ORDERED" or self.db.one(
            """SELECT txn_id FROM invoice WHERE txn_id = ? AND status NOT IN ('POSTED', 'REFUSED')
               UNION SELECT txn_id FROM invoice_reading WHERE txn_id = ? AND status IN ('RECEIVED', 'OPEN')""",
            txn,
            txn,
        ):
            return None
        buyers = [
            r["person_id"]
            for r in self.db.q(
                "SELECT person_id FROM role_assignment WHERE role = 'PURCHASER' AND ent_code = ? ORDER BY person_id",
                pr["ent_code"],
            )
        ]
        if pr["channel"] == "LONG_TERM":
            k = self.row("contract", "contract_id", pr["contract_id"])
            open_ = k["contract_type"] == "LONG_TERM" and k["status"] == "ACTIVE" and not k["terminated_to"]
            if not open_ or self.db.one("SELECT 1 FROM contract WHERE amends_contract_id = ? AND status = 'DRAFT'", k["contract_id"]):
                return None
            return dict(
                action="terminate", people=buyers, earliest=self.now.date() + timedelta(days=k["notice_days"]), latest=k["end_date"]
            )
        po = self.row("purchase_order", "txn_id", txn)
        returned = self.db.one("SELECT 1 FROM receipt_line JOIN receipt USING (receipt_id) WHERE po_id = ? AND qty < 0", po["po_id"])
        if po["status"] not in ("SENT", "PARTLY_RECEIVED") or returned or self.open_advances(txn):
            return None
        return dict(action="close_order", people=sorted({pr["requester_id"], *buyers}))

    def end_early(self, actor, txn, action, p):
        """One entry point for the three actions. p: reason, for contracts also the last day (to) and agreed."""
        self.tick()
        may = self.early(txn, self.next_action(txn))
        if not may or may["action"] != action:
            raise Invalid("This is not possible in the present state. Open invoices and advances come first")
        if actor not in may["people"]:
            raise Denied("Only the requester or, for orders and contracts, a purchaser of the entity can do this")
        reason = (p.get("reason") or "").strip()
        if not reason:
            raise Invalid("Give a reason")
        getattr(self, action)(actor, self.row("requisition", "txn_id", txn), reason, p)

    def withdraw(self, actor, pr, reason, p):
        long_term = pr["channel"] == "LONG_TERM"
        self.db.upd("requisition", dict(pr_id=pr["pr_id"]), status="WITHDRAWN")
        self.log(actor, "REQUESTER", "Requisition withdrawn", pr["txn_id"], pr["pr_id"], EARLY, "start_early", reason=reason)
        self.flow.cancel(LTC if long_term else R2O, txnId=pr["txn_id"])
        self.flow.start(EARLY, txnId=pr["txn_id"], kind="WITHDRAWN")

    def close_order(self, actor, pr, reason, p):
        po = self.row("purchase_order", "pr_id", pr["pr_id"])
        self.db.upd("purchase_order", dict(po_id=po["po_id"]), status="CLOSED", closed_by=actor, closed_at=self.now)
        role = "REQUESTER" if actor == pr["requester_id"] else "PURCHASER"
        self.log(actor, role, "Order closed early", pr["txn_id"], po["po_id"], EARLY, "start_early", reason=reason)
        self.flow.cancel(RCV, txnId=pr["txn_id"])
        self.flow.start(EARLY, txnId=pr["txn_id"], kind="CLOSED")

    def terminate(self, actor, pr, reason, p):
        k, today = self.row("contract", "contract_id", pr["contract_id"]), self.now.date()
        try:
            last = date.fromisoformat(str(p.get("to")))
        except ValueError as e:
            raise Invalid("Enter the last day of the contract") from e
        if not today <= last <= k["end_date"]:
            raise Invalid(f"The last day lies between today and {k['end_date']}")
        if last < today + timedelta(days=k["notice_days"]) and not p.get("agreed"):
            raise Invalid(f"The notice period is {k['notice_days']} days. An earlier day needs the agreement of the supplier")
        off = self.db.q(
            "SELECT seq FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED' AND service_from > ? ORDER BY seq",
            k["contract_id"],
            last,
        )
        for s in off:
            self.db.upd("contract_schedule", dict(contract_id=k["contract_id"], seq=s["seq"]), status="CANCELLED")
        over = not self.planned(k["contract_id"])
        self.db.upd(
            "contract",
            dict(contract_id=k["contract_id"]),
            terminated_to=last,
            terminated_by=actor,
            **(dict(status="TERMINATED") if over else {}),
        )
        info = dict(last_day=last, instalments_cancelled=len(off), supplier_agreed=bool(p.get("agreed")), reason=reason)
        self.log(actor, "PURCHASER", "Contract terminated", pr["txn_id"], k["contract_id"], EARLY, "start_early", **info)
        if over:
            self.flow.cancel(LTC, txnId=pr["txn_id"])
        self.flow.start(EARLY, txnId=pr["txn_id"], kind="TERMINATED")

    # ---- automatic step ----------------------------------------------------------
    def step_release_rest(self, v):
        pr = self.row("requisition", "txn_id", v["txnId"])
        doc, freed = getattr(self, "free_" + v["kind"].lower())(pr)
        self.sys("Rest of the budget released", v["txnId"], doc, EARLY, "release_rest", released_eur=sum(freed.values(), D0))

    def free_withdrawn(self, pr):
        freed = self.balances("PRE_ENCUMBRANCE", pr["pr_id"])
        self.release_budget(pr)
        self.db.con.execute("UPDATE approval_step SET status = 'CANCELLED' WHERE pr_id = ? AND status = 'PENDING'", [pr["pr_id"]])
        if pr["channel"] == "LONG_TERM":
            self.db.upd("contract", dict(contract_id=pr["contract_id"]), status="ENDED")
        rfq = self.db.one("SELECT * FROM rfq WHERE pr_id = ? AND status IN ('OPEN', 'BIDS_IN')", pr["pr_id"])
        if rfq:
            self.db.upd("rfq", dict(rfq_id=rfq["rfq_id"]), status="CANCELLED")
            for b in self.db.q("SELECT supplier_id FROM rfq_bid WHERE rfq_id = ? ORDER BY supplier_id", rfq["rfq_id"]):
                self.outbox(pr["txn_id"], "SUPPLIER", "RFQ_CANCELLED", rfq["rfq_id"], dict(rfq=rfq["rfq_id"], supplier=b["supplier_id"]))
        return pr["pr_id"], freed

    def free_closed(self, pr):
        po = self.row("purchase_order", "pr_id", pr["pr_id"])
        lines = self.db.q("SELECT * FROM po_line WHERE po_id = ? ORDER BY line_no", po["po_id"])
        open_ = self.balances("ENCUMBRANCE", po["po_id"])
        rest = {l["line_no"]: (l["qty"] - max(l["qty_received"], l["qty_invoiced"])) * l["unit_price"] for l in lines}
        if all(l["qty_invoiced"] >= l["qty_received"] for l in lines):
            freed = open_  # no invoice will follow
        else:
            parts = self.parts_by_line(pr, rest, self.eur(sum(rest.values()), po["currency"]))
            freed = {b: min(x, open_.get(b, D0)) for b, x in parts.items()}
        self.move_all({b: -x for b, x in freed.items()}, "ENCUMBRANCE", "PO", po["po_id"])
        not_wanted = [dict(line=l["line_no"], quantity=l["qty"] - l["qty_received"]) for l in lines if l["qty"] > l["qty_received"]]
        self.outbox(pr["txn_id"], "SUPPLIER", "ORDER_CLOSED", po["po_id"], dict(order=po["po_id"], not_delivered=not_wanted))
        return po["po_id"], freed

    def free_terminated(self, pr):
        k = self.row("contract", "contract_id", pr["contract_id"])
        cid, freed = k["contract_id"], {}
        for y in self.db.q(
            """SELECT EXTRACT(YEAR FROM due_date) AS y, SUM(CASE WHEN status = 'CANCELLED' THEN net_amount ELSE 0 END) AS off,
                      SUM(CASE WHEN status = 'PLANNED' THEN 1 ELSE 0 END) AS n
               FROM contract_schedule WHERE contract_id = ? GROUP BY 1 HAVING SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) > 0 ORDER BY 1""",
            cid,
        ):
            b = self.budget_of_year(pr["budget_id"], int(y["y"]))
            open_ = self.balance("ENCUMBRANCE", cid, b) if b else D0
            freed[b] = open_ if not y["n"] else min(open_, self.eur(y["off"], k["currency"]))
        self.move_all({b: -x for b, x in freed.items()}, "ENCUMBRANCE", "CONTRACT", cid)
        self.outbox(pr["txn_id"], "SUPPLIER", "CONTRACT_TERMINATION", cid, dict(contract=cid, last_day=k["terminated_to"]))
        if k["ifrs16_scope"]:
            self.outbox(pr["txn_id"], "PSFT", "LEASE_CHANGE", cid, dict(contract=cid, end_date=k["terminated_to"], currency=k["currency"]))
        return cid, freed
