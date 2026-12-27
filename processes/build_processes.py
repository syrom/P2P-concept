"""Single source for the P2P processes.

Writes one BPMN 2.0 file per process (deployable on Flowable) and one SVG diagram
with the same element IDs. Run:  python processes/build_processes.py
"""

import json
import sys
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).parent
OUT_SVG = HERE.parent / "docs" / "diagrams"

REQ, APP, PUR, ACC, SUP, SYS, EXT = "Requester", "Approver", "Purchaser", "AP accountant", "Supervision", "P2P system", "Supplier"
AWAY, STAND = "Absent person", "Substitute"
GROUPS = {REQ: "REQUESTER", APP: "APPROVER", PUR: "PURCHASER", ACC: "ACCOUNTANT", SUP: "SUPERVISOR", AWAY: "REQUESTER", STAND: "REQUESTER"}
RETURNS = {
    "sourcing_event": ["awardAboveApproval"],
    "post_and_hand_over": ["moreInstalments", "nextDueDate"],
    "invoice_to_voucher": ["moreInstalments", "nextDueDate"],
}
COLORS = {
    REQ: "#2F6B8F",
    APP: "#8A5A00",
    PUR: "#3C7044",
    ACC: "#8B3A52",
    SUP: "#5B4B8A",
    SYS: "#55616B",
    EXT: "#7A6A55",
    AWAY: "#2F6B8F",
    STAND: "#8A5A00",
}

# node: id -> (type, label, lane, column[, options])
# types: start, end, user, service, receive, call, gw, timer
PROCESSES = {
    "requisition_to_order": dict(
        name="Requisition to order",
        lanes=[REQ, APP, PUR, SYS],
        nodes={
            "start_need": ("start", "Need arises", REQ, 0),
            "capture": ("user", "Capture need", REQ, 1),
            "check_budget": ("service", "Check and reserve budget", SYS, 1),
            "gw_budget": ("gw", "Budget?", SYS, 2),
            "end_blocked": ("end", "Budget blocked", REQ, 2),
            "build_route": ("service", "Build approval route", SYS, 3),
            "approve": ("user", "Approve, send back or reject", APP, 3, {"multi": True}),
            "gw_approved": ("gw", "Approved?", APP, 4),
            "release": ("service", "Release reservation", REQ, 5),
            "end_rejected": ("end", "Rejected or sent back", REQ, 6),
            "gw_channel": ("gw", "Buying channel?", PUR, 5),
            "sourcing": ("call", "Run sourcing event", PUR, 6, {"called": "sourcing_event"}),
            "gw_award": ("gw", "Above approved amount?", APP, 6),
            "place_order": ("user", "Check and place order", PUR, 7),
            "create_po": ("service", "Create and send order", SYS, 7),
            "end_ordered": ("end", "Order sent", SYS, 8),
        },
        flows=[
            ("start_need", "capture"),
            ("capture", "check_budget"),
            ("check_budget", "gw_budget"),
            ("gw_budget", "end_blocked", "Blocked", "budgetResult == 'BLOCKED'"),
            ("gw_budget", "build_route", "Proceed", "budgetResult != 'BLOCKED'"),
            ("build_route", "approve"),
            ("approve", "gw_approved"),
            ("gw_approved", "release", "No", "approved == false"),
            ("gw_approved", "gw_channel", "Yes", "approved == true"),
            ("release", "end_rejected"),
            ("gw_channel", "sourcing", "Sourcing", "channel == 'SOURCING'"),
            ("gw_channel", "create_po", "Catalogue", "channel == 'CATALOGUE'"),
            ("gw_channel", "place_order", "Direct", "channel == 'BUYER'"),
            ("sourcing", "gw_award"),
            ("gw_award", "build_route", "Yes", "awardAboveApproval == true"),
            ("gw_award", "place_order", "No", "awardAboveApproval == false"),
            ("place_order", "create_po"),
            ("create_po", "end_ordered"),
        ],
    ),
    "sourcing_event": dict(
        name="Sourcing event (RFQ)",
        lanes=[PUR, EXT, SYS],
        nodes={
            "start_rfq": ("start", "Sourcing needed", PUR, 0),
            "prepare_rfq": ("user", "Select bidders and deadline", PUR, 1),
            "invite": ("service", "Send invitations", SYS, 2),
            "submit_bid": ("receive", "Submit offers", EXT, 3),
            "evaluate": ("user", "Compare offers and award", PUR, 4),
            "record_award": ("service", "Record award and reason", SYS, 5),
            "end_awarded": ("end", "Awarded", SYS, 6),
        },
        flows=[
            ("start_rfq", "prepare_rfq"),
            ("prepare_rfq", "invite"),
            ("invite", "submit_bid"),
            ("submit_bid", "evaluate"),
            ("evaluate", "record_award"),
            ("record_award", "end_awarded"),
        ],
    ),
    "receive_and_confirm": dict(
        name="Receive goods or confirm service",
        lanes=[EXT, REQ, SYS],
        nodes={
            "start_sent": ("start", "Order sent", EXT, 0),
            "deliver": ("receive", "Deliver goods or service", EXT, 1),
            "confirm": ("user", "Confirm quantity or service", REQ, 2),
            "update_order": ("service", "Update order and accrual", SYS, 3),
            "gw_complete": ("gw", "Complete?", SYS, 4),
            "end_received": ("end", "Fully received", SYS, 5),
        },
        flows=[
            ("start_sent", "deliver"),
            ("deliver", "confirm"),
            ("confirm", "update_order"),
            ("update_order", "gw_complete"),
            ("gw_complete", "deliver", "Partly", "complete == false"),
            ("gw_complete", "end_received", "Yes", "complete == true"),
        ],
    ),
    "invoice_to_voucher": dict(
        name="Invoice to voucher",
        lanes=[EXT, PUR, ACC, SYS],
        nodes={
            "start_invoice": ("start", "Invoice arrives", EXT, 0),
            "read_invoice": ("service", "Read and keep original", SYS, 1),
            "determine_tax": ("service", "Determine tax per line", SYS, 2),
            "match": ("service", "Match order and receipt", SYS, 3),
            "gw_exception": ("gw", "Exceptions?", SYS, 4),
            "gw_owner": ("gw", "Who decides?", ACC, 4),
            "resolve_buyer": ("user", "Resolve price or quantity", PUR, 5),
            "resolve_ap": ("user", "Resolve tax, bank or duplicate", ACC, 5),
            "gw_resolved": ("gw", "Accepted?", ACC, 6),
            "refuse": ("service", "Refuse invoice with reason", PUR, 7),
            "end_refused": ("end", "Refused", EXT, 8),
            "gw_auto": ("gw", "Within auto limit?", SYS, 6),
            "review": ("user", "Review and release", ACC, 7),
            "hand_over": ("call", "Post and hand over", SYS, 8, {"called": "post_and_hand_over"}),
            "end_posted": ("end", "Voucher in PSFT", SYS, 9),
        },
        flows=[
            ("start_invoice", "read_invoice"),
            ("read_invoice", "determine_tax"),
            ("determine_tax", "match"),
            ("match", "gw_exception"),
            ("gw_exception", "gw_owner", "Yes", "exceptions == true"),
            ("gw_exception", "gw_auto", "No", "exceptions == false"),
            ("gw_owner", "resolve_buyer", "Order", "exceptionOwner == 'PURCHASER'"),
            ("gw_owner", "resolve_ap", "Tax, bank", "exceptionOwner == 'ACCOUNTANT'"),
            ("resolve_buyer", "gw_resolved"),
            ("resolve_ap", "gw_resolved"),
            ("gw_resolved", "refuse", "No", "accepted == false"),
            ("gw_resolved", "review", "Yes", "accepted == true && moreOpen == false"),
            ("gw_resolved", "gw_owner", "Other role", "accepted == true && moreOpen == true"),
            ("refuse", "end_refused"),
            ("gw_auto", "review", "No", "autoPost == false"),
            ("gw_auto", "hand_over", "Yes", "autoPost == true"),
            ("review", "hand_over"),
            ("hand_over", "end_posted"),
        ],
    ),
    "post_and_hand_over": dict(
        name="Post and hand over by payment type",
        lanes=[SYS, "PSFT and KYRIBA", ACC],
        rows={SYS: 5},
        nodes={
            "start_release": ("start", "Invoice released", SYS, 0, {"row": 2}),
            "gw_type": ("gw", "Payment type?", SYS, 1, {"row": 2}),
            "pay_standard": ("service", "Voucher for the pay cycle", SYS, 2, {"row": 0}),
            "pay_direct_debit": ("service", "Voucher marked as direct debit", SYS, 2, {"row": 1}),
            "pay_card": ("service", "Clear against card account", SYS, 2, {"row": 2}),
            "pay_advance": ("service", "Book advance, deduct later", SYS, 2, {"row": 3}),
            "pay_credit": ("service", "Offset credit note", SYS, 2, {"row": 4}),
            "gw_join": ("gw", "", SYS, 3, {"row": 2}),
            "send_psft": ("service", "Load voucher data", "PSFT and KYRIBA", 4),
            "read_answer": ("service", "Read answer of PSFT", "PSFT and KYRIBA", 5),
            "gw_voucher": ("gw", "Voucher created?", "PSFT and KYRIBA", 6),
            "correct_voucher": ("user", "Correct in PSFT, send again", ACC, 6),
            "send_kyriba": ("service", "Send payment forecast", "PSFT and KYRIBA", 7),
            "end_handed": ("end", "Handed over", "PSFT and KYRIBA", 8),
        },
        flows=[
            ("start_release", "gw_type"),
            ("gw_type", "pay_standard", "Standard", "paymentType == 'STANDARD' || paymentType == 'RECURRING'"),
            ("gw_type", "pay_direct_debit", "Debit", "paymentType == 'DIRECT_DEBIT'"),
            ("gw_type", "pay_card", "Card", "paymentType == 'CARD'"),
            ("gw_type", "pay_advance", "Advance", "paymentType == 'ADVANCE'"),
            ("gw_type", "pay_credit", "Credit", "paymentType == 'CREDIT_NOTE'"),
            ("pay_standard", "gw_join"),
            ("pay_direct_debit", "gw_join"),
            ("pay_card", "gw_join"),
            ("pay_advance", "gw_join"),
            ("pay_credit", "gw_join"),
            ("gw_join", "send_psft"),
            ("send_psft", "read_answer"),
            ("read_answer", "gw_voucher"),
            ("gw_voucher", "send_kyriba", "Yes", "voucherOk == true"),
            ("gw_voucher", "correct_voucher", "No", "voucherOk == false"),
            ("correct_voucher", "send_psft"),
            ("send_kyriba", "end_handed"),
        ],
    ),
    "long_term_contract": dict(
        name="Long-term contract",
        lanes=[PUR, APP, SYS],
        nodes={
            "start_contract": ("start", "Contract needed", PUR, 0),
            "draft_contract": ("user", "Record terms and instalments", PUR, 1),
            "check_contract": ("service", "Check budget, build route", SYS, 1),
            "gw_fund": ("gw", "Budget?", SYS, 2),
            "end_blocked": ("end", "Budget blocked", PUR, 2),
            "approve_contract": ("user", "Approve contract", APP, 3, {"multi": True}),
            "gw_contract": ("gw", "Approved?", APP, 4),
            "release_contract": ("service", "Release reservation", PUR, 5),
            "end_declined": ("end", "Declined", PUR, 6),
            "plan": ("service", "Plan instalments", SYS, 5),
            "gw_change": ("gw", "New contract?", SYS, 6),
            "end_changed": ("end", "Change in force", PUR, 7),
            "wait_due": ("timer", "Next instalment due", SYS, 7),
            "await_invoice": ("receive", "Receive instalment invoice", SYS, 8),
            "gw_use": ("gw", "By use?", PUR, 8),
            "confirm_use": ("user", "Confirm service and quantity", PUR, 9),
            "invoice": ("call", "Process invoice", SYS, 9, {"called": "invoice_to_voucher"}),
            "gw_more": ("gw", "More to come?", SYS, 10),
            "end_contract": ("end", "Contract ended", SYS, 11),
        },
        flows=[
            ("start_contract", "draft_contract"),
            ("draft_contract", "check_contract"),
            ("check_contract", "gw_fund"),
            ("gw_fund", "end_blocked", "Blocked", "budgetResult == 'BLOCKED'"),
            ("gw_fund", "approve_contract", "Proceed", "budgetResult != 'BLOCKED'"),
            ("approve_contract", "gw_contract"),
            ("gw_contract", "release_contract", "No", "approved == false"),
            ("release_contract", "end_declined"),
            ("gw_contract", "plan", "Yes", "approved == true"),
            ("plan", "gw_change"),
            ("gw_change", "end_changed", "No, a change", "amendment == true"),
            ("gw_change", "wait_due", "Yes", "amendment == false"),
            ("wait_due", "await_invoice"),
            ("await_invoice", "gw_use"),
            ("gw_use", "confirm_use", "Yes", "byUse == true"),
            ("gw_use", "invoice", "No", "byUse == false"),
            ("confirm_use", "invoice"),
            ("invoice", "gw_more"),
            ("gw_more", "wait_due", "Yes", "moreInstalments == true"),
            ("gw_more", "end_contract", "No", "moreInstalments == false"),
        ],
    ),
    "paper_intake": dict(
        name="Invoice without embedded data",
        lanes=[EXT, ACC, SYS],
        nodes={
            "start_page": ("start", "PDF or scan arrives", EXT, 0),
            "recognise": ("service", "Read page and propose data", SYS, 1),
            "check_reading": ("user", "Compare data with the page", ACC, 2),
            "gw_page": ("gw", "Page complete?", ACC, 3),
            "end_passed": ("end", "Passed on as invoice", ACC, 4),
            "send_back": ("service", "Send back to supplier", SYS, 4),
            "end_returned": ("end", "Returned", EXT, 5),
        },
        flows=[
            ("start_page", "recognise"),
            ("recognise", "check_reading"),
            ("check_reading", "gw_page"),
            ("gw_page", "end_passed", "Yes", "confirmed == true"),
            ("gw_page", "send_back", "No", "confirmed == false"),
            ("send_back", "end_returned"),
        ],
    ),
    "substitution": dict(
        name="Naming a substitute",
        lanes=[AWAY, STAND, SYS],
        nodes={
            "start_absence": ("start", "Absence planned", AWAY, 0),
            "name_substitute": ("user", "Name substitute and period", AWAY, 1),
            "accept_substitute": ("user", "Accept or decline", STAND, 2, {"assignee": "delegateId"}),
            "gw_accepted": ("gw", "Accepted?", STAND, 3),
            "end_declined": ("end", "No substitute", STAND, 4),
            "activate": ("service", "Activate and hand over open approvals", SYS, 3),
            "end_active": ("end", "Substitute in place", SYS, 4),
        },
        flows=[
            ("start_absence", "name_substitute"),
            ("name_substitute", "accept_substitute"),
            ("accept_substitute", "gw_accepted"),
            ("gw_accepted", "end_declined", "No", "accepted == false"),
            ("gw_accepted", "activate", "Yes", "accepted == true"),
            ("activate", "end_active"),
        ],
    ),
    "supervision": dict(
        name="Daily supervision run",
        lanes=[SYS],
        nodes={
            "start_daily": ("start", "Every day", SYS, 0),
            "apply_substitutes": ("service", "Start and end substitutions", SYS, 1),
            "run_controls": ("service", "Run automatic controls", SYS, 2),
            "compare_psft": ("service", "Compare with PSFT", SYS, 3),
            "verify_chain": ("service", "Verify event log", SYS, 4),
            "end_daily": ("end", "Day checked", SYS, 5),
        },
        flows=[
            ("start_daily", "apply_substitutes"),
            ("apply_substitutes", "run_controls"),
            ("run_controls", "compare_psft"),
            ("compare_psft", "verify_chain"),
            ("verify_chain", "end_daily"),
        ],
    ),
    "early_end": dict(
        name="End a purchase early",
        lanes=[REQ, SYS],
        nodes={
            "start_early": ("start", "Withdrawn, closed or terminated", REQ, 0),
            "release_rest": ("service", "Release budget, inform supplier", SYS, 1),
            "end_early": ("end", "Ended early", SYS, 2),
        },
        flows=[("start_early", "release_rest"), ("release_rest", "end_early")],
    ),
    "log_seal": dict(
        name="Hourly seal of the event log",
        lanes=[SYS],
        nodes={
            "start_hourly": ("start", "Every hour", SYS, 0),
            "check_new": ("service", "Check new entries and last seal", SYS, 1),
            "anchor": ("service", "Seal the closed hours", SYS, 2),
            "end_sealed": ("end", "Hour sealed", SYS, 3),
        },
        flows=[("start_hourly", "check_new"), ("check_new", "anchor"), ("anchor", "end_sealed")],
    ),
    "finding_review": dict(
        name="Review of a finding",
        lanes=[SUP, SYS],
        nodes={
            "start_finding": ("start", "Finding raised", SYS, 0),
            "review_alert": ("user", "Review finding", SUP, 1),
            "gw_confirmed": ("gw", "Confirmed?", SUP, 2),
            "corrective": ("user", "Agree corrective action", SUP, 3),
            "record_conclusion": ("service", "Record conclusion", SYS, 4),
            "end_finding": ("end", "Closed", SYS, 5),
        },
        flows=[
            ("start_finding", "review_alert"),
            ("review_alert", "gw_confirmed"),
            ("gw_confirmed", "corrective", "Yes", "confirmed == true"),
            ("gw_confirmed", "record_conclusion", "No", "confirmed == false"),
            ("corrective", "record_conclusion"),
            ("record_conclusion", "end_finding"),
        ],
    ),
}

COL_W, ROW_H, HEAD_W, PAD = 168, 116, 128, 14
SIZE = {"start": (36, 36), "end": (36, 36), "timer": (36, 36), "gw": (44, 44)}
TASK = (130, 62)


def layout(p):
    rows, y, lanes = p.get("rows", {}), PAD + 34, {}
    for lane in p["lanes"]:
        h = ROW_H * rows.get(lane, 1)
        lanes[lane] = (y, h)
        y += h
    cols = max(n[3] for n in p["nodes"].values()) + 1
    width = PAD * 2 + HEAD_W + cols * COL_W
    boxes = {}
    for nid, n in p["nodes"].items():
        w, h = SIZE.get(n[0], TASK)
        row = n[4].get("row", 0) if len(n) > 4 else 0
        cx = PAD + HEAD_W + COL_W * n[3] + COL_W / 2
        cy = lanes[n[2]][0] + ROW_H * row + ROW_H / 2
        boxes[nid] = (cx - w / 2, cy - h / 2, w, h)
    return lanes, boxes, width, y + PAD


def route(p, boxes):
    """Pick for every flow the orthogonal path with the fewest collisions, overlaps and bends."""
    placed, paths = [], {}

    def segs(path):
        return list(zip(path, path[1:]))

    def cost(path, src, dst):
        c = len(path) * 6
        for (x1, y1), (x2, y2) in segs(path):
            c += (abs(x1 - x2) + abs(y1 - y2)) * 0.02
            lo_x, hi_x, lo_y, hi_y = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
            for nid, (bx, by, bw, bh) in boxes.items():
                m = 3
                pad = 18 if p["nodes"][nid][0] in SIZE else 0  # event and gateway labels sit below the shape
                if nid in (src, dst):
                    if hi_x > bx + m and lo_x < bx + bw - m and hi_y > by + m and lo_y < by + bh - m:
                        c += 900
                    continue
                if hi_x > bx - 5 and lo_x < bx + bw + 5 and hi_y > by - 5 and lo_y < by + bh + 5 + pad:
                    c += 1000
            for (a1, b1), (a2, b2), osrc, odst in placed:
                same_end = osrc == src or odst == dst
                if x1 == x2 == a1 == a2 or abs(x1 - x2) < 1 and abs(a1 - a2) < 1 and abs(x1 - a1) < 7:
                    if min(hi_y, max(b1, b2)) - max(lo_y, min(b1, b2)) > 4:
                        c += 15 if same_end else 260
                elif abs(y1 - y2) < 1 and abs(b1 - b2) < 1 and abs(y1 - b1) < 7:
                    if min(hi_x, max(a1, a2)) - max(lo_x, min(a1, a2)) > 4:
                        c += 15 if same_end else 260
                elif abs(x1 - x2) < 1 and abs(b1 - b2) < 1:
                    if min(a1, a2) < x1 < max(a1, a2) and lo_y < b1 < hi_y:
                        c += 25
                elif abs(y1 - y2) < 1 and abs(a1 - a2) < 1:
                    if lo_x < a1 < hi_x and min(b1, b2) < y1 < max(b1, b2):
                        c += 25
        return c

    def mid(b):
        return b[0] + b[2] / 2, b[1] + b[3] / 2

    # Straight connections first, so that they keep the direct line.
    order = sorted(
        p["flows"], key=lambda f: abs(mid(boxes[f[0]])[1] - mid(boxes[f[1]])[1]) > 1 or mid(boxes[f[1]])[0] < mid(boxes[f[0]])[0]
    )
    for f in order:
        s, t = boxes[f[0]], boxes[f[1]]
        sc, tc = (s[0] + s[2] / 2, s[1] + s[3] / 2), (t[0] + t[2] / 2, t[1] + t[3] / 2)
        S = {"r": (s[0] + s[2], sc[1]), "l": (s[0], sc[1]), "t": (sc[0], s[1]), "b": (sc[0], s[1] + s[3])}
        T = {"r": (t[0] + t[2], tc[1]), "l": (t[0], tc[1]), "t": (tc[0], t[1]), "b": (tc[0], t[1] + t[3])}
        cand = []
        for a, (ax, ay) in S.items():
            for b, (bx, by) in T.items():
                if abs(ay - by) < 1 or abs(ax - bx) < 1:
                    cand.append([(ax, ay), (bx, by)])
                if a in "lr" and b in "tb":
                    cand.append([(ax, ay), (bx, ay), (bx, by)])
                if a in "tb" and b in "lr":
                    cand.append([(ax, ay), (ax, by), (bx, by)])
                if a in "lr" and b in "lr":
                    for mx in (ax + 19, ax - 19, bx - 19, bx + 19, (ax + bx) / 2):
                        cand.append([(ax, ay), (mx, ay), (mx, by), (bx, by)])
                if a in "tb" and b in "tb":
                    for my in (ay - 15, ay + 15, by - 15, by + 15, ay + 24, by + 24, (ay + by) / 2):
                        cand.append([(ax, ay), (ax, my), (bx, my), (bx, by)])
                if a in "tb" and b in "lr":
                    for my in (ay - 15, ay + 15):
                        for mx in (bx - 19, bx + 19):
                            cand.append([(ax, ay), (ax, my), (mx, my), (mx, by), (bx, by)])
                if a in "lr" and b in "tb":
                    for my in (by - 15, by + 15):
                        for mx in (ax - 19, ax + 19):
                            cand.append([(ax, ay), (mx, ay), (mx, my), (bx, my), (bx, by)])

        def ok(path, S=S, T=T):
            (x1, y1), (x2, y2) = path[0], path[1]
            out = {
                S["r"]: x2 >= x1 and y1 == y2,
                S["l"]: x2 <= x1 and y1 == y2,
                S["t"]: y2 <= y1 and x1 == x2,
                S["b"]: y2 >= y1 and x1 == x2,
            }
            (x3, y3), (x4, y4) = path[-2], path[-1]
            inn = {
                T["l"]: x3 <= x4 and y3 == y4,
                T["r"]: x3 >= x4 and y3 == y4,
                T["t"]: y3 <= y4 and x3 == x4,
                T["b"]: y3 >= y4 and x3 == x4,
            }
            return out[(x1, y1)] and inn[(x4, y4)]

        cand = [c for c in cand if ok(c)]
        forward = tc[0] > sc[0] + 1

        def total(c, S=S, T=T, f=f, forward=forward):
            against = forward and (c[-1] == T["r"] or c[0] == S["l"])
            return cost(c, f[0], f[1]) + (60 if against else 0)

        best = min(cand, key=total)
        if cost(best, f[0], f[1]) >= 900:
            print(f"  warning: {f[0]} -> {f[1]} crosses a shape")
        paths[(f[0], f[1])] = best
        placed += [(a, b, f[0], f[1]) for a, b in segs(best)]
    return paths


def place_labels(p, boxes, paths, lanes):
    """Put every label at the free spot closest to its element. Returns (x, y, anchor, lines)."""
    segs = [(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])) for path in paths.values() for a, b in zip(path, path[1:])]
    shapes, used, out = list(boxes.values()), [], []
    borders = [y for y, _ in lanes.values()]

    def score(x, y, w, h):
        c = 0
        for x1, y1, x2, y2 in segs:
            c += 40 * (x2 > x - 1 and x1 < x + w + 1 and y2 > y - 1 and y1 < y + h + 1)
        for bx, by, bw, bh in shapes:
            c += 100 * (bx + bw > x and bx < x + w and by + bh > y and by < y + h)
        for ux, uy, uw, uh in used:
            c += 100 * (ux + uw > x - 3 and ux < x + w + 3 and uy + uh > y and uy < y + h)
        return c + 8 * any(y < b < y + h for b in borders)

    def put(cands, lines, w, h):
        best = min(range(len(cands)), key=lambda i: score(*cands[i][:2], w, h) + i * 0.9)
        x, y, anchor = cands[best]
        used.append((x, y, w, h))
        out.append(({"start": x, "middle": x + w / 2, "end": x + w}[anchor], y + 11, anchor, lines))

    for nid, n in p["nodes"].items():
        if n[0] in SIZE and n[1]:
            x, y, w, h = boxes[nid]
            lines = wrap(n[1], 18)
            lw, lh = max(map(len, lines)) * 6.4, 14 * len(lines)
            cx = x + w / 2
            put(
                [
                    (cx - lw / 2, y + h + 4, "middle"),
                    (cx - lw / 2, y - lh - 4, "middle"),
                    (x + w + 5, y + h - 4, "start"),
                    (x - lw - 5, y + h - 4, "end"),
                    (x + w + 3, y - lh + 6, "start"),
                    (x - lw - 3, y - lh + 6, "end"),
                ],
                lines,
                lw,
                lh,
            )
    many = {f[0] for f in p["flows"] if sum(g[0] == f[0] for g in p["flows"]) > 3}
    for f in p["flows"]:
        if len(f) > 2 and f[2]:
            path, lw = paths[(f[0], f[1])], len(f[2]) * 6.4
            pairs = list(zip(path, path[1:]))
            cands = []
            for (x1, y1), (x2, y2) in reversed(pairs) if f[0] in many else pairs:
                if abs(y1 - y2) < 1:
                    left, right = min(x1, x2), max(x1, x2)
                    xs = [left + 5, (left + right - lw) / 2, right - lw - 12]
                    if x2 < x1:
                        xs.reverse()
                    cands += [(x, y, "start") for x in xs for y in (y1 - 17, y1 + 4)]
                else:
                    ys = [y1 + (12 if y2 > y1 else -26), y1 + (30 if y2 > y1 else -44), (y1 + y2) / 2 - 7]
                    cands += [(x, y, a) for y in ys for x, a in ((x1 + 6, "start"), (x1 - lw - 6, "end"))]
            put(cands, [f[2]], lw, 14)
    return out


def wrap(label, width):
    return textwrap.wrap(label, width) or [""]


MARKS = {"user": "Person", "service": "Automatic", "receive": "External", "call": "Sub-process", "multi": "Person, one per approver"}


def in_french(p):
    """The same process with French labels. Lanes keep their English name as key."""
    fr = {
        k: v.replace(" ?", "\u00a0?")
        for k, v in json.loads((HERE.parent / "prototype" / "static" / "fr.json").read_text(encoding="utf-8")).items()
    }
    t = lambda s: fr[s] if s else s  # noqa: E731
    return dict(
        p,
        name=t(p["name"]),
        nodes={k: (n[0], t(n[1]), *n[2:]) for k, n in p["nodes"].items()},
        flows=[(f[0], f[1], t(f[2]), *f[3:]) if len(f) > 2 else f for f in p["flows"]],
    ), fr


def svg(pid, p, lanes, boxes, paths, W, H, words=None):
    words = words or {}
    o = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" role="img" aria-label={quoteattr(p["name"])} font-family="Inter, Segoe UI, Arial, sans-serif" font-size="13">',
        '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#4A545C"/></marker></defs>',
        f'<rect width="{W:.0f}" height="{H:.0f}" fill="#FFFFFF"/>',
        f'<text x="{PAD}" y="{PAD + 14}" font-size="16" font-weight="600" fill="#1D252B">{escape(p["name"])}</text>',
    ]
    for lane, (y, h) in lanes.items():
        c = COLORS.get(lane, "#55616B")
        o.append(f'<rect x="{PAD}" y="{y}" width="{W - 2 * PAD:.0f}" height="{h}" fill="{c}" fill-opacity="0.05" stroke="#C9D0D5"/>')
        o.append(f'<rect x="{PAD}" y="{y}" width="{HEAD_W - 10}" height="{h}" fill="{c}"/>')
        ls = wrap(words.get(lane, lane), 13)
        for i, l in enumerate(ls):
            o.append(
                f'<text x="{PAD + (HEAD_W - 10) / 2}" y="{y + h / 2 + 5 + (i - (len(ls) - 1) / 2) * 17}" text-anchor="middle" fill="#fff" font-weight="600">{escape(l)}</text>'
            )
    labels = []
    for x, y, anchor, lines in place_labels(p, boxes, paths, lanes):
        for i, l in enumerate(lines):
            labels.append(
                f'<text x="{x:.0f}" y="{y + i * 14:.0f}" text-anchor="{anchor}" font-size="12" fill="#1D252B" stroke="#fff" stroke-width="3" paint-order="stroke">{escape(l)}</text>'
            )
    for f in p["flows"]:
        path = paths[(f[0], f[1])]
        o.append(
            f'<path data-flow="{f[0]}--{f[1]}" d="M'
            + " L".join(f"{x:.0f} {y:.0f}" for x, y in path)
            + '" fill="none" stroke="#4A545C" stroke-width="1.4" marker-end="url(#arr)"/>'
        )
    for nid, n in p["nodes"].items():
        x, y, w, h = boxes[nid]
        c, t = COLORS.get(n[2], "#55616B"), n[0]
        o.append(f'<g data-node="{nid}" class="n n-{t}">')
        cx, cy = x + w / 2, y + h / 2
        if t in SIZE:
            if t == "gw":
                o.append(
                    f'<path class="shape" d="M{cx} {y}L{x + w} {cy}L{cx} {y + h}L{x} {cy}z" fill="#fff" stroke="{c}" stroke-width="2"/>'
                )
                o.append(
                    f'<path d="M{cx - 7} {cy - 7}L{cx + 7} {cy + 7}M{cx + 7} {cy - 7}L{cx - 7} {cy + 7}" stroke="{c}" stroke-width="2.4"/>'
                )
            else:
                o.append(
                    f'<circle class="shape" cx="{cx}" cy="{cy}" r="18" fill="#fff" stroke="{c}" stroke-width="{4 if t == "end" else 2}"/>'
                )
                if t == "timer":
                    o.append(
                        f'<circle cx="{cx}" cy="{cy}" r="13" fill="none" stroke="{c}"/><path d="M{cx} {cy - 9}V{cy}L{cx + 6} {cy + 4}" stroke="{c}" stroke-width="1.6" fill="none"/>'
                    )
        else:
            o.append(
                f'<rect class="shape" x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fff" stroke="{c}" stroke-width="{3 if t == "call" else 1.6}"/>'
            )
            mark = MARKS["multi" if len(n) > 4 and n[4].get("multi") else t]
            mark = words.get(mark, mark)
            o.append(f'<text x="{cx}" y="{y + 13}" text-anchor="middle" font-size="10" fill="{c}">{mark}</text>')
            ls = wrap(n[1], 18)
            for i, l in enumerate(ls):
                o.append(
                    f'<text x="{cx}" y="{cy + 11 + (i - (len(ls) - 1) / 2) * 15}" text-anchor="middle" fill="#1D252B">{escape(l)}</text>'
                )
        o.append("</g>")
    return "\n".join(o + labels + ["</svg>"])


def bpmn(pid, p, lanes, boxes, paths, W, H):
    o = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:flowable="http://flowable.org/bpmn" xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:omgdc="http://www.omg.org/spec/DD/20100524/DC" xmlns:omgdi="http://www.omg.org/spec/DD/20100524/DI" targetNamespace="https://comp.example/p2p">',
        f'<collaboration id="collab_{pid}"><participant id="pool_{pid}" name={quoteattr(p["name"])} processRef="{pid}"/></collaboration>',
        f'<process id="{pid}" name={quoteattr(p["name"])} isExecutable="true">',
        "<laneSet>",
    ]
    for i, lane in enumerate(p["lanes"]):
        refs = "".join(f"<flowNodeRef>{nid}</flowNodeRef>" for nid, n in p["nodes"].items() if n[2] == lane)
        o.append(f'<lane id="lane_{pid}_{i}" name={quoteattr(lane)}>{refs}</lane>')
    o.append("</laneSet>")
    for nid, n in p["nodes"].items():
        t, label, opt = n[0], quoteattr(n[1]), (n[4] if len(n) > 4 else {})
        if t == "start":
            o.append(f'<startEvent id="{nid}" name={label}/>')
        elif t == "end":
            o.append(f'<endEvent id="{nid}" name={label}/>')
        elif t == "gw":
            o.append(f'<exclusiveGateway id="{nid}" name={label}/>')
        elif t == "timer":
            o.append(
                f'<intermediateCatchEvent id="{nid}" name={label}><timerEventDefinition><timeDate>${{nextDueDate}}</timeDate></timerEventDefinition></intermediateCatchEvent>'
            )
        elif t == "receive":
            o.append(f'<receiveTask id="{nid}" name={label}/>')
        elif t == "service":
            o.append(f'<serviceTask id="{nid}" name={label} flowable:type="external-worker" flowable:topic="{pid}.{nid}"/>')
        elif t == "call":
            o.append(
                f'<callActivity id="{nid}" name={label} calledElement="{opt["called"]}" flowable:inheritVariables="true"><extensionElements>'
                + "".join(f'<flowable:out source="{v}" target="{v}"/>' for v in RETURNS[opt["called"]])
                + "</extensionElements></callActivity>"
            )
        elif t == "user":
            if opt.get("multi"):
                # Approvers are decided at run time: the route is a list variable, one task per entry, stop at the first rejection.
                # Entries are objects: a plain JSON string arrives as assignee with its quotation marks when sent over REST.
                o.append(
                    f'<userTask id="{nid}" name={label} flowable:assignee="${{approver.id}}"><multiInstanceLoopCharacteristics isSequential="true" flowable:collection="approvers" flowable:elementVariable="approver"><completionCondition>${{approved == false}}</completionCondition></multiInstanceLoopCharacteristics></userTask>'
                )
            elif opt.get("assignee"):
                o.append(f'<userTask id="{nid}" name={label} flowable:assignee="${{{opt["assignee"]}}}"/>')
            else:
                o.append(f'<userTask id="{nid}" name={label} flowable:candidateGroups="{GROUPS[n[2]]}"/>')
    for i, f in enumerate(p["flows"]):
        name = f" name={quoteattr(f[2])}" if len(f) > 2 and f[2] else ""
        cond = f'<conditionExpression xsi:type="tFormalExpression">{escape("${" + f[3] + "}")}</conditionExpression>' if len(f) > 3 else ""
        o.append(f'<sequenceFlow id="f_{pid}_{i}" sourceRef="{f[0]}" targetRef="{f[1]}"{name}>{cond}</sequenceFlow>')
    o.append("</process>")
    o.append(f'<bpmndi:BPMNDiagram id="dia_{pid}"><bpmndi:BPMNPlane id="plane_{pid}" bpmnElement="collab_{pid}">')
    top = min(y for y, _ in lanes.values())
    tot = sum(h for _, h in lanes.values())
    o.append(
        f'<bpmndi:BPMNShape id="s_pool_{pid}" bpmnElement="pool_{pid}" isHorizontal="true"><omgdc:Bounds x="{PAD + HEAD_W - 70}" y="{top}" width="{W - 2 * PAD - HEAD_W + 70}" height="{tot}"/></bpmndi:BPMNShape>'
    )
    for i, (y, h) in enumerate(lanes.values()):
        o.append(
            f'<bpmndi:BPMNShape id="s_lane_{pid}_{i}" bpmnElement="lane_{pid}_{i}" isHorizontal="true"><omgdc:Bounds x="{PAD + HEAD_W - 40}" y="{y}" width="{W - 2 * PAD - HEAD_W + 40}" height="{h}"/></bpmndi:BPMNShape>'
        )
    for nid, (x, y, w, h) in boxes.items():
        o.append(
            f'<bpmndi:BPMNShape id="s_{nid}" bpmnElement="{nid}"><omgdc:Bounds x="{x}" y="{y}" width="{w}" height="{h}"/></bpmndi:BPMNShape>'
        )
    for i, f in enumerate(p["flows"]):
        pts = "".join(f'<omgdi:waypoint x="{x}" y="{y}"/>' for x, y in paths[(f[0], f[1])])
        o.append(f'<bpmndi:BPMNEdge id="e_{pid}_{i}" bpmnElement="f_{pid}_{i}">{pts}</bpmndi:BPMNEdge>')
    o.append("</bpmndi:BPMNPlane></bpmndi:BPMNDiagram></definitions>")
    return "\n".join(o)


def build():
    """Every generated file as {path: text}."""
    out = {}
    for pid, p in PROCESSES.items():
        lanes, boxes, W, H = layout(p)
        paths = route(p, boxes)
        name = f"process-{pid.replace('_', '-')}"
        french, words = in_french(p)
        out[HERE / f"{pid}.bpmn"] = bpmn(pid, p, lanes, boxes, paths, W, H)
        out[OUT_SVG / f"{name}.svg"] = svg(pid, p, lanes, boxes, paths, W, H)
        out[OUT_SVG / f"{name}.fr.svg"] = svg(pid, french, lanes, boxes, paths, W, H, words)
    return out


def main():
    files = build()
    if "--check" in sys.argv:  # compares without writing; also finds files of a process that no longer exists
        found = {*HERE.glob("*.bpmn"), *OUT_SVG.glob("process-*.svg")}
        stale = [f.name for f, text in files.items() if not f.exists() or f.read_text(encoding="utf-8") != text] + [
            f.name for f in found - set(files)
        ]
        if stale:
            sys.exit(f"Out of date: {', '.join(sorted(stale))}. Run python processes/build_processes.py")
        return
    OUT_SVG.mkdir(parents=True, exist_ok=True)
    for f, text in files.items():
        f.write_text(text, encoding="utf-8")
    print(f"{len(files)} files written")


if __name__ == "__main__":
    main()
