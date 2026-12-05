"""Rental property investment analysis."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict

from . import finance


@dataclass
class RentalProperty:
    purchase_price: float
    monthly_rent: float
    down_payment_pct: float = 0.20
    interest_rate: float = 0.065
    loan_years: int = 30
    closing_costs: float = 0.0
    rehab_costs: float = 0.0
    property_tax_annual: float = 0.0
    insurance_annual: float = 0.0
    hoa_monthly: float = 0.0
    other_monthly_income: float = 0.0
    vacancy_rate: float = 0.05
    maintenance_rate: float = 0.05      # share of gross rent
    capex_rate: float = 0.05            # share of gross rent
    management_rate: float = 0.08       # share of collected rent
    utilities_monthly: float = 0.0
    # Projection assumptions
    appreciation_rate: float = 0.03
    rent_growth_rate: float = 0.02
    expense_growth_rate: float = 0.02
    selling_cost_rate: float = 0.06
    hold_years: int = 10

    @property
    def loan_amount(self) -> float:
        return self.purchase_price * (1 - self.down_payment_pct)

    @property
    def cash_invested(self) -> float:
        return self.purchase_price * self.down_payment_pct + self.closing_costs + self.rehab_costs


@dataclass
class InvestmentMetrics:
    gross_annual_income: float
    effective_gross_income: float
    operating_expenses: float
    noi: float
    annual_debt_service: float
    monthly_mortgage: float
    annual_cash_flow: float
    monthly_cash_flow: float
    cash_invested: float
    cap_rate: float
    cash_on_cash: float
    dscr: float | None
    gross_rent_multiplier: float
    one_percent_rule: bool
    break_even_occupancy: float
    expense_breakdown: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _year_operating(p: RentalProperty, year: int) -> tuple[float, float, dict]:
    """Effective gross income, operating expenses and breakdown for a 1-based year."""
    rent_factor = (1 + p.rent_growth_rate) ** (year - 1)
    exp_factor = (1 + p.expense_growth_rate) ** (year - 1)
    gross_rent = p.monthly_rent * 12 * rent_factor
    other_income = p.other_monthly_income * 12 * rent_factor
    vacancy = gross_rent * p.vacancy_rate
    collected = gross_rent - vacancy
    egi = collected + other_income
    breakdown = {
        "property_tax": p.property_tax_annual * exp_factor,
        "insurance": p.insurance_annual * exp_factor,
        "hoa": p.hoa_monthly * 12 * exp_factor,
        "utilities": p.utilities_monthly * 12 * exp_factor,
        "maintenance": gross_rent * p.maintenance_rate,
        "capex": gross_rent * p.capex_rate,
        "management": collected * p.management_rate,
    }
    return egi, sum(breakdown.values()), breakdown


def analyze(p: RentalProperty) -> InvestmentMetrics:
    """First-year investment metrics."""
    gross = (p.monthly_rent + p.other_monthly_income) * 12
    egi, opex, breakdown = _year_operating(p, 1)
    noi = egi - opex
    mortgage = finance.monthly_payment(p.loan_amount, p.interest_rate, p.loan_years)
    debt_service = mortgage * 12
    cash_flow = noi - debt_service
    cash_invested = p.cash_invested
    return InvestmentMetrics(
        gross_annual_income=gross,
        effective_gross_income=egi,
        operating_expenses=opex,
        noi=noi,
        annual_debt_service=debt_service,
        monthly_mortgage=mortgage,
        annual_cash_flow=cash_flow,
        monthly_cash_flow=cash_flow / 12,
        cash_invested=cash_invested,
        cap_rate=noi / p.purchase_price if p.purchase_price else 0.0,
        cash_on_cash=cash_flow / cash_invested if cash_invested else 0.0,
        dscr=noi / debt_service if debt_service else None,
        gross_rent_multiplier=p.purchase_price / gross if gross else float("inf"),
        one_percent_rule=p.monthly_rent >= 0.01 * p.purchase_price,
        break_even_occupancy=(opex + debt_service) / gross if gross else float("inf"),
        expense_breakdown=breakdown,
    )


@dataclass
class ProjectionYear:
    year: int
    noi: float
    cash_flow: float
    property_value: float
    loan_balance: float
    equity: float


@dataclass
class Projection:
    years: list[ProjectionYear]
    sale_price: float
    sale_proceeds: float
    total_cash_flow: float
    total_profit: float
    equity_multiple: float
    irr: float | None


def project(p: RentalProperty) -> Projection:
    """Year-by-year projection over the hold period, with a sale at the end."""
    debt_service = finance.monthly_payment(p.loan_amount, p.interest_rate, p.loan_years) * 12
    years: list[ProjectionYear] = []
    flows = [-p.cash_invested]
    for y in range(1, p.hold_years + 1):
        egi, opex, _ = _year_operating(p, y)
        noi = egi - opex
        ds = debt_service if y <= p.loan_years else 0.0
        cf = noi - ds
        value = p.purchase_price * (1 + p.appreciation_rate) ** y
        balance = finance.remaining_balance(p.loan_amount, p.interest_rate, p.loan_years, y * 12)
        years.append(ProjectionYear(y, noi, cf, value, balance, value - balance))
        flows.append(cf)

    last = years[-1] if years else None
    sale_price = last.property_value if last else p.purchase_price
    balance = last.loan_balance if last else p.loan_amount
    proceeds = sale_price * (1 - p.selling_cost_rate) - balance
    if years:
        flows[-1] += proceeds
    total_cf = sum(y.cash_flow for y in years)
    total_profit = total_cf + proceeds - p.cash_invested
    multiple = (total_cf + proceeds) / p.cash_invested if p.cash_invested else float("inf")
    return Projection(years, sale_price, proceeds, total_cf, total_profit, multiple, finance.irr(flows))


def max_offer_price(p: RentalProperty, target_cash_on_cash: float, tol: float = 1.0) -> float | None:
    """Highest purchase price that still meets a target cash-on-cash return.

    Closing costs scale with price at their current ratio. Returns None if
    even a near-zero price cannot reach the target.
    """
    closing_ratio = p.closing_costs / p.purchase_price if p.purchase_price else 0.0

    def coc(price: float) -> float:
        q = RentalProperty(**{**asdict(p), "purchase_price": price, "closing_costs": price * closing_ratio})
        return analyze(q).cash_on_cash

    low, high = 1.0, max(p.purchase_price, p.monthly_rent * 12) * 5
    if coc(low) < target_cash_on_cash:
        return None
    if coc(high) >= target_cash_on_cash:
        return high
    while high - low > tol:
        mid = (low + high) / 2
        if coc(mid) >= target_cash_on_cash:
            low = mid
        else:
            high = mid
    return low
