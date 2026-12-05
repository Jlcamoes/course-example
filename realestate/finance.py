"""Core financial math: loan payments, amortization, NPV and IRR."""

from __future__ import annotations

from dataclasses import dataclass


def monthly_payment(principal: float, annual_rate: float, years: int) -> float:
    """Fixed monthly payment for a fully amortizing loan.

    annual_rate is a decimal (0.065 for 6.5%).
    """
    if principal <= 0:
        return 0.0
    if years <= 0:
        raise ValueError("years must be positive")
    n = years * 12
    r = annual_rate / 12
    if r == 0:
        return principal / n
    return principal * r / (1 - (1 + r) ** -n)


@dataclass
class AmortizationRow:
    month: int
    payment: float
    interest: float
    principal: float
    balance: float


def amortization_schedule(principal: float, annual_rate: float, years: int) -> list[AmortizationRow]:
    """Month-by-month amortization schedule."""
    payment = monthly_payment(principal, annual_rate, years)
    r = annual_rate / 12
    balance = principal
    rows: list[AmortizationRow] = []
    for month in range(1, years * 12 + 1):
        interest = balance * r
        principal_paid = min(payment - interest, balance)
        balance -= principal_paid
        if abs(balance) < 1e-6:
            balance = 0.0
        rows.append(AmortizationRow(month, interest + principal_paid, interest, principal_paid, balance))
    return rows


def remaining_balance(principal: float, annual_rate: float, years: int, months_paid: int) -> float:
    """Loan balance after a number of monthly payments."""
    if principal <= 0:
        return 0.0
    n = years * 12
    months_paid = min(months_paid, n)
    r = annual_rate / 12
    if r == 0:
        return principal * (1 - months_paid / n)
    payment = monthly_payment(principal, annual_rate, years)
    growth = (1 + r) ** months_paid
    return max(principal * growth - payment * (growth - 1) / r, 0.0)


def npv(rate: float, cash_flows: list[float]) -> float:
    """Net present value; cash_flows[0] is at time zero."""
    return sum(cf / (1 + rate) ** t for t, cf in enumerate(cash_flows))


def irr(cash_flows: list[float], low: float = -0.99, high: float = 10.0, tol: float = 1e-7) -> float | None:
    """Internal rate of return by bisection. Returns None if no sign change exists."""
    if not any(cf < 0 for cf in cash_flows) or not any(cf > 0 for cf in cash_flows):
        return None
    f_low, f_high = npv(low, cash_flows), npv(high, cash_flows)
    if f_low * f_high > 0:
        return None
    for _ in range(300):
        mid = (low + high) / 2
        f_mid = npv(mid, cash_flows)
        if abs(f_mid) < tol or (high - low) / 2 < tol:
            return mid
        if f_low * f_mid < 0:
            high, f_high = mid, f_mid
        else:
            low, f_low = mid, f_mid
    return (low + high) / 2
