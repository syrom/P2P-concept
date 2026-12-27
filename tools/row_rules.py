"""Reads the row rules in db/postgres_hardening.sql and says them in words, for docs/03. An unknown rule stops the build."""

import re

ROLES = {
    "{ALL}": "purchasers, accountants and supervision of the entity",
    "{ACT}": "purchasers and accountants of the entity",
    "{AP}": "accountants and supervision of the entity",
    "{ACC}": "accountants of the entity",
    "{REQ}": "requesters of the entity",
}
WORDS = {f"ent_code IN {k}": v for k, v in ROLES.items()} | {
    "true": "everybody",
    "{ME} IS NOT NULL": "every known person",
    "{SUP}": "supervision",
    "{BUY}": "purchasers",
    "{BOSS}": "the manager of the absent person",
    "{PR}": "whoever sees the requisition",
    "{PR_ACT}": ROLES["{ACT}"],
    "{PO}": "whoever sees the order",
    "{PO_ACT}": ROLES["{ACT}"],
    "{PO_OWN}": "the requester; the substitute for the receipt",
    "{INV}": "whoever sees the invoice",
    "{INV_ACT}": ROLES["{ACT}"],
    "{BID} IN {ALL})": ROLES["{ALL}"],
    "{BID} IN {ACT})": ROLES["{ACT}"],
    "{TXN} IN {ALL})": ROLES["{ALL}"],
    "{TXN} IN {ACT})": ROLES["{ACT}"],
    "txn_id IN (SELECT p2p_txns(true))": "requester, approvers, the substitute for the receipt and the manager of a person with a late step",
    "txn_id IN (SELECT p2p_txns(false))": "requester and the substitute for the receipt",
    "requester_id = {ME}": "the requester",
    "requester_id = {ME} AND ent_code IN {REQ}": "the requester, in an entity where he or she may buy",
    "pr_id IN {OWN}": "the requester",
    "pr_id IN {APPR}": "its approvers",
    "pr_id IN {GET}": "the substitute for the receipt",
    "pr_id IN {LATE}": "the manager of a person with a late step",
    "received_by = {ME} AND ({PO_ACT} OR {PO_OWN})": "the person who confirms, in the own name",
    "EXISTS (SELECT 1 FROM receipt x WHERE x.receipt_id = {T}.receipt_id)": "whoever sees the receipt",
    "EXISTS (SELECT 1 FROM receipt x WHERE x.receipt_id = {T}.receipt_id AND x.received_by = {ME})": "the person who confirms",
    "{ME} IS NOT NULL AND contract_type = 'FRAMEWORK'": "everybody, for framework contracts",
    "owner_id = {ME}": "the contract owner",
    "contract_id IN (SELECT p2p_contracts())": "requester and approvers of the contract",
    "EXISTS (SELECT 1 FROM contract x WHERE x.contract_id = {T}.contract_id)": "whoever sees the contract",
    "EXISTS (SELECT 1 FROM contract x WHERE x.contract_id = {T}.contract_id AND x.ent_code IN {ACT})": ROLES["{ACT}"],
    "recorded_by = {ME} AND EXISTS (SELECT p2p_ents('ACCOUNTANT'))": "accountants, in their own name",
    "ent_code IS NULL AND EXISTS (SELECT p2p_ents('ACCOUNTANT', 'SUPERVISOR'))": "all accountants and supervision while the entity is unknown",
    "ent_code IS NULL AND EXISTS (SELECT p2p_ents('ACCOUNTANT'))": "all accountants while the entity is unknown",
    "EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.final_invoice_id)": "whoever sees the final invoice",
    "EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.final_invoice_id AND x.ent_code IN {ACT})": ROLES["{ACT}"],
    "budget_id IN (SELECT p2p_budgets())": "the manager of the department or the owner of the project",
    "EXISTS (SELECT 1 FROM budget x WHERE x.budget_id = {T}.budget_id)": "whoever sees the budget",
    "EXISTS (SELECT 1 FROM budget x WHERE x.budget_id = {T}.budget_id AND x.ent_code IN {ACT})": ROLES["{ACT}"],
    "actor_id = {LOG}": "the person who acted",
    "{SUP} AND txn_id IS NULL": "supervision, for entries without a transaction",
    "EXISTS (SELECT 1 FROM event_log x WHERE x.seq = {T}.seq)": "whoever sees the log entry",
    "EXISTS (SELECT 1 FROM event_log x WHERE x.seq = {T}.seq AND x.actor_id = {LOG})": "the person who acted",
    "status = 'OPEN' AND {ME} IS NOT NULL": "every known person, only as an open finding",
    "person_id = {ME}": "the person",
    "named_by = {ME} AND (delegator_id = {ME} OR {BOSS})": "the absent person or the direct manager, in the own name",
    "delegator_id = {ME}": "the absent person",
    "delegate_id = {ME}": "the substitute",
}


def clauses(rule):
    """The alternatives of a rule: split at OR outside of brackets."""
    out, depth, start = [], 0, 0
    for i, c in enumerate(rule):
        depth += (c == "(") - (c == ")")
        if depth == 0 and rule.startswith(" OR ", i):
            out.append(rule[start:i])
            start = i + 4
    return [*out, rule[start:]]


def granted(sql, verb):
    """Tables on which ordinary persons hold a right at all; without it a rule has no effect."""
    found = set()
    for kind, what, tables, who in re.findall(
        r"^(GRANT|REVOKE) ([A-Z, ]*?(?:\([\w, ]+\))?) ON ([\w,\s]+?) (?:TO|FROM) ([\w, ]+);", sql, re.M
    ):
        if verb in what and "p2p_app" in who:
            names = set(re.findall(r"\w+", tables))
            found = found | names if kind == "GRANT" else found - names
    return found


def table(sql):
    """Markdown rows: table, who sees, who adds, who changes."""
    block = re.sub(r"--.*", "", sql[sql.index("FOR p IN SELECT * FROM (VALUES") + 30 : sql.index(") AS d (t, sees, adds, changes)")])
    text = r"(NULL|'(?:[^']|'')*')"
    rows = re.findall(rf"\(\s*'(\w+)',\s*{text},\s*{text},\s*{text}\s*\)", block)
    assert len(rows) == len(re.findall(r"\(\s*'\w+',", block)), "a row rule could not be read"
    may_add, may_change, out = granted(sql, "INSERT"), granted(sql, "UPDATE"), []
    for name, sees, adds, changes in rows:
        cells = []
        for rule, allowed in ((sees, True), (adds, name in may_add), (adds if changes == "NULL" else changes, name in may_change)):
            said = [] if rule == "NULL" or not allowed else [WORDS[c] for c in clauses(rule[1:-1].replace("''", "'"))]
            words = "; ".join(dict.fromkeys(said)) or "nobody"
            cells.append(words[0].upper() + words[1:])
        out.append(f"| `{name}` | " + " | ".join(cells) + " |")
    return out
