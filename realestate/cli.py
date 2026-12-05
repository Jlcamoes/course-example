"""Command-line interface: python -m realestate <command> ..."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, fields

from . import comps, finance, investment


def money(x: float) -> str:
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.2f}%"


def rate(value: str) -> float:
    """Accept 6.5, 6.5% or 0.065 and return a decimal."""
    v = float(value.strip().rstrip("%"))
    return v / 100 if v >= 1 or value.strip().endswith("%") else v


def _table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    fmt = "  ".join(f"{{:>{w}}}" for w in widths)
    lines = [fmt.format(*headers), "  ".join("-" * w for w in widths)]
    lines += [fmt.format(*r) for r in rows]
    return "\n".join(lines)


# ---------------------------------------------------------------- mortgage

def cmd_mortgage(args: argparse.Namespace) -> int:
    loan = args.price * (1 - args.down) if args.price else args.loan
    if loan is None:
        print("error: give --loan or --price", file=sys.stderr)
        return 2
    pay = finance.monthly_payment(loan, args.rate, args.years)
    sched = finance.amortization_schedule(loan, args.rate, args.years)
    total_interest = sum(r.interest for r in sched)
    if args.json:
        print(json.dumps({"loan": loan, "monthly_payment": pay, "total_interest": total_interest,
                          "schedule": [asdict(r) for r in sched] if args.schedule else None}, indent=2))
        return 0
    print(f"Loan amount      {money(loan)}")
    print(f"Rate / term      {pct(args.rate)} / {args.years} years")
    print(f"Monthly payment  ${pay:,.2f}")
    print(f"Total interest   {money(total_interest)}")
    print(f"Total paid       {money(loan + total_interest)}")
    if args.schedule:
        print("\nYearly summary")
        rows = []
        for y in range(args.years):
            yr = sched[y * 12:(y + 1) * 12]
            rows.append([str(y + 1), money(sum(r.interest for r in yr)),
                         money(sum(r.principal for r in yr)), money(yr[-1].balance)])
        print(_table(["Year", "Interest", "Principal", "Balance"], rows))
    return 0


# ---------------------------------------------------------------- invest

INVEST_FIELDS = {f.name for f in fields(investment.RentalProperty)}
RATE_FIELDS = {"down_payment_pct", "interest_rate", "vacancy_rate", "maintenance_rate", "capex_rate",
               "management_rate", "appreciation_rate", "rent_growth_rate", "expense_growth_rate",
               "selling_cost_rate"}


def _load_property(args: argparse.Namespace) -> investment.RentalProperty:
    data: dict = {}
    if args.config:
        with open(args.config, encoding="utf-8") as fh:
            data.update(json.load(fh))
        unknown = set(data) - INVEST_FIELDS
        if unknown:
            raise ValueError(f"unknown field(s) in config: {', '.join(sorted(unknown))}")
    for name in INVEST_FIELDS:
        val = getattr(args, name, None)
        if val is not None:
            data[name] = val
    for name in ("purchase_price", "monthly_rent"):
        if name not in data:
            raise ValueError(f"--{name.replace('_', '-')} is required (or set it in --config)")
    return investment.RentalProperty(**data)


def cmd_invest(args: argparse.Namespace) -> int:
    p = _load_property(args)
    m = investment.analyze(p)
    proj = investment.project(p)
    offer = investment.max_offer_price(p, args.target_coc) if args.target_coc is not None else None

    if args.json:
        out = {"inputs": asdict(p), "metrics": m.to_dict(),
               "projection": asdict(proj)}
        if args.target_coc is not None:
            out["max_offer_price"] = offer
        print(json.dumps(out, indent=2))
        return 0

    print("== Purchase ==")
    print(f"Price            {money(p.purchase_price)}")
    print(f"Loan             {money(p.loan_amount)} at {pct(p.interest_rate)} for {p.loan_years}y")
    print(f"Cash invested    {money(m.cash_invested)}")
    print("\n== Year 1 operations ==")
    print(f"Gross income     {money(m.gross_annual_income)}")
    print(f"Effective income {money(m.effective_gross_income)}  (after {pct(p.vacancy_rate)} vacancy)")
    print(f"Operating exp.   {money(m.operating_expenses)}")
    for k, v in m.expense_breakdown.items():
        if v:
            print(f"  {k:<14} {money(v)}")
    print(f"NOI              {money(m.noi)}")
    print(f"Debt service     {money(m.annual_debt_service)}  ({money(m.monthly_mortgage)}/mo)")
    print(f"Cash flow        {money(m.annual_cash_flow)}  ({money(m.monthly_cash_flow)}/mo)")
    print("\n== Returns ==")
    print(f"Cap rate         {pct(m.cap_rate)}")
    print(f"Cash-on-cash     {pct(m.cash_on_cash)}")
    print(f"DSCR             {'n/a' if m.dscr is None else f'{m.dscr:.2f}'}")
    print(f"GRM              {m.gross_rent_multiplier:.1f}")
    print(f"Break-even occ.  {pct(m.break_even_occupancy)}")
    print(f"1% rule          {'pass' if m.one_percent_rule else 'fail'}")
    print(f"\n== {p.hold_years}-year projection "
          f"(appreciation {pct(p.appreciation_rate)}, rent growth {pct(p.rent_growth_rate)}) ==")
    rows = [[str(y.year), money(y.noi), money(y.cash_flow), money(y.property_value),
             money(y.loan_balance), money(y.equity)] for y in proj.years]
    print(_table(["Year", "NOI", "Cash flow", "Value", "Loan", "Equity"], rows))
    print(f"\nSale price       {money(proj.sale_price)}")
    print(f"Net sale proceeds {money(proj.sale_proceeds)}  (after {pct(p.selling_cost_rate)} selling costs and payoff)")
    print(f"Total cash flow  {money(proj.total_cash_flow)}")
    print(f"Total profit     {money(proj.total_profit)}")
    print(f"Equity multiple  {proj.equity_multiple:.2f}x")
    print(f"IRR              {pct(proj.irr)}")
    if args.target_coc is not None:
        print(f"\nMax offer for {pct(args.target_coc)} cash-on-cash: "
              f"{'not reachable' if offer is None else money(offer)}")
    print("\n" + verdict(m, proj))
    return 0


def verdict(m: investment.InvestmentMetrics, proj: investment.Projection) -> str:
    flags = []
    if m.annual_cash_flow < 0:
        flags.append("negative cash flow")
    if m.dscr is not None and m.dscr < 1.25:
        flags.append(f"DSCR {m.dscr:.2f} below typical lender minimum 1.25")
    if m.break_even_occupancy > 0.85:
        flags.append(f"break-even occupancy {pct(m.break_even_occupancy)} leaves little margin")
    if m.cap_rate < 0.05:
        flags.append(f"cap rate {pct(m.cap_rate)} is low")
    if not flags:
        return "Verdict: no red flags on the standard screens."
    return "Watch out: " + "; ".join(flags) + "."


def _add_invest_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", help="JSON file with property fields (CLI flags override it)")
    p.add_argument("--price", dest="purchase_price", type=float)
    p.add_argument("--rent", dest="monthly_rent", type=float, help="monthly rent")
    p.add_argument("--down", dest="down_payment_pct", type=rate, help="down payment, e.g. 20 or 0.2")
    p.add_argument("--rate", dest="interest_rate", type=rate, help="interest rate, e.g. 6.5")
    p.add_argument("--years", dest="loan_years", type=int)
    p.add_argument("--closing", dest="closing_costs", type=float)
    p.add_argument("--rehab", dest="rehab_costs", type=float)
    p.add_argument("--tax", dest="property_tax_annual", type=float, help="annual property tax")
    p.add_argument("--insurance", dest="insurance_annual", type=float, help="annual insurance")
    p.add_argument("--hoa", dest="hoa_monthly", type=float, help="monthly HOA")
    p.add_argument("--utilities", dest="utilities_monthly", type=float)
    p.add_argument("--other-income", dest="other_monthly_income", type=float)
    p.add_argument("--vacancy", dest="vacancy_rate", type=rate)
    p.add_argument("--maintenance", dest="maintenance_rate", type=rate)
    p.add_argument("--capex", dest="capex_rate", type=rate)
    p.add_argument("--management", dest="management_rate", type=rate)
    p.add_argument("--appreciation", dest="appreciation_rate", type=rate)
    p.add_argument("--rent-growth", dest="rent_growth_rate", type=rate)
    p.add_argument("--expense-growth", dest="expense_growth_rate", type=rate)
    p.add_argument("--selling-costs", dest="selling_cost_rate", type=rate)
    p.add_argument("--hold", dest="hold_years", type=int, help="years to hold before selling")
    p.add_argument("--target-coc", type=rate, help="solve for max offer price at this cash-on-cash")
    p.add_argument("--json", action="store_true")


# ---------------------------------------------------------------- comps

def cmd_comps(args: argparse.Namespace) -> int:
    listings, warnings = comps.load_listings(args.csv)
    if args.neighborhood and not args.sqft:
        listings = [l for l in listings if l.neighborhood.lower() == args.neighborhood.lower()]
    if not listings:
        print("error: no valid listings", file=sys.stderr)
        return 1
    summary = comps.summarize(listings)
    groups = comps.by_neighborhood(listings)
    outliers = comps.find_outliers(listings)
    valuation = None
    if args.sqft:
        subject = comps.Subject(args.sqft, args.neighborhood or "", args.beds, args.baths,
                                args.year_built, args.asking)
        valuation = comps.estimate_value(subject, listings, top_n=args.top)

    if args.json:
        out = {
            "summary": asdict(summary),
            "neighborhoods": {k: asdict(v) for k, v in groups.items()},
            "outliers": [{"listing": asdict(l), "side": s, "price_per_sqft": l.price_per_sqft} for l, s in outliers],
            "warnings": warnings,
        }
        if valuation:
            out["valuation"] = {
                "estimate": valuation.estimate, "low": valuation.low, "high": valuation.high,
                "asking_vs_estimate": valuation.asking_vs_estimate,
                "comps": [{"listing": asdict(c.listing), "similarity": c.similarity,
                           "adjusted_price": c.adjusted_price} for c in valuation.comps],
            }
        print(json.dumps(out, indent=2))
        return 0

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    s = summary
    print(f"== Market summary ({s.count} listings) ==")
    print(f"Median price     {money(s.median_price)}  (range {money(s.min_price)} - {money(s.max_price)})")
    print(f"Mean price       {money(s.mean_price)}")
    print(f"Median $/sqft    ${s.median_ppsf:,.0f}  (mean ${s.mean_ppsf:,.0f}, sd ${s.stdev_ppsf:,.0f})")
    print(f"Median size      {s.median_sqft:,.0f} sqft")
    if s.median_gross_yield is not None:
        print(f"Median gross yield {pct(s.median_gross_yield)}")
    if len(groups) > 1:
        print("\n== By neighborhood ==")
        rows = [[name, str(g.count), money(g.median_price), f"${g.median_ppsf:,.0f}",
                 pct(g.median_gross_yield)] for name, g in groups.items()]
        print(_table(["Neighborhood", "N", "Median price", "Median $/sqft", "Gross yield"], rows))
    if outliers:
        print("\n== Price-per-sqft outliers ==")
        for l, side in outliers:
            print(f"  {side:>4}  {l.id or l.address or '?'}  {money(l.price)}  ${l.price_per_sqft:,.0f}/sqft")
    if valuation:
        v = valuation
        print(f"\n== Valuation for {args.sqft:,.0f} sqft subject ==")
        rows = [[c.listing.id or c.listing.address, c.listing.neighborhood, f"{c.listing.sqft:,.0f}",
                 money(c.listing.price), f"${c.listing.price_per_sqft:,.0f}", f"{c.similarity:.2f}",
                 money(c.adjusted_price)] for c in v.comps]
        print(_table(["Comp", "Neighborhood", "Sqft", "Price", "$/sqft", "Match", "Adj. value"], rows))
        print(f"\nEstimated value  {money(v.estimate)}  (likely range {money(v.low)} - {money(v.high)})")
        if v.asking_vs_estimate is not None:
            word = "above" if v.asking_vs_estimate > 0 else "below"
            print(f"Asking {money(args.asking)} is {pct(abs(v.asking_vs_estimate))} {word} the estimate")
    return 0


# ---------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="realestate", description="Real estate analysis tool")
    sub = parser.add_subparsers(dest="command", required=True)

    m = sub.add_parser("mortgage", help="loan payment and amortization")
    m.add_argument("--loan", type=float, help="loan amount")
    m.add_argument("--price", type=float, help="purchase price (loan = price minus down payment)")
    m.add_argument("--down", type=rate, default=0.20)
    m.add_argument("--rate", type=rate, required=True)
    m.add_argument("--years", type=int, default=30)
    m.add_argument("--schedule", action="store_true", help="print yearly amortization")
    m.add_argument("--json", action="store_true")
    m.set_defaults(func=cmd_mortgage)

    i = sub.add_parser("invest", help="rental property cash flow, returns and projection")
    _add_invest_args(i)
    i.set_defaults(func=cmd_invest)

    c = sub.add_parser("comps", help="market stats, outliers and valuation from a CSV")
    c.add_argument("csv", help="CSV with at least price and sqft columns")
    c.add_argument("--sqft", type=float, help="subject property size: enables valuation")
    c.add_argument("--neighborhood", help="subject neighborhood (or filter, without --sqft)")
    c.add_argument("--beds", type=float)
    c.add_argument("--baths", type=float)
    c.add_argument("--year-built", type=float)
    c.add_argument("--asking", type=float, help="asking price to compare with the estimate")
    c.add_argument("--top", type=int, default=5, help="number of comps to use")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_comps)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
