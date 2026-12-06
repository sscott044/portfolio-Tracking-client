"""Seeking Alpha CSV export: Symbol, Quantity, Cost (per share), Date."""

import csv
import io
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import app as app_module
import database


class SeekingAlphaExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        conn = self._get_connection()
        database.ensure_tables_exist(conn)
        conn.execute("DELETE FROM profiles")
        for pid, name in ((1, "Owner"), (2, "Broker A"), (3, "Broker B")):
            conn.execute("INSERT INTO profiles (id, name, display_order) VALUES (?, ?, ?)", (pid, name, pid))
        conn.execute("INSERT INTO aggregates (id, name) VALUES (9, 'All accounts')")
        conn.executemany(
            "INSERT INTO aggregate_config (aggregate_id, member_profile_id) VALUES (9, ?)", [(2,), (3,)],
        )
        conn.executemany(
            "INSERT INTO categories (id, name, profile_id, sort_order) VALUES (?, ?, ?, ?)",
            [(10, "Income", 2, 0), (11, "Growth", 2, 1), (20, "Income", 3, 0)],
        )
        conn.executemany(
            "INSERT INTO subcategories (id, category_id, name, profile_id) VALUES (?, ?, ?, ?)",
            [(100, 10, "Covered calls", 2), (200, 20, "Covered calls", 3), (201, 20, "BDCs", 3)],
        )
        # ticker, account, shares, total cost, purchase date
        for ticker, pid, qty, cost, date in (
            ("AAA", 2, 80, 4000, "2025-03-01"),
            ("AAA", 3, 20, 1100, "2024-06-15"),
            ("BBB", 2, 10, 960, "2025-01-02"),
            ("CCC", 3, 50, 1000, None),
            ("FUNDX", 2, 12.5, 250, "2023-02-08"),
            ("NOCOST", 2, 5, None, None),
            ("ZERO", 2, 0, 100, None),
            ("ABCXX", 3, 1000, 1000, None),
        ):
            conn.execute(
                "INSERT INTO all_account_info (ticker, profile_id, description, quantity, purchase_value, "
                "purchase_date) VALUES (?, ?, ?, ?, ?, ?)",
                (ticker, pid, f"{ticker} fund", qty, cost, date),
            )
        conn.executemany(
            "INSERT INTO fund_holdings_meta (fund_ticker, security_type) VALUES (?, ?)",
            [("AAA", "ETF"), ("BBB", "EQUITY"), ("CCC", "CEF"), ("FUNDX", "MUTUALFUND"),
             ("ABCXX", "MONEYMARKET")],
        )
        conn.executemany(
            "INSERT INTO ticker_categories (ticker, category_id, subcategory_id, profile_id) VALUES (?, ?, ?, ?)",
            [
                ("AAA", 10, 100, 2), ("BBB", 11, None, 2), ("FUNDX", 11, None, 2),
                ("AAA", 20, 200, 3), ("CCC", 20, 201, 3),
            ],
        )
        conn.commit()
        conn.close()

        self._saved = (app_module.get_connection, app_module.app.testing,
                       getattr(app_module.app, "_db_initialized", False))
        app_module.get_connection = self._get_connection
        app_module.app.testing = True
        app_module.app._db_initialized = True
        self.client = app_module.app.test_client()

    def tearDown(self):
        (app_module.get_connection, app_module.app.testing, app_module.app._db_initialized) = self._saved
        Path(self.db_path).unlink(missing_ok=True)

    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _csv(self, query):
        res = self.client.get(f"/api/export/seeking-alpha/csv?{query}")
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True)[:500])
        self.assertEqual(res.mimetype, "text/csv")
        text = res.get_data(as_text=True)
        return text, list(csv.reader(io.StringIO(text))), res

    def _rows(self, query):
        _text, table, _res = self._csv(query)
        return {row[0]: row for row in table[1:]}

    def _preview(self, query):
        res = self.client.get(f"/api/export/seeking-alpha?{query}")
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True)[:500])
        return res.get_json()

    def test_csv_has_seeking_alphas_header_and_per_share_cost(self):
        text, table, res = self._csv("profile_id=2")
        self.assertEqual(table[0], ["Symbol", "Quantity", "Cost", "Date"])
        self.assertNotIn("\r", text)
        self.assertIn("seeking_alpha_Broker_A.csv", res.headers["Content-Disposition"])
        rows = {row[0]: row for row in table[1:]}
        self.assertEqual(rows["BBB"], ["BBB", "10", "96", "2025-01-02"])
        self.assertEqual(rows["FUNDX"], ["FUNDX", "12.5", "20", "2023-02-08"])

    def test_zero_quantity_is_skipped_and_missing_cost_is_blank(self):
        rows = self._rows("profile_id=2")
        self.assertNotIn("ZERO", rows)
        self.assertEqual(rows["NOCOST"], ["NOCOST", "5", "", ""])
        self.assertEqual(self._preview("profile_id=2")["missing_cost"], 1)

    def test_single_account_reads_only_that_account(self):
        self.assertEqual(set(self._rows("profile_id=3")), {"AAA", "CCC", "ABCXX"})
        self.assertEqual(self._rows("profile_id=3")["AAA"], ["AAA", "20", "55", "2024-06-15"])

    def test_aggregate_merges_a_ticker_into_one_cost_weighted_row(self):
        rows = self._rows("aggregate_id=9")
        self.assertEqual(set(rows), {"AAA", "BBB", "CCC", "FUNDX", "NOCOST", "ABCXX"})
        # 100 shares for 5100: 51.00, not the 52.50 average of 50 and 55.
        self.assertEqual(rows["AAA"], ["AAA", "100", "51", "2024-06-15"])
        preview = {r["symbol"]: r for r in self._preview("aggregate_id=9")["rows"]}
        self.assertEqual(preview["AAA"]["accounts"], 2)

    def test_aggregate_cost_ignores_accounts_with_no_cost(self):
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value) VALUES ('BBB', 3, 30, NULL)"
        )
        conn.commit()
        conn.close()
        # 40 shares held; the cost per share is the 10 whose cost is known.
        self.assertEqual(self._rows("aggregate_id=9")["BBB"][:3], ["BBB", "40", "96"])

    def test_exclude_mutual_funds(self):
        rows = self._rows("profile_id=2&exclude_mutual_funds=1")
        self.assertNotIn("FUNDX", rows)
        self.assertIn("BBB", rows)

    def test_type_filter(self):
        self.assertEqual(set(self._rows("aggregate_id=9&types=etf,cef")), {"AAA", "CCC"})
        self.assertEqual(set(self._rows("aggregate_id=9&types=unknown")), {"NOCOST"})
        types = {t["key"]: t["count"] for t in self._preview("aggregate_id=9&types=stock")["types"]}
        self.assertEqual(types, {"stock": 1, "etf": 1, "cef": 1, "mutual_fund": 1,
                                 "money_market": 1, "unknown": 1})

    def test_no_ticked_types_exports_nothing(self):
        _text, table, _res = self._csv("aggregate_id=9&types=none")
        self.assertEqual(table, [["Symbol", "Quantity", "Cost", "Date"]])

    def test_money_market_is_recognised_without_a_stored_type(self):
        conn = self._get_connection()
        conn.execute("DELETE FROM fund_holdings_meta WHERE fund_ticker = 'ABCXX'")
        conn.commit()
        conn.close()
        preview = {r["symbol"]: r for r in self._preview("profile_id=3")["rows"]}
        self.assertEqual(preview["ABCXX"]["type"], "money_market")

    def test_category_filter_on_one_account(self):
        self.assertEqual(set(self._rows("profile_id=2&category=11")), {"BBB", "FUNDX"})
        self.assertEqual(set(self._rows("profile_id=2&category=uncategorized")), {"NOCOST"})
        self.assertEqual(set(self._rows("profile_id=2&category=11&exclude_mutual_funds=1")), {"BBB"})

    def test_subcategory_filter_on_one_account(self):
        self.assertEqual(set(self._rows("profile_id=3&subcategory=201")), {"CCC"})

    def test_category_filter_on_an_aggregate_combines_by_name(self):
        payload = self._preview("aggregate_id=9")
        names = [c["name"] for c in payload["categories"]]
        self.assertEqual(names, ["Income", "Growth"])
        income = next(c for c in payload["categories"] if c["name"] == "Income")
        self.assertEqual(set(self._rows(f"aggregate_id=9&category={income['id']}")), {"AAA", "CCC"})
        covered = next(s for s in income["subcategories"] if s["name"] == "Covered calls")
        self.assertEqual(set(self._rows(f"aggregate_id=9&subcategory={covered['id']}")), {"AAA"})

    def test_basis_mode_selects_the_broker_adjusted_cost(self):
        conn = self._get_connection()
        conn.execute("UPDATE all_account_info SET broker_purchase_value = 900 WHERE ticker = 'BBB'")
        conn.commit()
        conn.close()
        self.assertEqual(self._rows("profile_id=2")["BBB"][2], "96")
        self.assertEqual(self._rows("profile_id=2&basis_mode=broker_adjusted")["BBB"][2], "90")


if __name__ == "__main__":
    unittest.main()
