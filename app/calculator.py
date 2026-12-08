"""계산: 누적 합계, 지분율, 평가액, IRR(XIRR). 외부 라이브러리 없이 구현한다.

snapshot 형식 (db.load_snapshot 결과):
    base_date: date, total_commitment: int, nav: int,
    commitments: [{lp_name, commitment}],
    cash_flows: [{lp_name, flow_date: date, flow_type: 'contribution'|'distribution', amount}]
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

DAYS_PER_YEAR = 365
CONTRIBUTION = "contribution"
DISTRIBUTION = "distribution"


def round_won(value) -> int:
    """원 단위 반올림 (0.5는 올림)."""
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------- 누적 합계·지분율·평가액 ----------

def flows_until(cash_flows: list[dict], base_date: date, lp_name: str | None = None) -> list[dict]:
    """기준일 이하 현금흐름만 고른다. lp_name을 주면 그 LP 것만."""
    return [f for f in cash_flows
            if f["flow_date"] <= base_date and (lp_name is None or f["lp_name"] == lp_name)]


def cumulative_amount(cash_flows: list[dict], flow_type: str) -> int:
    return sum(f["amount"] for f in cash_flows if f["flow_type"] == flow_type)


def lp_share(lp_commitment: int, total_commitment: int) -> float | None:
    if total_commitment == 0:
        return None
    return lp_commitment / total_commitment


def lp_nav(fund_nav: int, share: float | None) -> int | None:
    if share is None:
        return None
    return round_won(fund_nav * share)


# ---------- IRR (XIRR) ----------

def build_irr_flows(cash_flows: list[dict], base_date: date, nav: int | None) -> list[tuple[date, float]]:
    """출자는 음수, 분배는 양수, 기준일에 평가액을 양수로 더한다."""
    flows = [(f["flow_date"], -f["amount"] if f["flow_type"] == CONTRIBUTION else f["amount"])
             for f in cash_flows]
    if nav:
        flows.append((base_date, nav))
    return flows


def year_fractions(flows: list[tuple[date, float]]) -> list[tuple[float, float]]:
    start = min(d for d, _ in flows)
    return [((d - start).days / DAYS_PER_YEAR, amount) for d, amount in flows]


def xnpv(rate: float, points: list[tuple[float, float]]) -> float:
    return sum(amount / (1 + rate) ** t for t, amount in points)


def xnpv_derivative(rate: float, points: list[tuple[float, float]]) -> float:
    return sum(-t * amount / (1 + rate) ** (t + 1) for t, amount in points)


def has_sign_change(flows: list[tuple[date, float]]) -> bool:
    return any(a > 0 for _, a in flows) and any(a < 0 for _, a in flows)


def newton_irr(points, guess: float = 0.1, max_iter: int = 100, tol: float = 1e-10) -> float | None:
    rate = guess
    for _ in range(max_iter):
        derivative = xnpv_derivative(rate, points)
        if derivative == 0:
            return None
        new_rate = rate - xnpv(rate, points) / derivative
        if new_rate <= -1:
            return None
        if abs(new_rate - rate) < tol:
            return new_rate
        rate = new_rate
    return None


def bisection_irr(points, max_iter: int = 500, tol: float = 1e-12) -> float | None:
    low, high = -0.999999, 1.0
    npv_low = xnpv(low, points)
    while xnpv(high, points) * npv_low > 0:
        high *= 2
        if high > 1e6:
            return None
    for _ in range(max_iter):
        mid = (low + high) / 2
        npv_mid = xnpv(mid, points)
        if npv_mid * npv_low > 0:
            low, npv_low = mid, npv_mid
        else:
            high = mid
        if high - low < tol:
            break
    return (low + high) / 2


def xirr(flows: list[tuple[date, float]]) -> float | None:
    """날짜별 현금흐름의 연 수익률. 계산할 수 없으면 None."""
    if len(flows) < 2 or not has_sign_change(flows):
        return None
    points = year_fractions(flows)
    try:
        rate = newton_irr(points)
        if rate is None:
            rate = bisection_irr(points)
    except (OverflowError, ZeroDivisionError):
        rate = None
    return rate


# ---------- 펀드·LP 지표 ----------

def calculate_fund_metrics(snapshot: dict) -> dict:
    base_date = snapshot["base_date"]
    flows = flows_until(snapshot["cash_flows"], base_date)
    return {
        "total_commitment": snapshot["total_commitment"],
        "contributed": cumulative_amount(flows, CONTRIBUTION),
        "distributed": cumulative_amount(flows, DISTRIBUTION),
        "nav": snapshot["nav"],
        "irr": xirr(build_irr_flows(flows, base_date, snapshot["nav"])),
    }


def find_commitment(snapshot: dict, lp_name: str) -> int | None:
    for c in snapshot["commitments"]:
        if c["lp_name"] == lp_name:
            return c["commitment"]
    return None


def calculate_lp_metrics(snapshot: dict, lp_name: str) -> dict | None:
    """LP 한 곳의 지표. 그 LP가 스냅샷에 없으면 None."""
    commitment = find_commitment(snapshot, lp_name)
    if commitment is None:
        return None
    base_date = snapshot["base_date"]
    flows = flows_until(snapshot["cash_flows"], base_date, lp_name)
    share = lp_share(commitment, snapshot["total_commitment"])
    nav = lp_nav(snapshot["nav"], share)
    return {
        "lp_name": lp_name,
        "commitment": commitment,
        "share": share,
        "contributed": cumulative_amount(flows, CONTRIBUTION),
        "distributed": cumulative_amount(flows, DISTRIBUTION),
        "nav": nav,
        "irr": xirr(build_irr_flows(flows, base_date, nav)),
    }


def calculate_all_lp_metrics(snapshot: dict) -> list[dict]:
    return [calculate_lp_metrics(snapshot, c["lp_name"]) for c in snapshot["commitments"]]
