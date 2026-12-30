"""The calculation behind docs/12 and docs/13, checked against figures worked out by hand."""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import business_case as bc


def test_sizing():
    s = bc.sizing(bc.values())
    assert round(s["calls"]) == 233  # 3,500 / 60 * 4
    assert s["pods"] == 14  # 233.3 * 1.5 * 0.05 / 0.65 / 2 = 13.5
    assert s["requesters"] == 10_200


def test_prices_by_hand():
    v = bc.values()
    assert bc.hardware_lines(v)[0][2] == 7 * 24_173
    assert bc.hardware(v) == Decimal("253453.92")
    assert bc.rate(v, "team") == 710
    assert bc.support(v, Decimal(12_000)) == 1_040  # 9 % of 10,000 and 7 % of 2,000
    assert bc.staff(v, "cloud")[0][2] == 155_400  # 1.5 * 70,000 * 1.48


@pytest.mark.parametrize("variant", bc.VARIANTS)
def test_total_is_the_sum_of_the_years(variant):
    v = bc.values()
    s = bc.summary(v, variant)
    assert s["total"] == sum(sum(r) for r in bc.model(v, variant).values())
    assert abs(s["total"] - s["build"] - 5 * s["run"]) < Decimal("0.01")
    low, high = (bc.summary(bc.values(c), variant)["total"] for c in ("low", "high"))
    assert low < s["total"] < high


def test_every_input_has_a_source():
    for r in bc.ROWS:
        assert "https://" in r["source"] or r["source"].startswith(
            ("Judgement", "COMP", "docs/", "Measured", "Requirement", "Constant prices", "8,760", "12 hours", "10 hours", "35 ENTs")
        ), r["key"]
