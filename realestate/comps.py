"""Comparable sales analysis from a CSV of listings or sales.

Required columns: price, sqft. Optional: id, address, neighborhood, beds,
baths, year_built, lot_sqft, sold_date, monthly_rent.
"""

from __future__ import annotations

import csv
import statistics
from dataclasses import dataclass, field
from pathlib import Path

NUMERIC = ("price", "sqft", "beds", "baths", "year_built", "lot_sqft", "monthly_rent")


@dataclass
class Listing:
    price: float
    sqft: float
    id: str = ""
    address: str = ""
    neighborhood: str = ""
    beds: float | None = None
    baths: float | None = None
    year_built: float | None = None
    lot_sqft: float | None = None
    monthly_rent: float | None = None
    sold_date: str = ""

    @property
    def price_per_sqft(self) -> float:
        return self.price / self.sqft

    @property
    def gross_yield(self) -> float | None:
        return self.monthly_rent * 12 / self.price if self.monthly_rent else None


def _num(value: str | None) -> float | None:
    if value is None:
        return None
    cleaned = value.strip().replace(",", "").replace("$", "")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def load_listings(path: str | Path) -> tuple[list[Listing], list[str]]:
    """Load listings; returns (valid listings, warnings for skipped rows)."""
    listings: list[Listing] = []
    warnings: list[str] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            return listings, ["file is empty"]
        fields = {f.strip().lower(): f for f in reader.fieldnames}
        missing = {"price", "sqft"} - fields.keys()
        if missing:
            raise ValueError(f"CSV missing required column(s): {', '.join(sorted(missing))}")
        for line_no, raw in enumerate(reader, start=2):
            row = {k: raw.get(orig) for k, orig in fields.items()}
            price, sqft = _num(row.get("price")), _num(row.get("sqft"))
            if not price or not sqft or price <= 0 or sqft <= 0:
                warnings.append(f"line {line_no}: skipped (missing or invalid price/sqft)")
                continue
            listings.append(Listing(
                price=price,
                sqft=sqft,
                id=(row.get("id") or "").strip(),
                address=(row.get("address") or "").strip(),
                neighborhood=(row.get("neighborhood") or "").strip(),
                beds=_num(row.get("beds")),
                baths=_num(row.get("baths")),
                year_built=_num(row.get("year_built")),
                lot_sqft=_num(row.get("lot_sqft")),
                monthly_rent=_num(row.get("monthly_rent")),
                sold_date=(row.get("sold_date") or "").strip(),
            ))
    return listings, warnings


@dataclass
class Summary:
    count: int
    median_price: float
    mean_price: float
    min_price: float
    max_price: float
    median_ppsf: float
    mean_ppsf: float
    stdev_ppsf: float
    median_sqft: float
    median_gross_yield: float | None


def summarize(listings: list[Listing]) -> Summary:
    if not listings:
        raise ValueError("no listings to summarize")
    prices = [l.price for l in listings]
    ppsf = [l.price_per_sqft for l in listings]
    yields = [l.gross_yield for l in listings if l.gross_yield is not None]
    return Summary(
        count=len(listings),
        median_price=statistics.median(prices),
        mean_price=statistics.fmean(prices),
        min_price=min(prices),
        max_price=max(prices),
        median_ppsf=statistics.median(ppsf),
        mean_ppsf=statistics.fmean(ppsf),
        stdev_ppsf=statistics.stdev(ppsf) if len(ppsf) > 1 else 0.0,
        median_sqft=statistics.median(l.sqft for l in listings),
        median_gross_yield=statistics.median(yields) if yields else None,
    )


def by_neighborhood(listings: list[Listing]) -> dict[str, Summary]:
    groups: dict[str, list[Listing]] = {}
    for l in listings:
        groups.setdefault(l.neighborhood or "(none)", []).append(l)
    return {name: summarize(items) for name, items in sorted(groups.items())}


def _quartiles(values: list[float]) -> tuple[float, float]:
    if len(values) < 4:
        s = sorted(values)
        return s[0], s[-1]
    q = statistics.quantiles(values, n=4, method="inclusive")
    return q[0], q[2]


def find_outliers(listings: list[Listing], k: float = 1.5) -> list[tuple[Listing, str]]:
    """Listings whose price per sqft falls outside the Tukey fences (IQR * k)."""
    if len(listings) < 4:
        return []
    q1, q3 = _quartiles([l.price_per_sqft for l in listings])
    iqr = q3 - q1
    lo, hi = q1 - k * iqr, q3 + k * iqr
    out = []
    for l in listings:
        if l.price_per_sqft < lo:
            out.append((l, "low"))
        elif l.price_per_sqft > hi:
            out.append((l, "high"))
    return out


@dataclass
class Subject:
    sqft: float
    neighborhood: str = ""
    beds: float | None = None
    baths: float | None = None
    year_built: float | None = None
    asking_price: float | None = None


@dataclass
class ScoredComp:
    listing: Listing
    similarity: float
    adjusted_price: float


@dataclass
class Valuation:
    estimate: float
    low: float
    high: float
    comps: list[ScoredComp] = field(default_factory=list)
    asking_vs_estimate: float | None = None


def _similarity(subject: Subject, comp: Listing) -> float:
    """Score 0..1 combining size, beds, baths, age and neighborhood."""
    parts: list[tuple[float, float]] = []  # (weight, score)
    parts.append((3.0, max(0.0, 1 - abs(comp.sqft - subject.sqft) / subject.sqft)))
    if subject.beds is not None and comp.beds is not None:
        parts.append((1.0, max(0.0, 1 - abs(comp.beds - subject.beds) / 3)))
    if subject.baths is not None and comp.baths is not None:
        parts.append((1.0, max(0.0, 1 - abs(comp.baths - subject.baths) / 2)))
    if subject.year_built is not None and comp.year_built is not None:
        parts.append((1.0, max(0.0, 1 - abs(comp.year_built - subject.year_built) / 50)))
    if subject.neighborhood:
        same = comp.neighborhood.lower() == subject.neighborhood.lower()
        parts.append((2.0, 1.0 if same else 0.0))
    total = sum(w for w, _ in parts)
    return sum(w * s for w, s in parts) / total


def estimate_value(subject: Subject, listings: list[Listing], top_n: int = 5,
                   exclude_outliers: bool = True) -> Valuation:
    """Estimate a subject property's value from its most similar comps.

    Each comp's price per sqft is applied to the subject's size, then
    combined as a similarity-weighted average. The range spans the
    weighted 25th to 75th percentile of the adjusted prices.
    """
    pool = listings
    if exclude_outliers:
        flagged = {id(l) for l, _ in find_outliers(listings)}
        pool = [l for l in listings if id(l) not in flagged]
    if not pool:
        raise ValueError("no comparable listings available")
    scored = sorted(
        (ScoredComp(l, _similarity(subject, l), l.price_per_sqft * subject.sqft) for l in pool),
        key=lambda c: c.similarity,
        reverse=True,
    )[:top_n]
    weights = [max(c.similarity, 1e-6) for c in scored]
    estimate = sum(w * c.adjusted_price for w, c in zip(weights, scored)) / sum(weights)
    low, high = _weighted_range(scored, weights)
    gap = None
    if subject.asking_price:
        gap = (subject.asking_price - estimate) / estimate
    return Valuation(estimate, low, high, scored, gap)


def _weighted_range(scored: list[ScoredComp], weights: list[float]) -> tuple[float, float]:
    pairs = sorted(zip((c.adjusted_price for c in scored), weights))
    total = sum(weights)

    def pct(p: float) -> float:
        acc = 0.0
        for value, w in pairs:
            acc += w
            if acc / total >= p:
                return value
        return pairs[-1][0]

    return pct(0.25), pct(0.75)
