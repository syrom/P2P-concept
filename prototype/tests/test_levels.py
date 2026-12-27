"""Approval levels by amount: direct manager always, level 2 above EUR 25,000, level 3 above EUR 100,000."""

from datetime import date
from decimal import Decimal as D

import pytest
from app.buying import Invalid
from app.scenarios import line


def who(e, amount, requester="camille", dptmt="FR-OPS", ent="FR01", **kw):
    p = dict(basis="DPTMT", proj=None, runtime=None, over_budget=False) | kw
    return [(a, n) for _, a, _, n in e.route(ent, p["basis"], dptmt, p["proj"], p["runtime"], D(str(amount)), requester, p["over_budget"])]


@pytest.mark.parametrize(
    "amount,want", [(1, 1), (4999, 1), (5000, 1), (25000, 1), ("25000.01", 2), (100000, 2), ("100000.01", 3), (1500000, 3)]
)
def test_levels_add_up(fresh, amount, want):
    assert who(fresh, amount) == [("hugo", 1), ("isabelle", 2), ("philippe", 3)][:want]


def test_short_reporting_line_ends_at_the_top(fresh):
    assert who(fresh, 200000, "lucia", "ES-OPS", "ES01") == [("javier", 1), ("philippe", 2)]


def test_own_staff_never_approve_for_their_manager(fresh):
    assert who(fresh, 900, "hugo") == [("isabelle", 1)]
    assert who(fresh, 30000, "isabelle") == [("philippe", 1)]
    assert [a for a, _ in who(fresh, 900, "philippe")] == ["helene"]  # the second approver of the entity
    fresh.db.con.execute("DELETE FROM role_assignment WHERE role = 'SECOND_APPROVER'")
    with pytest.raises(Invalid):
        who(fresh, 900, "philippe")


def test_project_levels_follow_the_owner(fresh):
    p = dict(basis="PROJ", proj="P-ATLAS", runtime=["karl", "luc"])
    assert who(fresh, 25000, "jonas", **p) == [("isabelle", 1), ("karl", None), ("luc", None)]
    assert who(fresh, 25001, "jonas", **p) == [("isabelle", 1), ("karl", None), ("luc", None), ("philippe", 2)]


def test_levels_differ_per_entity_and_date(fresh):
    e = fresh
    e.db.upd("approval_level", dict(ent_code="DE01", level=2), valid_to=date(2026, 10, 31))
    e.db.ins("approval_level", ent_code="DE01", level=2, above_eur=D(10000), valid_from=date(2026, 11, 1), valid_to=None)
    assert who(e, 12000, "jonas", "DE-OPS", "DE01") == [("anna", 1), ("karl", 2)]
    assert who(e, 12000) == [("hugo", 1)]


def split(e, count, amount):
    for i in range(count):
        with e.db.tx():
            e.submit(
                "camille",
                dict(title=f"Part {i}", justification="Test", supplier_id="S-SECUR", lines=[line("Helmets", "SAFETY", 1, amount)]),
            )
        e.flow.settle()
    with e.db.tx():
        e.run_controls()
    e.flow.settle()
    return {r["rule"] for r in e.db.q("SELECT rule FROM control_alert WHERE rule LIKE 'Possible%'")}


@pytest.mark.parametrize(
    "count,amount,want",
    [
        (2, 12500, set()),
        (2, 12501, {"Possible splitting below an approval level"}),
        (1, 26000, set()),
        (2, 26000, {"Possible order splitting"}),
        (3, 20000, {"Possible order splitting", "Possible splitting below an approval level"}),
    ],
)
def test_splitting_is_found(fresh, count, amount, want):
    assert split(fresh, count, amount) == want


@pytest.mark.parametrize(
    "requester,amount,want",
    [
        ("camille", 25000, [("isabelle", "PROJECT_OWNER", 1)]),  # COMP: the owner alone, without the manager of the requester
        ("camille", 25001, [("isabelle", "PROJECT_OWNER", 1), ("philippe", "PROJECT_LEVEL", 2)]),
        ("isabelle", 900, [("philippe", "PROJECT_LEVEL", 1)]),  # the owner buys: the manager above decides
    ],
)
def test_project_owner_decides_alone_but_never_for_himself(fresh, requester, amount, want):
    got = fresh.route("FR01", "PROJ", "FR-OPS", "P-ATLAS", [], D(amount), requester, False)
    assert [(acting, basis, level) for _, acting, basis, level in got] == want


@pytest.mark.parametrize("requester", ["philippe", "isabelle"])
def test_nobody_above_or_equal_to_the_owner_approves_the_own_purchase(fresh, requester):
    got = fresh.route("FR01", "PROJ", "FR-OPS", "P-ATLAS", ["luc"], D(120000), requester, True)
    assert got and all(requester not in s[:2] for s in got)
    assert not any(requester in fresh.managers(s[1]) for s in got if s[2] in ("PROJECT_OWNER", "PROJECT_LEVEL"))
