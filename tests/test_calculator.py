from datetime import date

import pytest

from app import calculator as calc


def flow(lp, d, kind, amount):
    return {"lp_name": lp, "flow_date": d, "flow_type": kind, "amount": amount}


@pytest.fixture
def snapshot():
    # 약정총액 1,000원: A 600(60%), B 400(40%). 기준일 평가액 1,000원.
    return {
        "base_date": date(2024, 12, 31),
        "total_commitment": 1000,
        "nav": 1000,
        "commitments": [{"lp_name": "A", "commitment": 600}, {"lp_name": "B", "commitment": 400}],
        "cash_flows": [
            flow("A", date(2023, 1, 1), "contribution", 300),
            flow("B", date(2023, 1, 1), "contribution", 200),
            flow("A", date(2024, 6, 30), "distribution", 60),
            flow("A", date(2025, 3, 31), "contribution", 300),  # 기준일 이후: 제외
        ],
    }


# ---------- 반올림·누적·지분율 ----------

def test_round_won_rounds_half_up():
    assert calc.round_won(2.5) == 3
    assert calc.round_won(2.4) == 2
    assert calc.round_won(333.5) == 334


def test_cumulative_amounts_exclude_flows_after_base_date(snapshot):
    metrics = calc.calculate_fund_metrics(snapshot)
    assert metrics["contributed"] == 500
    assert metrics["distributed"] == 60


def test_lp_share_and_nav(snapshot):
    a = calc.calculate_lp_metrics(snapshot, "A")
    assert a["share"] == pytest.approx(0.6)
    assert a["nav"] == 600
    assert a["contributed"] == 300
    assert a["distributed"] == 60


def test_lp_nav_is_rounded_to_won():
    share = calc.lp_share(1, 3)
    assert calc.lp_nav(1000, share) == 333  # 333.33... → 333
    assert calc.lp_nav(1001, calc.lp_share(1, 2)) == 501  # 500.5 → 501


def test_lp_share_with_zero_total_is_none():
    assert calc.lp_share(100, 0) is None


def test_unknown_lp_returns_none(snapshot):
    assert calc.calculate_lp_metrics(snapshot, "없는LP") is None


# ---------- IRR: 손으로 검증 가능한 예시 ----------

def test_xirr_one_year_ten_percent():
    # 2021-01-01에 1,000 출자, 365일 뒤 1,100 회수 → 정확히 10%
    flows = [(date(2021, 1, 1), -1000), (date(2022, 1, 1), 1100)]
    assert calc.xirr(flows) == pytest.approx(0.10, abs=1e-9)


def test_xirr_two_years_doubles():
    # 1,000 → 730일(365×2) 뒤 1,210: (1+r)^2 = 1.21 → r = 10%
    flows = [(date(2021, 1, 1), -1000), (date(2023, 1, 1), 1210)]
    assert calc.xirr(flows) == pytest.approx(0.10, abs=1e-9)


def test_xirr_loss_is_negative():
    # 1,000 → 365일 뒤 900: -10%
    flows = [(date(2021, 1, 1), -1000), (date(2022, 1, 1), 900)]
    assert calc.xirr(flows) == pytest.approx(-0.10, abs=1e-9)


def test_xirr_multiple_flows_npv_is_zero():
    flows = [(date(2021, 1, 1), -1000), (date(2021, 7, 1), -500),
             (date(2022, 3, 1), 300), (date(2023, 1, 1), 1500)]
    rate = calc.xirr(flows)
    assert rate is not None
    assert calc.xnpv(rate, calc.year_fractions(flows)) == pytest.approx(0, abs=1e-6)


def test_xirr_without_sign_change_is_none():
    assert calc.xirr([(date(2021, 1, 1), -1000), (date(2022, 1, 1), -100)]) is None
    assert calc.xirr([(date(2021, 1, 1), 1000)]) is None


def test_bisection_matches_newton():
    flows = [(date(2021, 1, 1), -1000), (date(2022, 1, 1), 1100)]
    points = calc.year_fractions(flows)
    assert calc.bisection_irr(points) == pytest.approx(0.10, abs=1e-9)


def test_xirr_very_high_return_found():
    # 1,000 → 365일 뒤 50,000: 4,900%
    flows = [(date(2021, 1, 1), -1000), (date(2022, 1, 1), 50000)]
    assert calc.xirr(flows) == pytest.approx(49.0, rel=1e-6)


# ---------- 펀드·LP IRR 조립 ----------

def test_lp_irr_uses_lp_nav_at_base_date():
    snapshot = {
        "base_date": date(2022, 1, 1),
        "total_commitment": 2000,
        "nav": 2200,
        "commitments": [{"lp_name": "A", "commitment": 1000}, {"lp_name": "B", "commitment": 1000}],
        "cash_flows": [
            flow("A", date(2021, 1, 1), "contribution", 1000),
            flow("B", date(2021, 1, 1), "contribution", 1000),
        ],
    }
    # A: 1,000 출자, 1년 뒤 평가액 1,100 → 10%
    assert calc.calculate_lp_metrics(snapshot, "A")["irr"] == pytest.approx(0.10, abs=1e-9)
    # 펀드: 2,000 출자, 1년 뒤 평가액 2,200 → 10%
    assert calc.calculate_fund_metrics(snapshot)["irr"] == pytest.approx(0.10, abs=1e-9)


def test_lp_irr_none_when_no_positive_value():
    snapshot = {
        "base_date": date(2022, 1, 1),
        "total_commitment": 1000,
        "nav": 0,
        "commitments": [{"lp_name": "A", "commitment": 1000}],
        "cash_flows": [flow("A", date(2021, 1, 1), "contribution", 1000)],
    }
    assert calc.calculate_lp_metrics(snapshot, "A")["irr"] is None
