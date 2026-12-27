"""Who bears the cost of a purchase: shares of a line, the budgets they charge, and controllers and second approvers."""

from decimal import Decimal

from .errors import Invalid
from .tax import money

D0 = Decimal(0)
CLOSED = "('REJECTED', 'SENT_BACK', 'WITHDRAWN', 'BUDGET_BLOCKED')"  # requisitions that use no money
RANK = ("OK", "OVER", "NO_BUDGET", "BLOCKED")  # the worst result of all budgets counts


def spread(budget_id, shares, weights, total):
    """Divides an amount over budgets: {budget: amount}. weights: {line: net amount}. A line without shares charges budget_id."""
    parts: dict[str | None, Decimal] = {}
    for line, weight in weights.items():
        for s in [x for x in shares if x["line_no"] == line] or [dict(budget_id=budget_id, pct=Decimal(100))]:
            parts[s["budget_id"]] = parts.get(s["budget_id"], D0) + weight * s["pct"] / 100
    whole = sum(parts.values())
    if not whole:
        return {budget_id: total}
    out = {b: money(total * p / whole) for b, p in parts.items()}
    out[max(out, key=lambda b: abs(out[b]))] += total - sum(out.values())  # what rounding leaves over
    return out


class Costs:
    # ---- shares of a line ----------------------------------------------------
    def shares(self, pr_id):
        return self.db.q("SELECT * FROM cost_share WHERE pr_id = ? ORDER BY line_no, share_no", pr_id)

    def coded_shares(self, ent, basis, dptmt, raw, year):
        """Checks the shares typed for the lines. A line with one full share on the own department needs none."""
        out = []
        for i, l in enumerate(raw, 1):
            mine, seen = l.get("shares") or [], set()
            for n, s in enumerate(mine, 1):
                d, p = s.get("dptmt_code") or dptmt, s.get("proj_code") or None
                if self.row("dptmt", "dptmt_code", d)["ent_code"] != ent["ent_code"]:
                    raise Invalid(f"Department {d} does not belong to {ent['ent_code']}")
                if p and not self.row("project", "proj_code", p)["active"]:
                    raise Invalid(f"{p} is closed")
                if ent["proj_code_mandatory"] and not p:
                    raise Invalid(f"{ent['ent_code']} requires a PROJ_CODE on every requisition")
                if (d, p) in seen:
                    raise Invalid(f"Line {i} names the same department and project twice")
                seen.add((d, p))
                try:
                    pct = Decimal(str(s.get("pct")))
                    good = pct.is_finite() and 0 < pct <= 100 and pct == round(pct, 2)
                except ArithmeticError:
                    good = False
                if not good:
                    raise Invalid(f"Line {i}: every share needs a percentage above zero with at most two decimals")
                out.append(
                    dict(
                        line_no=i,
                        share_no=n,
                        dptmt_code=d,
                        proj_code=p,
                        pct=pct,
                        budget_id=self.budget_for(ent["ent_code"], basis, d, p, year),
                    )
                )
            if mine and sum(s["pct"] for s in out if s["line_no"] == i) != 100:
                raise Invalid(f"The shares of line {i} must add up to 100 percent")
        return out

    def coding(self, pr, shares, line_no, amount):
        """Department, project and part of an amount for the posting: [(dptmt, proj, amount)]."""
        mine = [s for s in shares if s["line_no"] == line_no]
        if not mine:
            return [(pr["dptmt_code"], pr["proj_code"], amount)] if pr else [(None, None, amount)]
        parts = [money(amount * s["pct"] / 100) for s in mine]
        parts[max(range(len(parts)), key=lambda n: abs(parts[n]))] += amount - sum(parts)
        return [(s["dptmt_code"], s["proj_code"], x) for s, x in zip(mine, parts)]

    # ---- budgets ---------------------------------------------------------------
    def budget_for(self, ent, basis, dptmt, proj, year):
        """The budget of the project or department in the year of delivery. The entity's own budget for a project goes before a shared one."""
        dim, code = ("PROJ", proj) if basis == "PROJ" and proj else ("DPTMT", dptmt)
        return self.db.val(
            """SELECT budget_id FROM budget WHERE dimension = ? AND code = ? AND fiscal_year = ?
                              ORDER BY CASE WHEN ent_code = ? THEN 0 ELSE 1 END, budget_id LIMIT 1""",
            dim,
            code,
            year,
            ent,
        )

    def test_funds(self, parts):
        """({budget: (state, amount, result)}, worst result)."""
        out = {b: (*self.check_funds(b, amount), amount) for b, amount in parts.items()}
        return out, max((r for _, r, _ in out.values()), key=RANK.index)

    def line_weights(self, pr_id):
        return {r["line_no"]: r["net_amount"] for r in self.db.q("SELECT line_no, net_amount FROM requisition_line WHERE pr_id = ?", pr_id)}

    def parts_of(self, pr, total):
        """An amount for the whole requisition, divided over its budgets."""
        return self.parts_by_line(pr, self.line_weights(pr["pr_id"]), total)

    def parts_by_line(self, pr, weights, total):
        return spread(pr["budget_id"], self.shares(pr["pr_id"]), weights, total)

    def move_all(self, parts, kind, doc_type, doc_id):
        for b, amount in parts.items():
            self.move(b, kind, doc_type, doc_id, amount)

    def balances(self, kind, doc_id):
        """What is still open for a document: {budget: amount}."""
        return {
            r["budget_id"]: r["s"]
            for r in self.db.q(
                "SELECT budget_id, SUM(amount_eur) AS s FROM commitment WHERE kind = ? AND doc_id = ? GROUP BY 1 ORDER BY 1", kind, doc_id
            )
            if r["s"]
        }

    def framework_used(self, contract_id):
        """Net value drawn from a framework contract, without what a closed order leaves undelivered."""
        drawn = self.db.val(
            f"SELECT COALESCE(SUM(total_net), 0) FROM requisition WHERE contract_id = ? AND status NOT IN {CLOSED}",  # noqa: S608
            contract_id,
        )
        open_ = self.db.val(
            """SELECT COALESCE(SUM((l.qty - l.qty_received) * l.unit_price), 0) FROM po_line l JOIN purchase_order o USING (po_id)
                               JOIN requisition r USING (pr_id) WHERE r.contract_id = ? AND o.status = 'CLOSED'""",
            contract_id,
        )
        return drawn - money(open_)

    # ---- people named per entity -------------------------------------------------
    def holder(self, role, ent):
        return self.db.val(
            "SELECT person_id FROM role_assignment JOIN person USING (person_id) WHERE role = ? AND role_assignment.ent_code = ? AND active ORDER BY person_id LIMIT 1",
            role,
            ent,
        )

    def second_approver(self, ent, requester):
        """Decides where nobody stands above the requester. Never the requester and never somebody who reports to the requester."""
        p = self.holder("SECOND_APPROVER", ent)
        if not p or p == requester or requester in self.managers(p):
            raise Invalid("Nobody stands above the requester. Name a second approver for this entity who does not report to the requester")
        return p

    def controller(self, ent, requester):
        """Decides on purchases above budget. For the controller and the managers above, the next one up, at the top the second approver."""
        c = self.holder("CONTROLLER", ent)
        if not c:
            raise Invalid(f"No controller is named for {ent}")
        line = [c, *self.managers(c)]
        line = line[line.index(requester) + 1 :] if requester in line else line
        return line[0] if line else self.second_approver(ent, requester)
