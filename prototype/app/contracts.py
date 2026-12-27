"""Long-term contracts: fixed, by use or tied to an index. Instalment plan, approved maximum, index values and changes.

The approvers decide on the maximum of a contract (ceiling_amount). The budget follows the expected amounts.
An invoice outside the agreed range goes to a purchaser. Above the maximum nothing can be accepted before
a change to the contract has gone through the whole approval route again.
"""

from datetime import date, timedelta
from decimal import Decimal

from .errors import Denied, Invalid
from .tax import money

D0 = Decimal(0)
LTC = "long_term_contract"
ROUNDING = Decimal(1)  # an index clause gives an exact amount, only rounding may differ
INDEX_JUMP_PCT = 10  # a larger step from one quarter to the next is taken for a typing error


def number(x, text):
    try:
        n = Decimal(str(x))
    except ArithmeticError:
        n = Decimal("NaN")
    if not n.is_finite():
        raise Invalid(text)
    return n


def later(period, years):
    """The same quarter some years later: 2025-Q2, 1 -> 2026-Q2."""
    year, quarter = period.split("-Q")
    return f"{int(year) + years}-Q{quarter}"


def revisions(day, first):
    """How many yearly adjustments have taken place on this day."""
    return 0 if day < first else day.year - first.year - ((day.month, day.day) < (first.month, first.day)) + 1


def next_year(d):
    return date(d.year + 1, d.month, min(d.day, 28) if d.month == 2 else d.day)


class Contracts:
    # ---- price ---------------------------------------------------------------
    def price_terms(self, p, plan):
        """Checks how the price is set. Returns (terms with the maximum value, plan with the expected amounts)."""
        model, base = p.get("model") or "FIXED", plan[0]["net_amount"]
        t = dict(
            price_model=model,
            base_amount=base,
            range_pct=None,
            index_code=None,
            base_period=None,
            first_revision=None,
            max_increase_pct=None,
        )
        top = total = sum(s["net_amount"] for s in plan)
        if model == "VARIABLE":
            limit = self.policy("VARIABLE_MAX_PCT")
            t["range_pct"] = number(p.get("range_pct"), "Enter the accepted difference in percent")
            if not 0 < t["range_pct"] <= limit:
                raise Invalid(f"The accepted difference must be above 0 and at most {limit:.0f} percent")
            top = (
                money(number(p["ceiling"], "The maximum must be a number"))
                if p.get("ceiling")
                else money(total * (1 + t["range_pct"] / 100))
            )
        elif model == "INDEXED":
            values = self.index_values(p.get("index_code"))
            if not values:
                raise Invalid("Choose an index")
            if p.get("base_period") not in values:
                raise Invalid("Choose a base quarter whose value is recorded")
            limit = self.policy("INDEX_MAX_PCT")
            t.update(
                index_code=p["index_code"],
                base_period=p["base_period"],
                max_increase_pct=number(p.get("max_increase_pct"), "Enter the highest yearly increase in percent"),
            )
            if not 0 <= t["max_increase_pct"] <= limit:
                raise Invalid(f"The highest yearly increase must be between 0 and {limit:.0f} percent")
            first = p.get("first_revision") or next_year(plan[0]["service_from"])
            try:
                t["first_revision"] = first if isinstance(first, date) else date.fromisoformat(first)
            except ValueError as x:
                raise Invalid("Enter the date of the first adjustment") from x
            if t["first_revision"] < plan[0]["service_from"]:
                raise Invalid("The first adjustment cannot be before the first instalment")
            plan = [dict(s, net_amount=self.instalment_amount(t, s["service_from"])[0]) for s in plan]
            total = sum(s["net_amount"] for s in plan)
            top = sum(money(base * (1 + t["max_increase_pct"] / 100) ** revisions(s["service_from"], t["first_revision"])) for s in plan)
        elif model != "FIXED":
            raise Invalid("Choose how the price is set")
        if top < total:
            raise Invalid(f"The maximum of {top:,.2f} is below the expected total of {total:,.2f}")
        return dict(t, ceiling_amount=top), plan

    def index_values(self, code):
        return {r["period"]: r["index_value"] for r in self.db.q("SELECT period, index_value FROM index_value WHERE index_code = ?", code)}

    def instalment_amount(self, k, day):
        """(expected net amount, quarter used, quarter the clause asks for). Without a published value the last known one counts."""
        if k["price_model"] != "INDEXED":
            return k["base_amount"], None, None
        values, n = self.index_values(k["index_code"]), revisions(day, k["first_revision"])
        used = next(q for j in range(n, -1, -1) if (q := later(k["base_period"], j)) in values)
        return money(k["base_amount"] * values[used] / values[k["base_period"]]), used, later(k["base_period"], n)

    def record_index(self, actor, d):
        """An accountant copies a published value. It stays as recorded and changes all contracts tied to it."""
        if not self.db.one("SELECT 1 FROM role_assignment WHERE person_id = ? AND role = 'ACCOUNTANT'", actor):
            raise Denied("Only accountants record index values. Purchasers own the contracts that depend on them")
        code, period = self.row("price_index", "index_code", d.get("index_code"))["index_code"], str(d.get("period") or "")
        value = number(d.get("value"), "Enter the published value")
        try:
            year, quarter = int(period[:4]), int(period[6:])
            published = date.fromisoformat(str(d.get("published_on")))
            if period != f"{year:04d}-Q{quarter}" or not 1 <= quarter <= 4:
                raise ValueError(period)
        except ValueError as x:
            raise Invalid("Enter the quarter, for example 2026-Q3, and the date of publication") from x
        if not date(year, quarter * 3, 28) < published <= self.now.date():
            raise Invalid("The date of publication must be after the quarter and not in the future")
        values = self.index_values(code)
        if period in values:
            raise Invalid(f"{code} {period} is already recorded and cannot be changed")
        before = values.get(f"{year}-Q{quarter - 1}" if quarter > 1 else f"{year - 1}-Q4")
        if value <= 0 or before and abs(value / before - 1) * 100 > INDEX_JUMP_PCT:
            raise Invalid(f"{value} is more than {INDEX_JUMP_PCT} % away from the previous quarter ({before}). Please check it")
        self.db.ins("index_value", index_code=code, period=period, index_value=value, published_on=published, recorded_by=actor)
        self.log(actor, "ACCOUNTANT", "Index value recorded", doc=f"{code} {period}", value=value, published_on=published)
        return self.apply_index()

    def apply_index(self):
        """Recalculates the open instalments of all running contracts with an index. A repeat changes nothing."""
        return sum(
            bool(self.replan(k))
            for k in self.db.q("SELECT * FROM contract WHERE status = 'ACTIVE' AND price_model = 'INDEXED' ORDER BY contract_id")
        )

    # ---- use of the contract ---------------------------------------------------
    def request_of(self, contract_id):
        return self.row("requisition", "contract_id", contract_id)

    def used(self, contract_id):
        """Net total of all posted invoices and credit notes."""
        return self.db.val("SELECT COALESCE(SUM(net_amount), 0) FROM invoice WHERE contract_id = ? AND status = 'POSTED'", contract_id)

    def forecast(self, contract_id):
        return self.used(contract_id) + self.db.val(
            "SELECT COALESCE(SUM(net_amount), 0) FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED'", contract_id
        )

    def watch_ceiling(self, contract_id):
        k = self.row("contract", "contract_id", contract_id)
        if k["price_model"] != "FIXED" and self.forecast(contract_id) > k["ceiling_amount"]:
            self.alert(
                "Contract will exceed its maximum",
                "MEDIUM",
                self.request_of(contract_id)["txn_id"],
                f"{k['title']} ({contract_id}): invoices so far plus expected instalments are above the approved maximum of {k['ceiling_amount']:,.2f} {k['currency']}",
            )

    def reached(self, i):
        """Contract value including this invoice and others that are checked but not posted yet."""
        ready = self.db.val(
            "SELECT COALESCE(SUM(net_amount), 0) FROM invoice WHERE contract_id = ? AND status = 'READY' AND net_amount > 0 AND invoice_id <> ?",
            i["contract_id"],
            i["invoice_id"],
        )
        return self.used(i["contract_id"]) + ready + i["net_amount"]

    def above_ceiling(self, i):
        k = self.row("contract", "contract_id", i["contract_id"])
        return k["price_model"] != "FIXED" and i["net_amount"] > 0 and self.reached(i) > k["ceiling_amount"]

    def settles(self, k, d):
        """A credit note, or an invoice for a period before the next instalment: a correction, not an instalment."""
        n = self.planned(k["contract_id"])
        return (
            d["doc_type"] == "CREDIT_NOTE" or bool(d["period"]) and k["status"] != "DRAFT" and (not n or d["period"][1] < n["service_from"])
        )

    def match_contract(self, i, d):
        """Compares a contract invoice with its instalment and with the approved maximum: [(kind, text, owner)]."""
        k = self.row("contract", "contract_id", i["contract_id"])
        n = self.db.one("SELECT * FROM contract_schedule WHERE contract_id = ? AND seq = ?", k["contract_id"], i["contract_seq"])
        cur, out = k["currency"], []
        if n:
            want, model = n["net_amount"], k["price_model"]
            pct = k["range_pct"] if model == "VARIABLE" else self.policy("PRICE_TOL_PCT")
            tolerance = ROUNDING if model == "INDEXED" else want * pct / 100
            if abs(i["net_amount"] - want) > tolerance:
                text = f"Instalment {n['seq']}: expected {want:,.2f}, invoiced {i['net_amount']:,.2f} {cur}."
                if model == "VARIABLE":
                    text += f" The contract accepts a difference of {pct:.0f} %."
                if model == "INDEXED":
                    _, used, asked = self.instalment_amount(k, n["service_from"])
                    v = self.index_values(k["index_code"])
                    text += f" {k['index_code']}: {k['base_amount']:,.2f} x {v[used]:.2f} ({used}) / {v[k['base_period']]:.2f} ({k['base_period']})."
                    text += f" The value for {asked} is not recorded yet." if used != asked else ""
                out.append(("AMOUNT", text, "PURCHASER"))
        elif k["status"] == "DRAFT":
            return [("NO_APPROVAL", "The contract is not approved.", "ACCOUNTANT")]
        elif self.settles(k, d):
            what = "Credit note" if i["net_amount"] < 0 else "Additional invoice"
            when = f" for {d['period'][0]} to {d['period'][1]}" if d["period"] else ""
            out.append(
                (
                    "SETTLEMENT",
                    f"{what}{when}, {i['net_amount']:,.2f} {cur} net, outside the instalment plan. Check the meter reading or the statement.",
                    "PURCHASER",
                )
            )
        else:
            out.append(("AMOUNT", "The contract has no open instalment, or another invoice for it is still open.", "PURCHASER"))
        if self.above_ceiling(i):
            out.append(
                (
                    "CEILING",
                    f"With this invoice the contract reaches {self.reached(i):,.2f} {cur}. Approved are {k['ceiling_amount']:,.2f}. A purchaser has to request a higher maximum.",
                    "PURCHASER",
                )
            )
        return out

    # ---- plan ----------------------------------------------------------------
    @staticmethod
    def schedule(start: date, months_each: int, count: int, amount):
        """Equal instalments, due on the first day of each service period."""

        def add(m):
            y, m0 = divmod(start.month - 1 + m, 12)
            return date(start.year + y, m0 + 1, 1)

        return [
            dict(
                due_date=add(i * months_each),
                service_from=add(i * months_each),
                service_to=add((i + 1) * months_each) - timedelta(days=1),
                net_amount=money(amount),
            )
            for i in range(count)
        ]

    def planned(self, contract_id):
        return self.db.one("SELECT * FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED' ORDER BY seq LIMIT 1", contract_id)

    def instalments(self, contract_id):
        n = contract_id and self.planned(contract_id)
        return (
            dict(moreInstalments=True, nextDueDate=f"{n['due_date']}T00:00:00Z")
            if n
            else dict(moreInstalments=False)
            if contract_id
            else {}
        )

    def new_contract(self, actor, d, p):
        cid, h, plan = self.db.next_id("K"), p["head"], p["plan"]
        self.db.ins(
            "contract",
            contract_id=cid,
            contract_type="LONG_TERM",
            title=h["title"],
            ent_code=h["ent_code"],
            supplier_id=h["supplier_id"],
            owner_id=actor,
            category_code=d["lines"][0]["category_code"],
            dptmt_code=h["dptmt_code"],
            currency=h["currency"],
            **p["terms"],
            start_date=plan[0]["service_from"],
            end_date=plan[-1]["service_to"],
            notice_days=int(d.get("notice_days") or 90),
            payment_type=h["payment_type"],
            mandate_ref=d.get("mandate_ref") or None,
            ifrs16_scope=bool(d.get("ifrs16_scope")),
            status="DRAFT",
        )
        for i, s in enumerate(plan, 1):
            self.db.ins("contract_schedule", contract_id=cid, seq=i, **s, status="PLANNED", invoice_id=None)
        return cid

    def replan(self, k):
        """New expected amounts for all open instalments. The ordered budget follows, year by year. Returns the number of changes."""
        cid, by_year, n = k["contract_id"], {}, 0
        for s in self.db.q("SELECT * FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED' ORDER BY seq", cid):
            amount = self.instalment_amount(k, s["service_from"])[0]
            if amount != s["net_amount"]:
                self.db.upd("contract_schedule", dict(contract_id=cid, seq=s["seq"]), net_amount=amount)
                year = s["due_date"].year
                by_year[year] = by_year.get(year, D0) + amount - s["net_amount"]
                n += 1
        if n:
            pr = self.request_of(cid)
            for year, delta in sorted(by_year.items()):
                self.move(self.budget_of_year(pr["budget_id"], year), "ENCUMBRANCE", "CONTRACT", cid, self.eur(delta, k["currency"]))
            self.sys(
                "Instalments recalculated",
                pr["txn_id"],
                cid,
                LTC,
                "plan",
                instalments=n,
                difference=sum(by_year.values()),
                currency=k["currency"],
            )
            if k["ifrs16_scope"]:
                self.outbox(
                    pr["txn_id"],
                    "PSFT",
                    "LEASE_CHANGE",
                    cid,
                    dict(
                        contract=cid,
                        from_date=self.planned(cid)["service_from"],
                        new_amount=self.planned(cid)["net_amount"],
                        currency=k["currency"],
                    ),
                )
        self.watch_ceiling(cid)
        return n

    # ---- change to a running contract --------------------------------------------
    def raise_ceiling(self, actor, contract_id, p, scenario=None):
        """A higher maximum is a new request with its own approval. The levels follow from the new maximum, not from the difference."""
        k = self.row("contract", "contract_id", contract_id)
        self.need_role(actor, "PURCHASER", k["ent_code"])
        if k["contract_type"] != "LONG_TERM" or k["status"] != "ACTIVE" or k["price_model"] == "FIXED" or k["terminated_to"]:
            raise Invalid("Only running contracts by use or with an index can get a higher maximum")
        if self.db.one("SELECT 1 FROM contract WHERE amends_contract_id = ? AND status = 'DRAFT'", contract_id):
            raise Invalid("Another change to this contract is still open")
        if not (p.get("reason") or "").strip():
            raise Invalid("Give a reason for the higher maximum")
        top = money(number(p.get("ceiling"), "Enter the new maximum"))
        if top <= k["ceiling_amount"]:
            raise Invalid(f"The new maximum must be above {k['ceiling_amount']:,.2f} {k['currency']}")
        base = k["base_amount"]
        if k["price_model"] == "VARIABLE" and p.get("amount"):
            base = money(number(p["amount"], "Enter the expected amount per instalment"))
            if base <= 0:
                raise Invalid("The expected amount must be above zero")
        open_ = self.db.q("SELECT net_amount FROM contract_schedule WHERE contract_id = ? AND status = 'PLANNED'", contract_id)
        need = self.used(contract_id) + (len(open_) * base if k["price_model"] == "VARIABLE" else sum(s["net_amount"] for s in open_))
        if need > top:
            raise Invalid(f"The new maximum does not cover the expected total of {need:,.2f} {k['currency']}")
        first, more, cid = self.request_of(contract_id), top - k["ceiling_amount"], self.db.next_id("K")
        title = f"Higher maximum: {k['title']}"
        self.db.ins(
            "contract",
            **dict(
                k,
                contract_id=cid,
                contract_type="AMENDMENT",
                title=title,
                owner_id=actor,
                ceiling_amount=top,
                base_amount=base,
                amends_contract_id=contract_id,
                status="DRAFT",
            ),
        )
        year = self.budget_of_year(first["budget_id"], self.now.year) if first["budget_id"] else None
        reason = f"{p['reason'].strip()} (maximum {k['ceiling_amount']:,.2f} to {top:,.2f} {k['currency']}, contract {contract_id})"
        h = dict(
            {
                c: first[c]
                for c in (
                    "ent_code",
                    "channel",
                    "coding_basis",
                    "site_id",
                    "dptmt_code",
                    "proj_code",
                    "supplier_id",
                    "currency",
                    "payment_type",
                    "advance_pct",
                )
            },
            requester_id=actor,
            title=title,
            justification=reason,
            contract_id=cid,
            total_net=more,
            total_eur=self.eur(top, k["currency"]),
            budget_id=year,
            budget_result=None,
        )
        line = self.db.one("SELECT * FROM requisition_line WHERE pr_id = ? ORDER BY line_no LIMIT 1", first["pr_id"])
        line = dict({c: v for c, v in line.items() if c != "pr_id"}, description=title, qty=Decimal(1), unit_price=more, net_amount=more)
        chosen = [
            r["approver_id"]
            for r in self.db.q(
                "SELECT approver_id FROM approval_step WHERE pr_id = ? AND round = 1 AND basis = 'PROJECT_RUNTIME' ORDER BY seq",
                first["pr_id"],
            )
        ]
        return self.file(actor, h, [line], chosen, scenario)

    # ---- automatic steps ---------------------------------------------------------
    def step_check_contract(self, v):
        """The instalments of the first year count against the budget of that year, for a change the additional amount."""
        pr = self.row("requisition", "txn_id", v["txnId"])
        year = max(self.now.year, pr["needed_by"].year if pr["needed_by"] else 0)
        amount = self.db.val(
            "SELECT COALESCE(SUM(net_amount), 0) FROM contract_schedule WHERE contract_id = ? AND EXTRACT(YEAR FROM due_date) = ?",
            pr["contract_id"],
            year,
        )
        if self.row("contract", "contract_id", pr["contract_id"])["contract_type"] == "AMENDMENT":
            amount = pr["total_net"]
        pr = self.reserve(v, LTC, "check_contract", self.eur(amount, pr["currency"]))
        if pr["budget_result"] == "BLOCKED":
            self.db.upd("contract", dict(contract_id=pr["contract_id"]), status="ENDED")
            return dict(budgetResult="BLOCKED")
        return dict(budgetResult=pr["budget_result"], **self.write_route(pr, v, LTC, "check_contract"))

    def step_release_contract(self, v):
        pr = self.row("requisition", "txn_id", v["txnId"])
        self.release_budget(pr)
        self.db.upd("contract", dict(contract_id=pr["contract_id"]), status="ENDED")
        self.sys("Budget reservation released", v["txnId"], pr["contract_id"], LTC, "release_contract")
        self.sys("Contract declined", v["txnId"], pr["contract_id"], LTC, "end_declined")

    def step_plan(self, v):
        """Puts a new contract in force and commits the budget of each year, or puts a change in force."""
        pr = self.row("requisition", "txn_id", v["txnId"])
        cid = pr["contract_id"]
        k = self.row("contract", "contract_id", cid)
        change = k["contract_type"] == "AMENDMENT"
        self.db.upd("requisition", dict(pr_id=pr["pr_id"]), status="ORDERED")
        self.db.upd("contract", dict(contract_id=cid), status="ENDED" if change else "ACTIVE")
        self.release_budget(pr)
        if change:
            old = self.row("contract", "contract_id", k["amends_contract_id"])
            new = dict(ceiling_amount=k["ceiling_amount"], base_amount=k["base_amount"])
            self.db.upd("contract", dict(contract_id=old["contract_id"]), **new)
            self.sys(
                "Contract maximum raised",
                v["txnId"],
                old["contract_id"],
                LTC,
                "plan",
                old=old["ceiling_amount"],
                new=k["ceiling_amount"],
                currency=k["currency"],
            )
            self.replan(dict(old, **new))
            self.sys("Change in force", v["txnId"], cid, LTC, "end_changed")
            return dict(amendment=True)
        for y in self.db.q(
            "SELECT EXTRACT(YEAR FROM due_date) AS y, SUM(net_amount) AS s FROM contract_schedule WHERE contract_id = ? GROUP BY 1 ORDER BY 1",
            cid,
        ):
            self.move(self.budget_of_year(pr["budget_id"], int(y["y"])), "ENCUMBRANCE", "CONTRACT", cid, self.eur(y["s"], pr["currency"]))
        n = self.db.val("SELECT COUNT(*) FROM contract_schedule WHERE contract_id = ?", cid)
        self.sys("Contract active, instalments planned", v["txnId"], cid, LTC, "plan", instalments=n)
        if k["price_model"] == "INDEXED":
            self.replan(k)  # a value may have been recorded while the approval was open
        return dict(amendment=False, **self.instalments(cid))
