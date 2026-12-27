"""What must not lie still: reminders, escalation, notice dates, and the confirmation of services billed by use."""

from datetime import datetime, time, timedelta

from .contracts import LTC
from .costs import CLOSED
from .errors import Denied, Invalid

SUP = "supervision"


def working_days(start, end):
    """Mondays to Fridays after start, up to and including end. Public holidays differ per entity and are not known here."""
    return sum((start + timedelta(days=n)).weekday() < 5 for n in range(1, (end - start).days + 1))


class FollowUp:
    # ---- reminders -----------------------------------------------------------
    def waiting_since(self, txn):
        """Last progress on a transaction. Blocked attempts and the reminders themselves do not count."""
        return self.db.val("SELECT MAX(occurred_at) FROM event_log WHERE txn_id = ? AND process_id <> ? AND actor_role <> 'NONE'", txn, SUP)

    def remind(self):
        """Every open step of a person: after some working days that person, later also the direct manager. One reminder each."""
        first, later = int(self.policy("REMIND_DAYS")), int(self.policy("ESCALATE_DAYS"))
        for t in self.db.q("SELECT txn_id, ent_code FROM txn ORDER BY txn_id"):
            txn = t["txn_id"]
            nxt = self.next_action(txn)
            if not nxt or nxt["role"] in ("SUPPLIER", "SYSTEM"):
                continue
            since = self.waiting_since(txn)
            age = working_days(since.date(), self.now.date()) if since else 0
            people = self.people_for(nxt, t["ent_code"], txn)
            bosses = sorted({m for p in people if (m := self.person(p)["manager_id"]) and m not in people})
            for kind, days, who in (("REMINDER", first, people), ("ESCALATION", later, bosses)):
                new = [p for p in who if self.note(txn, p, kind, nxt["process"], nxt["node"], since)] if age >= days else []
                if new:
                    text = "Reminder sent" if kind == "REMINDER" else "Manager informed of a late step"
                    self.sys(text, txn, None, SUP, "run_controls", step=nxt["node"], working_days=age, persons=len(new))

    def note(self, txn, person, kind, process, node, since):
        """Stores a reminder once. True if it is new."""
        key = dict(txn_id=txn, person_id=person, kind=kind, node_id=node, waiting_since=since)
        if self.db.one(
            "SELECT 1 FROM reminder WHERE txn_id = ? AND person_id = ? AND kind = ? AND node_id = ? AND waiting_since = ?", *key.values()
        ):
            return False
        self.db.ins("reminder", reminder_id=self.db.next_id("RM"), **key, process_id=process, created_at=self.now)
        return True

    def notice_due(self, k, notice):
        """The owner of a contract hears of the notice date in time. No contract renews itself: a renewal is a new contract."""
        cid, day = k["contract_id"], datetime.combine(notice, time())
        if self.db.one("SELECT 1 FROM reminder WHERE contract_id = ? AND person_id = ? AND waiting_since = ?", cid, k["owner_id"], day):
            return
        key = dict(contract_id=cid, person_id=k["owner_id"], kind="NOTICE", process_id=LTC, node_id="wait_due", waiting_since=day)
        self.db.ins("reminder", reminder_id=self.db.next_id("RM"), **key, created_at=self.now)
        self.sys("Contract owner informed of the notice date", None, cid, SUP, "run_controls", notice=notice)

    def late(self, txn, nxt):
        """For the screens: working days without progress, and since when."""
        if not nxt or nxt["role"] in ("SUPPLIER", "SYSTEM") or not (since := self.waiting_since(txn)):
            return dict(waiting_days=0, late=False)
        age = working_days(since.date(), self.now.date())
        return dict(waiting_days=age, late=age >= int(self.policy("REMIND_DAYS")))

    def escalated(self, person):
        """Late steps of the own staff that are still open."""
        out = []
        for r in self.db.q(
            "SELECT r.txn_id, r.node_id, r.waiting_since, t.title, t.ent_code FROM reminder r JOIN txn t USING (txn_id) WHERE person_id = ? AND kind = 'ESCALATION' ORDER BY waiting_since, txn_id",
            person,
        ):
            nxt = self.next_action(r["txn_id"])
            if nxt and nxt["node"] == r["node_id"] and self.waiting_since(r["txn_id"]) == r["waiting_since"]:
                out.append(
                    dict(r, label=nxt["label"], people=self.people_for(nxt, r["ent_code"], r["txn_id"]), **self.late(r["txn_id"], nxt))
                )
        return out

    def notices(self, person):
        """Contracts of this person whose notice date is near."""
        return self.db.q(
            """SELECT r.contract_id, k.title, CAST(r.waiting_since AS DATE) AS notice FROM reminder r JOIN contract k USING (contract_id)
               WHERE r.person_id = ? AND r.kind = 'NOTICE' AND r.waiting_since >= ? AND k.status = 'ACTIVE' AND k.terminated_to IS NULL ORDER BY notice""",
            person,
            datetime.combine(self.now.date(), time()),
        )

    # ---- splitting across colleagues --------------------------------------------
    def watch_colleagues(self, threshold, since):
        for r in self.db.q(
            f"""SELECT dptmt_code, supplier_id, COUNT(*) AS n, COUNT(DISTINCT requester_id) AS people, SUM(total_eur) AS s, MAX(txn_id) AS txn FROM requisition
               WHERE channel = 'ONE_OFF' AND supplier_id IS NOT NULL AND status NOT IN {CLOSED} AND total_eur < ? AND CAST(created_at AS DATE) >= ?
               GROUP BY 1, 2 HAVING COUNT(DISTINCT requester_id) > 1 AND SUM(total_eur) >= ? ORDER BY 1, 2""",  # noqa: S608  fixed list of states
            threshold,
            since,
            threshold,
        ):
            self.alert(
                "Possible splitting across colleagues",
                "MEDIUM",
                r["txn"],
                f"{r['dptmt_code']}: {r['n']} requisitions of {r['people']} persons with {r['supplier_id']}, together EUR {r['s']:,.2f}, each below the sourcing threshold",
            )

    # ---- contracts by use ----------------------------------------------------------
    def confirmers(self, pr):
        """The requester of the contract, while absent also the substitute for receipts if that person buys for the entity."""
        buyers = {
            r["person_id"]
            for r in self.db.q("SELECT person_id FROM role_assignment WHERE role = 'PURCHASER' AND ent_code = ?", pr["ent_code"])
        }
        return [p for p in self.receivers(pr) if p == pr["requester_id"] or p in buyers]

    def confirm_use(self, actor, inv, ok, note=""):
        """Contract by use: did we receive the service, and is the quantity right? A no becomes an exception for another purchaser."""
        i, note = self.row("invoice", "invoice_id", inv), (note or "").strip()
        if i["status"] != "TO_CONFIRM":
            raise Invalid("This step is not open")
        if actor not in self.confirmers(self.row("requisition", "txn_id", i["txn_id"])):
            raise Denied("Only the contract owner or the substitute confirms the service")
        if not ok and not note:
            raise Invalid("Say what is wrong")
        self.tick()
        self.db.upd("invoice", dict(invoice_id=inv), status="RECEIVED", service_by=actor, service_ok=ok, service_note=note or None)
        self.log(
            actor,
            "PURCHASER",
            "Service confirmed" if ok else "Service not confirmed",
            i["txn_id"],
            inv,
            LTC,
            "confirm_use",
            note=note or None,
        )
        self.flow.complete(LTC, "confirm_use", txnId=i["txn_id"], invoiceId=inv)
