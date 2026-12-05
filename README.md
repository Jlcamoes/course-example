# Sample Course Template

## Real estate analysis tool

A command-line tool for analyzing residential real estate. It is pure Python
(3.10+) and needs no third-party packages.

```
python3 -m realestate <command> [options]
```

Rates and percentages can be given as `6.5`, `6.5%` or `0.065`. Every command
accepts `--json` for machine-readable output.

### `mortgage`: loan payments

```
python3 -m realestate mortgage --price 400000 --down 20 --rate 6.5 --years 30 --schedule
```

Prints the monthly payment, total interest and, with `--schedule`, a
year-by-year amortization table.

### `invest`: rental property analysis

```
python3 -m realestate invest --config data/sample_property.json --target-coc 8
python3 -m realestate invest --price 325000 --rent 2400 --down 25 --rate 6.75 --tax 3900 --insurance 1500
```

Reports:

- **Year-one operations:** effective income after vacancy, itemized operating
  expenses, NOI, debt service and cash flow.
- **Returns:** cap rate, cash-on-cash, DSCR, gross rent multiplier,
  break-even occupancy and the 1% rule.
- **Hold-period projection:** value, loan balance, equity and cash flow per
  year, then a sale at the end with net proceeds, total profit, equity
  multiple and IRR.
- **Max offer** (`--target-coc`): the highest price that still meets a target
  cash-on-cash return.
- **Red-flag screen:** negative cash flow, DSCR under 1.25, high break-even
  occupancy or a low cap rate.

A JSON config can hold any field of `RentalProperty` (see
`realestate/investment.py`); flags on the command line override it.
Defaults: 20% down, 6.5% over 30 years, 5% vacancy, 5% maintenance, 5% capex,
8% management, 3% appreciation, 2% rent and expense growth, 6% selling costs
and a 10-year hold.

### `comps`: comparable sales

```
python3 -m realestate comps data/sample_listings.csv
python3 -m realestate comps data/sample_listings.csv --sqft 1500 --neighborhood Riverside \
    --beds 3 --baths 2 --year-built 1990 --asking 345000
```

The CSV needs `price` and `sqft` columns. It can also have `id`, `address`,
`neighborhood`, `beds`, `baths`, `year_built`, `lot_sqft`, `monthly_rent` and
`sold_date`. Headers are case-insensitive, `$` and `,` in numbers are
ignored, and rows without a usable price or size are skipped with a warning.

Reports:

- Market summary: price, price per sqft and gross rental yield.
- A breakdown by neighborhood.
- Price-per-sqft outliers (Tukey IQR fences).
- With `--sqft`: a valuation of the subject property. It scores each comp on
  size, neighborhood, beds, baths and age, applies the top comps' price per
  sqft to the subject's size, and returns a similarity-weighted estimate with
  a likely range. Outliers are left out. With `--asking`, it compares the
  asking price to the estimate.

Without `--sqft`, `--neighborhood` filters the listings instead.

### Tests

```
python3 -m unittest discover -s tests
```

### Layout

| Path | Contents |
| --- | --- |
| `realestate/finance.py` | payments, amortization, remaining balance, NPV, IRR |
| `realestate/investment.py` | `RentalProperty`, `analyze`, `project`, `max_offer_price` |
| `realestate/comps.py` | CSV loading, summaries, outliers, `estimate_value` |
| `realestate/cli.py` | the command-line interface |
| `data/` | sample listings CSV and sample property config |
