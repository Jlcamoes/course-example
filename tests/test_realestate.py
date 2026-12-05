import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from realestate import cli, comps, finance, investment

DATA = Path(__file__).resolve().parent.parent / "data"


class FinanceTests(unittest.TestCase):
    def test_monthly_payment_known_value(self):
        self.assertAlmostEqual(finance.monthly_payment(320_000, 0.065, 30), 2022.62, places=2)

    def test_zero_rate(self):
        self.assertAlmostEqual(finance.monthly_payment(120_000, 0.0, 10), 1000.0)

    def test_schedule_pays_off(self):
        sched = finance.amortization_schedule(200_000, 0.05, 15)
        self.assertEqual(len(sched), 180)
        self.assertAlmostEqual(sched[-1].balance, 0.0, places=4)
        self.assertAlmostEqual(sum(r.principal for r in sched), 200_000, places=2)

    def test_remaining_balance_matches_schedule(self):
        sched = finance.amortization_schedule(250_000, 0.07, 30)
        self.assertAlmostEqual(finance.remaining_balance(250_000, 0.07, 30, 60), sched[59].balance, places=4)

    def test_irr(self):
        self.assertAlmostEqual(finance.irr([-100, 110]), 0.10, places=6)
        self.assertAlmostEqual(finance.irr([-1000, 300, 400, 500]), 0.0889633947, places=5)
        self.assertIsNone(finance.irr([100, 200]))


class InvestmentTests(unittest.TestCase):
    def setUp(self):
        self.p = investment.RentalProperty(
            purchase_price=200_000, monthly_rent=2_000, down_payment_pct=0.25, interest_rate=0.06,
            closing_costs=5_000, property_tax_annual=2_400, insurance_annual=1_200,
            vacancy_rate=0.05, maintenance_rate=0.05, capex_rate=0.05, management_rate=0.10,
        )

    def test_first_year_metrics(self):
        m = investment.analyze(self.p)
        gross = 24_000
        egi = gross * 0.95
        opex = 2_400 + 1_200 + gross * 0.05 * 2 + egi * 0.10
        self.assertAlmostEqual(m.effective_gross_income, egi)
        self.assertAlmostEqual(m.operating_expenses, opex)
        self.assertAlmostEqual(m.noi, egi - opex)
        self.assertAlmostEqual(m.cap_rate, (egi - opex) / 200_000)
        self.assertAlmostEqual(m.cash_invested, 55_000)
        debt = finance.monthly_payment(150_000, 0.06, 30) * 12
        self.assertAlmostEqual(m.annual_cash_flow, egi - opex - debt)
        self.assertAlmostEqual(m.cash_on_cash, (egi - opex - debt) / 55_000)
        self.assertTrue(m.one_percent_rule)

    def test_projection(self):
        proj = investment.project(self.p)
        self.assertEqual(len(proj.years), 10)
        self.assertAlmostEqual(proj.sale_price, 200_000 * 1.03 ** 10)
        self.assertGreater(proj.years[-1].equity, proj.years[0].equity)
        self.assertIsNotNone(proj.irr)
        self.assertAlmostEqual(proj.total_profit,
                               proj.total_cash_flow + proj.sale_proceeds - self.p.cash_invested)

    def test_all_cash_has_no_dscr(self):
        p = investment.RentalProperty(purchase_price=100_000, monthly_rent=1_000, down_payment_pct=1.0)
        self.assertIsNone(investment.analyze(p).dscr)

    def test_max_offer_hits_target(self):
        price = investment.max_offer_price(self.p, 0.08)
        self.assertIsNotNone(price)
        ratio = self.p.closing_costs / self.p.purchase_price
        at = investment.RentalProperty(**{**self.p.__dict__, "purchase_price": price,
                                          "closing_costs": price * ratio})
        self.assertAlmostEqual(investment.analyze(at).cash_on_cash, 0.08, places=3)


class CompsTests(unittest.TestCase):
    def setUp(self):
        self.listings, self.warnings = comps.load_listings(DATA / "sample_listings.csv")

    def test_load_skips_bad_rows(self):
        self.assertEqual(len(self.listings), 15)
        self.assertEqual(len(self.warnings), 1)

    def test_missing_column(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
            fh.write("price,beds\n100,2\n")
        with self.assertRaises(ValueError):
            comps.load_listings(fh.name)

    def test_currency_formatting_parsed(self):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as fh:
            fh.write('Price,SqFt\n"$250,000","1,250"\n')
        listings, _ = comps.load_listings(fh.name)
        self.assertEqual(listings[0].price_per_sqft, 200)

    def test_outliers(self):
        ids = {l.id: side for l, side in comps.find_outliers(self.listings)}
        self.assertEqual(ids, {"B5": "high", "C5": "low"})

    def test_neighborhood_groups(self):
        groups = comps.by_neighborhood(self.listings)
        self.assertEqual(set(groups), {"Riverside", "Hilltop", "Downtown"})
        self.assertEqual(groups["Riverside"].count, 5)

    def test_valuation_prefers_same_neighborhood(self):
        subject = comps.Subject(sqft=1500, neighborhood="Riverside", beds=3, baths=2, year_built=1990,
                                asking_price=345_000)
        v = comps.estimate_value(subject, self.listings)
        self.assertTrue(all(c.listing.neighborhood == "Riverside" for c in v.comps))
        self.assertLessEqual(v.low, v.estimate)
        self.assertLessEqual(v.estimate, v.high)
        self.assertTrue(300_000 < v.estimate < 360_000)
        self.assertGreater(v.asking_vs_estimate, 0)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()

    def test_rate_parser(self):
        self.assertAlmostEqual(cli.rate("6.5"), 0.065)
        self.assertAlmostEqual(cli.rate("0.065"), 0.065)
        self.assertAlmostEqual(cli.rate("20%"), 0.20)

    def test_invest_json(self):
        code, out = self.run_cli("invest", "--config", str(DATA / "sample_property.json"),
                                 "--rent", "2600", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["inputs"]["monthly_rent"], 2600)
        self.assertIn("cap_rate", data["metrics"])

    def test_invest_requires_price(self):
        code, _ = self.run_cli("invest", "--rent", "2000")
        self.assertEqual(code, 2)

    def test_comps_and_mortgage_text(self):
        code, out = self.run_cli("comps", str(DATA / "sample_listings.csv"), "--sqft", "1500")
        self.assertEqual(code, 0)
        self.assertIn("Estimated value", out)
        code, out = self.run_cli("mortgage", "--loan", "320000", "--rate", "6.5")
        self.assertIn("$2,022.62", out)


if __name__ == "__main__":
    unittest.main()
