"""The calculation behind docs/14, checked against figures worked out by hand."""

import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import business_case as bc
import buy_case as buy

CENT = Decimal("0.01")


def test_fees_by_hand():
    v = buy.values()
    assert v["sub_basware"] == Decimal(240_999 + 13_000 + 115_632 + 6_300)
    assert round(buy.euro(v, "sub_basware")) == 450_676  # 375,931 / 0.83415
    assert v["sub_ivalua"] == 450_000 + 300_000 + 50_000 + 30_000 + 185_000
    assert round(buy.euro(v, "sub_ivalua")) == 951_979  # 1,015,000 / 1.0662


def test_fee_rises_after_the_first_full_year():
    fee = buy.euro(buy.values(), "sub_basware")
    row = buy.model(buy.values(), "basware")["Run: subscription"]
    assert row[:2] == [0, fee]
    assert row[5] == fee * Decimal("1.03") ** 4


@pytest.mark.parametrize("provider", buy.PROVIDERS)
def test_total_is_the_sum_of_the_years(provider):
    v = buy.values()
    s = buy.summary(v, provider)
    assert abs(s["total"] - sum(sum(r) for r in buy.model(v, provider).values())) < CENT
    assert abs(s["total"] - s["build"] - 5 * s["run"]) < CENT
    low, high = (buy.summary(buy.values(c), provider)["total"] for c in ("low", "high"))
    assert low < s["total"] < high


@pytest.mark.parametrize("provider", buy.PROVIDERS)
def test_at_the_price_limit_both_cost_the_same(provider):
    v = buy.values()
    make = buy.summary(v, "cloud")["total"]
    rate = v[f"sub_{provider}"] / buy.euro(v, f"sub_{provider}")
    limit = v | {f"sub_{provider}": buy.break_even_fee(v, provider) * rate}
    assert abs(buy.summary(limit, provider)["total"] - make) < CENT


def test_own_software_is_the_same_as_in_docs_13():
    for x in bc.VARIANTS:
        assert buy.summary(buy.values(), x) == bc.summary(bc.values(), x)


def test_every_input_has_a_source():
    for r in buy.ROWS:
        assert "https://" in r["source"] or r["source"].startswith("Judgement"), r["key"]
        assert Decimal(r["low"]) <= Decimal(r["base"]) <= Decimal(r["high"]), r["key"]
