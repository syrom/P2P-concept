"""Substitutes for approvals and receipts: naming, accepting, ending, and what they may decide.

Two rules hold everywhere. A substitute never gets a right the absent person did not have, and nobody
fills two places in one purchase because of a substitution.
"""

from datetime import date

from .errors import Denied, Invalid

SUB = "substitution"
TASKS = dict(APPROVAL="approvals", RECEIPT="receipts")
CONTROLLER = "luc"  # approves budget overruns; his manager steps in for his own requisitions


class Substitutes:
    # ---- who stands in -----------------------------------------------------
    def managers(self, pid):
        """Everybody above a person, nearest first."""
        out = []
        while (pid := self.person(pid)["manager_id"]) and pid not in out:
            out.append(pid)
        return out

    def substitute(self, task, pid):
        """The substitute who is active today, or None."""
        day = self.now.date()
        return self.db.val(
            "SELECT delegate_id FROM delegation WHERE task = ? AND delegator_id = ? AND status = 'ACTIVE' AND valid_from <= ? AND valid_to >= ?",
            task,
            pid,
            day,
            day,
        )

    def acting(self, approver, requester):
        """The substitute, unless this is the requester or one of the requester's own staff."""
        d = self.substitute("APPROVAL", approver)
        return d if d and d != requester and requester not in self.managers(d) else approver

    def seats(self, steps, requester, decided=(), merge=True):
        """Gives every step (approver, basis, level) a person: [[approver, acting, basis, level]].

        A person whom the rules name twice decides once. A substitute who is also needed for another step does not:
        the next manager above takes the second step. If nobody is left above, that substitution is not used and the
        absent approver keeps the step. merge=False keeps the number of steps, for a route that has already started."""
        apart = set()  # approvers who keep their step although they have a substitute
        while True:
            out, clash = [], None
            for p, basis, level in steps:
                if p == requester:
                    continue

                def stands(x):
                    return x if x in apart else self.acting(x, requester)

                taken = {s[1]: s for s in [*decided, *out]}
                act = stands(p)
                same = taken.get(act)
                if same and act == p and same[0] == same[1] and (basis == "BUDGET_OVERRIDE" or merge):
                    if basis != "BUDGET_OVERRIDE":
                        same[3] = max(same[3] or 0, level or 0) or None  # one decision covers both, the higher level counts
                        continue
                elif same:
                    up = next(
                        (m for m in self.managers(p) if m != requester and requester not in self.managers(m) and stands(m) not in taken),
                        None,
                    )
                    if up:
                        p, act = up, stands(up)
                    else:
                        clash = next(
                            (s[0] for s in [[p, act], same, *reversed(out)] if s[0] != s[1] and s[0] not in apart and s not in decided),
                            None,
                        )
                        if clash:
                            break
                        act = p
                out.append([p, act, basis, level])
            if not clash:
                return out
            apart.add(clash)

    # ---- routes that have already started ------------------------------------
    def seating(self, pr):
        """Open steps of the running round with the persons who should decide them today: [(step, seat)]."""
        rows = self.db.q(
            """SELECT * FROM approval_step s WHERE pr_id = ? AND round = (SELECT MAX(round) FROM approval_step x WHERE x.pr_id = s.pr_id)
                            AND status IN ('APPROVED', 'PENDING', 'WAITING') ORDER BY seq""",
            pr["pr_id"],
        )
        decided = [[r["approver_id"], r["acting_id"], r["basis"], r["level"]] for r in rows if r["status"] == "APPROVED"]
        open_ = [r for r in rows if r["status"] != "APPROVED"]
        return list(
            zip(
                open_,
                self.seats([(r["approver_id"], r["basis"], r["level"]) for r in open_], pr["requester_id"], decided, merge=False),
                strict=True,
            )
        )

    def reseat(self, pr, process, node):
        """Moves open approvals to the substitute when an absence starts and back when it ends."""
        moved = []
        for r, (who, act, *_) in self.seating(pr):
            if (who, act) != (r["approver_id"], r["acting_id"]):
                self.db.upd("approval_step", dict(step_id=r["step_id"]), approver_id=who, acting_id=act)
                moved.append(f"{self.pseudonym(r['acting_id'])} to {self.pseudonym(act)}")
        if moved:
            self.sys("Open approvals handed over", pr["txn_id"], pr["pr_id"], process, node, moved=moved)
            rows = self.db.q(
                "SELECT acting_id, status FROM approval_step WHERE pr_id = ? AND round = (SELECT MAX(round) FROM approval_step WHERE pr_id = ?) ORDER BY seq",
                pr["pr_id"],
                pr["pr_id"],
            )
            step = ("long_term_contract", "approve_contract") if pr["channel"] == "LONG_TERM" else ("requisition_to_order", "approve")
            self.flow.assign(
                *step,
                next(r["acting_id"] for r in rows if r["status"] == "PENDING"),
                txnId=pr["txn_id"],
                approvers=[dict(id=r["acting_id"]) for r in rows],
            )
        return len(moved)

    def reseat_all(self, process, node):
        return sum(
            self.reseat(pr, process, node) for pr in self.db.q("SELECT * FROM requisition WHERE status = 'PENDING_APPROVAL' ORDER BY pr_id")
        )

    # ---- naming a substitute -------------------------------------------------
    def check_substitute(self, d, own_id=None):
        """Rules that must hold when a substitute is named and again when they accept."""
        me, sub, task = d["delegator_id"], d["delegate_id"], d["task"]
        away, other = self.person(me), self.person(sub)
        if me == sub or not other["active"]:
            raise Invalid("Choose another active person as substitute")
        if not self.now.date() <= d["valid_to"] or d["valid_from"] > d["valid_to"]:
            raise Invalid("The period must end today or later, and not before it starts")
        longest = int(self.policy("SUBSTITUTE_MAX_DAYS"))
        if (d["valid_to"] - d["valid_from"]).days >= longest:
            raise Invalid(f"A substitute can be named for at most {longest} days at a time")
        if task == "APPROVAL":
            for p in (away, other):
                if not self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'APPROVER'", p["person_id"]):
                    raise Invalid(f"{p['name']} is not an approver")
        elif other["ent_code"] != away["ent_code"]:
            raise Invalid(f"Receipts are confirmed on site. Choose somebody from {away['ent_code']}")
        elif sub in self.managers(me):
            raise Invalid(f"{other['name']} approves purchases of {away['name']} and can therefore never confirm their receipt")
        for o in self.db.q(
            """SELECT * FROM delegation WHERE task = ? AND status IN ('PROPOSED', 'ACCEPTED', 'ACTIVE') AND valid_from <= ? AND valid_to >= ?
                              AND delegation_id IS DISTINCT FROM ? ORDER BY delegation_id""",
            task,
            d["valid_to"],
            d["valid_from"],
            own_id,
        ):
            if o["delegator_id"] == me:
                raise Invalid(f"{away['name']} already has a substitute for {TASKS[task]} in this period")
            if o["delegator_id"] == sub:
                raise Invalid(f"{other['name']} is away in this period and has a substitute of their own")
            if o["delegate_id"] == me:
                raise Invalid(
                    f"{away['name']} stands in for {self.person(o['delegator_id'])['name']} in this period. End that first, substitutes cannot be passed on"
                )

    def name_substitute(self, actor, p):
        """By the person who will be away, or by the direct manager if the person is already absent."""
        me = p.get("delegator_id") or actor
        if actor not in (me, self.person(me)["manager_id"]):
            raise Denied("Only the absent person or their direct manager can name a substitute")
        if p.get("task") not in TASKS:
            raise Invalid("Choose approvals or receipts")
        try:
            start, end = (date.fromisoformat(str(p.get(k))) for k in ("valid_from", "valid_to"))
        except ValueError as x:
            raise Invalid("Enter the first and the last day") from x
        d = dict(task=p["task"], delegator_id=me, delegate_id=p.get("delegate_id"), valid_from=start, valid_to=end)
        self.check_substitute(d)
        did = self.db.next_id("SB")
        self.db.ins("delegation", delegation_id=did, **d, named_by=actor, status="PROPOSED", created_at=self.now, changed_at=self.now)
        self.log(
            actor,
            "REQUESTER",
            "Substitute named",
            None,
            did,
            SUB,
            "name_substitute",
            task=d["task"],
            person_away=self.pseudonym(me),
            substitute=self.pseudonym(d["delegate_id"]),
            first_day=start,
            last_day=end,
        )
        self.flow.start(SUB, delegationId=did, delegateId=d["delegate_id"])
        self.flow.complete(SUB, "name_substitute", delegationId=did)
        return did

    def answer_substitute(self, actor, did, accept):
        d = self.row("delegation", "delegation_id", did)
        if actor != d["delegate_id"]:
            raise Denied("Only the named substitute can accept or decline")
        if d["status"] != "PROPOSED":
            raise Invalid("This request is already closed")
        if accept:
            self.check_substitute(d, did)
        self.db.upd("delegation", dict(delegation_id=did), status="ACCEPTED" if accept else "DECLINED", changed_at=self.now)
        self.log(actor, "REQUESTER", "Substitution accepted" if accept else "Substitution declined", None, did, SUB, "accept_substitute")
        self.flow.complete(SUB, "accept_substitute", delegationId=did, accepted=bool(accept))

    def step_activate(self, v):
        did = v["delegationId"]
        self.db.upd("delegation", dict(delegation_id=did), status="ACTIVE", changed_at=self.now)
        self.sys("Substitution active for its period", None, did, SUB, "activate", approvals_handed_over=self.reseat_all(SUB, "activate"))

    def substitutions(self):
        """All substitutions, newest first, with the number of decisions taken for the absent person."""
        return self.db.q("""SELECT d.*, CASE WHEN task = 'APPROVAL'
                              THEN (SELECT COUNT(*) FROM approval_step s WHERE s.approver_id = d.delegator_id AND s.acting_id = d.delegate_id AND s.status IN ('APPROVED', 'REJECTED')
                                    AND s.decided_at >= d.valid_from AND CAST(s.decided_at AS DATE) <= d.valid_to)
                              ELSE (SELECT COUNT(*) FROM receipt r WHERE r.on_behalf_of = d.delegator_id AND r.received_by = d.delegate_id
                                    AND r.received_at >= d.valid_from AND CAST(r.received_at AS DATE) <= d.valid_to) END AS decisions
                            FROM delegation d ORDER BY delegation_id DESC""")

    def end_substitute(self, actor, did):
        """Ends a substitution early. Open approvals go back at once."""
        d = self.row("delegation", "delegation_id", did)
        if actor not in (d["delegator_id"], d["delegate_id"], self.person(d["delegator_id"])["manager_id"]):
            raise Denied("Only the absent person, their direct manager or the substitute can end this")
        if d["status"] not in ("PROPOSED", "ACTIVE"):
            raise Invalid("This substitution is not open")
        self.close(d, actor, "REQUESTER", "Substitution ended early")
        self.reseat_all(SUB, "end_active")

    def close(self, d, actor, role, text):
        waiting = d["status"] == "PROPOSED"
        self.db.upd("delegation", dict(delegation_id=d["delegation_id"]), status="ENDED", changed_at=self.now)
        self.log(actor, role, text, None, d["delegation_id"], SUB, "accept_substitute" if waiting else "end_active")
        if waiting:
            self.flow.complete(SUB, "accept_substitute", delegationId=d["delegation_id"], accepted=False)

    def step_apply_substitutes(self, v):
        """Daily: substitutions that start or end today move the open approvals."""
        over = self.db.q(
            "SELECT * FROM delegation WHERE status IN ('PROPOSED', 'ACTIVE') AND valid_to < ? ORDER BY delegation_id", self.now.date()
        )
        for d in over:
            self.close(d, "SYSTEM", "SYSTEM", "Substitution period is over")
        moved = self.reseat_all("supervision", "apply_substitutes")
        self.sys("Substitutions of the day applied", None, None, "supervision", "apply_substitutes", ended=len(over), approvals_moved=moved)

    # ---- receipts --------------------------------------------------------------
    def no_receipt(self, actor, pr):
        """Why this person can never confirm the receipt of this purchase, or None."""
        if self.db.one(
            "SELECT 1 FROM approval_step WHERE pr_id = ? AND status <> 'CANCELLED' AND ? IN (approver_id, acting_id)", pr["pr_id"], actor
        ):
            return "Whoever approves a purchase can never confirm its receipt"
        if self.db.one("SELECT 1 FROM purchase_order WHERE pr_id = ? AND buyer_id = ?", pr["pr_id"], actor):
            return "Whoever placed the order can never confirm its receipt"
        if self.db.one("SELECT 1 FROM invoice WHERE txn_id = ? AND posted_by = ?", pr["txn_id"], actor):
            return "Whoever released an invoice of this purchase can never confirm its receipt"
        return None

    def receivers(self, pr):
        """The substitute first while the requester is away. The requester keeps the right."""
        me = pr["requester_id"]
        sub = self.substitute("RECEIPT", me)
        return [sub, me] if sub and not self.no_receipt(sub, pr) else [me]
