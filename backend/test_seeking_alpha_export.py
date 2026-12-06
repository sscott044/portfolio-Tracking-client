"""Seeking Alpha CSV export: Symbol, Quantity, Cost (per share), Date, all required."""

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
            # No purchase date: the buy and sell history supplies it.
            ("CCC", 3, 50, 1000, None),
            ("FUNDX", 2, 12.5, 250, "2023-02-08"),
            ("NOCOST", 2, 5, None, None),
            ("ZERO", 2, 0, 100, None),
            ("ABCXX", 3, 1000, 1000, "2025-09-01"),
        ):
            conn.execute(
                "INSERT INTO all_account_info (ticker, profile_id, description, quantity, purchase_value, "
                "purchase_date) VALUES (?, ?, ?, ?, ?, ?)",
                (ticker, pid, f"{ticker} fund", qty, cost, date),
            )
        conn.executemany(
            "INSERT INTO transactions (ticker, profile_id, transaction_type, transaction_date, shares, "
            "acquired_date) VALUES (?, ?, ?, ?, ?, ?)",
            [
                # An earlier position, closed out before the current one opened.
                ("CCC", 3, "BUY", "2018-02-01", 20, None),
                ("CCC", 3, "SELL", "2020-06-01", 20, None),
                ("CCC", 3, "BUY", "2025-01-10", 30, None),
                # A transferred lot: bought earlier than it reached this account.
                ("CCC", 3, "BUY", "2025-03-01", 20, "2022-05-05"),
            ],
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

    def test_zero_quantity_is_skipped_and_a_holding_missing_a_column_is_left_out(self):
        rows = self._rows("profile_id=2")
        self.assertNotIn("ZERO", rows)
        self.assertNotIn("NOCOST", rows)
        self.assertTrue(all(all(cell != "" for cell in row) for row in rows.values()))
        excluded = self._preview("profile_id=2")["excluded"]
        self.assertEqual(
            [(x["symbol"], x["reason"]) for x in excluded],
            [("NOCOST", "no recorded cost and no purchase date")],
        )

    def test_purchase_date_comes_from_the_open_position_in_the_ledger(self):
        # The transferred lot's acquired date is the earliest open share.
        self.assertEqual(self._rows("profile_id=3")["CCC"][3], "2022-05-05")
        conn = self._get_connection()
        conn.execute("DELETE FROM transactions WHERE acquired_date IS NOT NULL")
        conn.commit()
        conn.close()
        # The 2018 buy was sold out in 2020; the current position opened in 2025.
        self.assertEqual(self._rows("profile_id=3")["CCC"][3], "2025-01-10")

    def test_a_closed_ledger_position_gives_no_date(self):
        conn = self._get_connection()
        conn.execute("DELETE FROM transactions WHERE transaction_date >= '2025-01-01'")
        conn.commit()
        conn.close()
        excluded = {x["symbol"]: x["reason"] for x in self._preview("profile_id=3")["excluded"]}
        self.assertEqual(excluded, {"CCC": "no purchase date"})

    def test_import_date_is_not_used_as_a_purchase_date(self):
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value, import_date) "
            "VALUES ('IMP', 3, 5, 50, '2026-11-26')"
        )
        conn.commit()
        conn.close()
        self.assertNotIn("IMP", self._rows("profile_id=3"))
        excluded = {x["symbol"]: x["reason"] for x in self._preview("profile_id=3")["excluded"]}
        self.assertEqual(excluded, {"IMP": "no purchase date"})

    def test_aggregate_keeps_the_earliest_real_date(self):
        conn = self._get_connection()
        conn.execute(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value, import_date) "
            "VALUES ('BBB', 3, 5, 500, '2020-01-01')"
        )
        conn.commit()
        conn.close()
        # The other account's import date is older but is not a purchase date.
        self.assertEqual(self._rows("aggregate_id=9")["BBB"][3], "2025-01-02")

    def test_preferreds_and_punctuated_symbols_are_flagged_for_a_check(self):
        conn = self._get_connection()
        conn.executemany(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value, purchase_date) "
            "VALUES (?, 2, 1, 10, '2025-01-01')",
            [("CODIPRB",), ("ODD^X",)],
        )
        conn.commit()
        conn.close()
        preview = self._preview("profile_id=2")
        self.assertEqual(sorted(preview["check_symbols"]), ["CODIPRB", "ODD^X"])
        # Seeking Alpha's preferred spelling is not known, so the stored one stays.
        rows = self._rows("profile_id=2")
        self.assertIn("CODIPRB", rows)
        types = {r["symbol"]: r["type"] for r in preview["rows"]}
        self.assertEqual(types["CODIPRB"], "stock")

    def test_share_classes_use_seeking_alphas_spelling_and_merge(self):
        conn = self._get_connection()
        conn.executemany(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value, purchase_date) "
            "VALUES (?, ?, ?, ?, ?)",
            [("BRKB", 2, 10, 4000, "2017-02-01"), ("BRK-B", 3, 30, 15000, "2020-05-05"),
             ("BF/B", 2, 4, 200, "2024-01-01")],
        )
        # The holdings resolver files BRKB as NONE (Yahoo only knows BRK-B).
        conn.execute("INSERT INTO fund_holdings_meta (fund_ticker, security_type) VALUES ('BRKB', 'NONE')")
        conn.execute("INSERT INTO ticker_categories (ticker, category_id, profile_id) VALUES ('BRKB', 11, 2)")
        conn.commit()
        conn.close()
        self.assertEqual(self._rows("profile_id=2")["BRK.B"], ["BRK.B", "10", "400", "2017-02-01"])
        self.assertIn("BF.B", self._rows("profile_id=2"))
        # One row across accounts: 40 shares for 19,000, earliest date.
        rows = self._rows("aggregate_id=9")
        self.assertNotIn("BRKB", rows)
        self.assertEqual(rows["BRK.B"], ["BRK.B", "40", "475", "2017-02-01"])
        preview = {r["symbol"]: r for r in self._preview("aggregate_id=9")["rows"]}
        self.assertEqual(preview["BRK.B"]["type"], "stock")
        self.assertEqual(preview["BRK.B"]["stored_symbols"], ["BRK-B", "BRKB"])
        self.assertFalse(preview["BRK.B"]["check_symbol"])
        # Filed under Growth in one account, it still matches that category.
        self.assertIn("BRK.B", self._rows("profile_id=2&category=11"))
        self.assertIn("BRK.B", self._rows("profile_id=2&types=stock"))

    def test_more_than_500_holdings_is_refused_not_truncated(self):
        conn = self._get_connection()
        conn.executemany(
            "INSERT INTO all_account_info (ticker, profile_id, quantity, purchase_value, purchase_date) "
            "VALUES (?, 3, 1, 10, '2025-01-01')",
            [(f"T{i:03d}",) for i in range(500)],
        )
        conn.commit()
        conn.close()
        preview = self._preview("profile_id=3")
        self.assertTrue(preview["over_limit"])
        self.assertEqual(preview["max_rows"], 500)
        res = self.client.get("/api/export/seeking-alpha/csv?profile_id=3")
        self.assertEqual(res.status_code, 400)
        self.assertIn("at most 500", res.get_json()["error"])
        # Narrowed to 500 or fewer, it downloads.
        self.assertEqual(len(self._rows("profile_id=3&types=unknown")), 500)

    def test_single_account_reads_only_that_account(self):
        self.assertEqual(set(self._rows("profile_id=3")), {"AAA", "CCC", "ABCXX"})
        self.assertFalse(self._preview("profile_id=3")["over_limit"])
        self.assertEqual(self._rows("profile_id=3")["AAA"], ["AAA", "20", "55", "2024-06-15"])

    def test_aggregate_merges_a_ticker_into_one_cost_weighted_row(self):
        rows = self._rows("aggregate_id=9")
        self.assertEqual(set(rows), {"AAA", "BBB", "CCC", "FUNDX", "ABCXX"})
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
        preview = self._preview("aggregate_id=9")
        self.assertEqual(preview["partial_cost"], 1)
        flagged = {r["symbol"] for r in preview["rows"] if r["cost_partial"]}
        self.assertEqual(flagged, {"BBB"})

    def test_exclude_mutual_funds(self):
        rows = self._rows("profile_id=2&exclude_mutual_funds=1")
        self.assertNotIn("FUNDX", rows)
        self.assertIn("BBB", rows)

    def test_type_filter(self):
        self.assertEqual(set(self._rows("aggregate_id=9&types=etf,cef")), {"AAA", "CCC"})
        self.assertEqual(set(self._rows("aggregate_id=9&types=unknown")), set())
        self.assertEqual([x["symbol"] for x in self._preview("aggregate_id=9&types=unknown")["excluded"]], ["NOCOST"])
        types = {t["key"]: t["count"] for t in self._preview("aggregate_id=9&types=stock")["types"]}
        # NOCOST (unknown type) cannot be exported, so it is not counted.
        self.assertEqual(types, {"stock": 1, "etf": 1, "cef": 1, "mutual_fund": 1,
                                 "money_market": 1, "unknown": 0})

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
        self.assertEqual(set(self._rows("profile_id=2&category=uncategorized")), set())
        self.assertEqual(
            [x["symbol"] for x in self._preview("profile_id=2&category=uncategorized")["excluded"]], ["NOCOST"],
        )
        self.assertEqual(set(self._rows("profile_id=2&category=11&exclude_mutual_funds=1")), {"BBB"})

    def test_uncategorized_alone_and_alongside_a_category(self):
        # ABCXX has no category in account 3; AAA and CCC are in Income (20).
        self.assertEqual(set(self._rows("profile_id=3&category=uncategorized")), {"ABCXX"})
        self.assertEqual(set(self._rows("profile_id=3&category=20,uncategorized")), {"AAA", "CCC", "ABCXX"})
        self.assertEqual(set(self._rows("aggregate_id=9&category=uncategorized")), {"ABCXX"})

    def test_a_fund_the_resolver_filed_as_equity_is_not_a_stock(self):
        # The old preferred-spelling guess stored these funds as EQUITY even
        # though their holdings were resolved.
        conn = self._get_connection()
        for ticker, source in (("VQNPX", "sec_nport"), ("SPE", "cefconnect"), ("COPX", "sec_nport")):
            conn.execute(
                "INSERT INTO all_account_info (ticker, profile_id, description, quantity, purchase_value, "
                "purchase_date) VALUES (?, 2, ?, 10, 100, '2024-01-02')", (ticker, f"{ticker} fund"))
            conn.execute(
                "INSERT INTO fund_holdings_meta (fund_ticker, status, source, security_type) "
                "VALUES (?, 'resolved', ?, 'EQUITY')", (ticker, source))
        conn.commit()
        conn.close()
        types = {r["symbol"]: r["type"] for r in self._preview("profile_id=2")["rows"]}
        self.assertEqual((types["VQNPX"], types["SPE"], types["COPX"]), ("mutual_fund", "cef", "etf"))
        self.assertEqual(types["BBB"], "stock")
        self.assertNotIn("VQNPX", self._rows("profile_id=2&exclude_mutual_funds=1"))

    def test_a_date_with_a_time_after_it_is_read(self):
        conn = self._get_connection()
        conn.execute("UPDATE all_account_info SET purchase_date = '3/7/2023 09:15' WHERE ticker = 'BBB'")
        conn.commit()
        conn.close()
        self.assertEqual(self._rows("profile_id=2")["BBB"][3], "2023-03-07")

    def test_a_tiny_cost_per_share_is_not_written_as_zero(self):
        conn = self._get_connection()
        conn.execute("UPDATE all_account_info SET quantity = 10000, purchase_value = 0.2 WHERE ticker = 'BBB'")
        conn.commit()
        conn.close()
        self.assertEqual(self._rows("profile_id=2")["BBB"][2], "0.00002")
        self.assertEqual(app_module._format_seeking_alpha_number(0, 4), "0")
        self.assertEqual(app_module._format_seeking_alpha_number(51.123456, 4), "51.1235")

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
