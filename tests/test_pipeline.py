"""Comprehensive unit & integration tests for the A-share rotation dashboard pipeline."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import run_full_analysis
from src.backtest import run_market_backtest, run_sector_backtest
from src.config import BENCHMARK_SYMBOL, DB_PATH
from src.dashboard import generate_dashboard
from src.database import MarketDatabase
from src.rules import (
    apply_cooldown,
    compute_sector_feature_matrices,
    detect_market_signals_v1,
    detect_market_signals_v2,
    detect_sector_signals_v1,
    detect_sector_signals_v2,
    pct_rank,
)


class TestRulesAndBacktest(unittest.TestCase):
    def _make_synthetic_market(self, n: int = 160, seed: int = 42):
        rng = np.random.default_rng(seed)
        dates = pd.bdate_range("2025-01-01", periods=n).strftime("%Y-%m-%d")
        bench = pd.Series(5000.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.012, n)), index=dates)
        sec_close = pd.DataFrame(
            {
                f"Sec{i}": 1000.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.018, n))
                for i in range(6)
            },
            index=dates,
        )
        sec_amt = pd.DataFrame(
            {f"Sec{i}": rng.uniform(5e9, 3e10, n) for i in range(6)},
            index=dates,
        )
        return bench, sec_close, sec_amt

    def test_no_lookahead_bias_in_sector_rules(self):
        """Appending future bars MUST NOT alter any historical feature or signal."""
        bench, sc, sa = self._make_synthetic_market(n=150)
        cut = 120

        f_short = compute_sector_feature_matrices(bench.iloc[:cut], sc.iloc[:cut], sa.iloc[:cut])
        f_full = compute_sector_feature_matrices(bench, sc, sa)

        for key in ("ma20", "ma60", "rs_ratio", "rs_mom", "crowd", "pos60"):
            pd.testing.assert_frame_equal(
                f_short[key], f_full[key].iloc[:cut], check_exact=False, atol=1e-9
            )

        for fn in (detect_sector_signals_v1, detect_sector_signals_v2):
            s_short = fn(f_short)
            s_full = fn(f_full)
            for k in s_short:
                pd.testing.assert_frame_equal(s_short[k], s_full[k].iloc[:cut])

    def test_apply_cooldown_edge_cases(self):
        # idx: 0      1     2     3      4      5      6      7     8     9
        s = pd.Series([False, True, True, True, False, False, False, True, False, True])
        out3 = apply_cooldown(s, cooldown_days=3)
        # idx 1 fires; idx 2,3 suppressed; 3 quiet days (4,5,6) -> idx 7 fires; idx 9 suppressed (only 1 quiet day)
        self.assertEqual(
            list(out3),
            [False, True, False, False, False, False, False, True, False, False],
        )

        # Only 2 quiet days before re-entry is still suppressed for cooldown=3
        s2 = pd.Series([False, True, False, False, True])
        self.assertEqual(list(apply_cooldown(s2, cooldown_days=3)), [False, True, False, False, False])

        # cooldown 0 keeps all
        self.assertEqual(list(apply_cooldown(s, cooldown_days=0)), list(s))

        # all False stays all False
        empty = pd.Series([False] * 5)
        self.assertFalse(apply_cooldown(empty, cooldown_days=5).any())

    def test_backtest_short_series_graceful(self):
        """Backtest on history shorter than warmup+20 should return 0 events cleanly without crashing."""
        bench, sc, sa = self._make_synthetic_market(n=50)
        res = run_sector_backtest(bench, sc, sa, warmup=70, cooldown=10)
        self.assertEqual(res["trading_days_evaluated"], 0)
        for k in ("bottom_breakout", "trend_acceleration", "crowding_warning", "trend_breakdown"):
            self.assertEqual(res["v1"][k]["events"], 0)
            self.assertEqual(res["v2"][k]["events"], 0)

    def test_pct_rank_boundary_and_nans(self):
        s = pd.Series([np.nan] * 5 + list(range(1, 31)), dtype=float)
        r = pct_rank(s, window=20, min_periods=10)
        # Monotonically increasing series -> latest rank is 100.0
        self.assertAlmostEqual(float(r.iloc[-1]), 100.0, places=5)
        self.assertTrue(pd.isna(r.iloc[5]))


class TestDatabaseAndGracefulDegradation(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ashare_test_"))
        self.db = MarketDatabase(self.tmp_dir / "test.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_sw1_upsert_coalesce_preserves_fields(self):
        """Merging OHLCV rows and valuation-only rows must preserve both sets of columns."""
        df_ohlcv = pd.DataFrame(
            [
                {
                    "code": "801010",
                    "name": "农林牧渔",
                    "date": "2026-11-20",
                    "open": 2447.0,
                    "high": 2486.0,
                    "low": 2421.0,
                    "close": 2459.88,
                    "volume": 30.0,
                    "amount": 1.78e10,
                }
            ]
        )
        self.db.upsert_sw1_daily(df_ohlcv)

        df_val = pd.DataFrame(
            [
                {
                    "code": "801010",
                    "name": "农林牧渔",
                    "date": "2026-11-20",
                    "close": 2459.88,
                    "pe": 84.2,
                    "pb": 2.35,
                    "dividend_yield": 1.14,
                    "amount_share": 1.2,
                }
            ]
        )
        self.db.upsert_sw1_daily(df_val)

        loaded = self.db.load_sw1_daily()
        self.assertEqual(len(loaded), 1)
        row = loaded.iloc[0]
        self.assertAlmostEqual(row["open"], 2447.0)
        self.assertAlmostEqual(row["amount"], 1.78e10)
        self.assertAlmostEqual(row["pe"], 84.2)
        self.assertAlmostEqual(row["dividend_yield"], 1.14)

    def test_graceful_degradation_without_extra_tables(self):
        """run_full_analysis must work cleanly even when margin/hsgt/sw1/leaders tables are empty."""
        rng = np.random.default_rng(7)
        dates = pd.bdate_range("2026-01-01", periods=100).strftime("%Y-%m-%d")
        idx_rows = []
        close = 5000.0 * np.cumprod(1.0 + rng.normal(0.001, 0.01, len(dates)))
        for dt, c in zip(dates, close):
            idx_rows.append(
                {
                    "symbol": BENCHMARK_SYMBOL,
                    "name": "中证全指",
                    "date": dt,
                    "open": c,
                    "high": c * 1.01,
                    "low": c * 0.99,
                    "close": c,
                    "volume": 1e9,
                    "amount": 1.5e12,
                }
            )
        self.db.upsert_indices_daily(pd.DataFrame(idx_rows))

        sec_rows = []
        for s_idx in range(5):
            sc = 1000.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.015, len(dates)))
            for dt, c in zip(dates, sc):
                sec_rows.append(
                    {
                        "sector": f"行业{s_idx}",
                        "date": dt,
                        "open": c,
                        "high": c * 1.01,
                        "low": c * 0.99,
                        "close": c,
                        "volume": 1e7,
                        "amount": 1e10,
                    }
                )
        self.db.upsert_sectors_daily(pd.DataFrame(sec_rows))

        payload = run_full_analysis(self.db)
        self.assertEqual(payload["sector_count"], 5)
        self.assertFalse(payload["market"]["margin"]["available"])
        self.assertFalse(payload["market"]["hsgt"]["available"])
        self.assertFalse(payload["sw1"]["available"])

        dated_path, latest_path = generate_dashboard(payload, output_dir=self.tmp_dir / "out")
        self.assertTrue(dated_path.exists())
        self.assertTrue(latest_path.exists())

    def test_margin_fin_buy_ratio_same_date_alignment(self):
        """T-1 fin_buy must be divided by T-1 market turnover, NOT T's turnover."""
        rng = np.random.default_rng(11)
        dates = list(pd.bdate_range("2026-01-01", periods=80).strftime("%Y-%m-%d"))
        idx_rows = []
        for i, dt in enumerate(dates):
            # Make T-1 have 20000亿 turnover and T have 10000亿 turnover
            amt_yuan = 20000e8 if i == len(dates) - 2 else (10000e8 if i == len(dates) - 1 else 15000e8)
            idx_rows.append(
                {
                    "symbol": BENCHMARK_SYMBOL,
                    "name": "中证全指",
                    "date": dt,
                    "open": 5000.0,
                    "high": 5050.0,
                    "low": 4950.0,
                    "close": 5000.0 + i,
                    "volume": 1e9,
                    "amount": amt_yuan,
                }
            )
        self.db.upsert_indices_daily(pd.DataFrame(idx_rows))

        sec_rows = []
        for s_idx in range(3):
            for i, dt in enumerate(dates):
                sec_rows.append(
                    {
                        "sector": f"S{s_idx}",
                        "date": dt,
                        "open": 1000.0,
                        "high": 1010.0,
                        "low": 990.0,
                        "close": 1000.0 + i * (s_idx + 1),
                        "volume": 1e7,
                        "amount": 1e10,
                    }
                )
        self.db.upsert_sectors_daily(pd.DataFrame(sec_rows))

        # Margin data ends at T-1 with fin_buy = 2000亿 -> true ratio = 2000 / 20000 = 10.0%
        # (If buggy, dividing by T's 10000亿 would give 20.0%!)
        margin_rows = [
            {
                "date": dt,
                "fin_balance": 20000.0,
                "sec_balance": 300.0,
                "fin_buy": 2000.0 if i == len(dates) - 2 else 1500.0,
                "sec_sell": 10.0,
                "collateral_ratio": 260.0,
                "active_investors": 300000.0,
            }
            for i, dt in enumerate(dates[:-1])
        ]
        self.db.upsert_margin_daily(pd.DataFrame(margin_rows))

        payload = run_full_analysis(self.db)
        mg = payload["market"]["margin"]
        self.assertTrue(mg["available"])
        self.assertAlmostEqual(mg["fin_buy_ratio"], 10.0, places=2)


class TestRealDatabaseIntegration(unittest.TestCase):
    @unittest.skipUnless(DB_PATH.exists(), "Real SQLite cache not present")
    def test_real_db_end_to_end_and_js_syntax(self):
        db = MarketDatabase(DB_PATH)
        payload = run_full_analysis(db)

        self.assertGreaterEqual(payload["sector_count"], 85)
        self.assertTrue(payload["market"]["margin"]["available"])
        self.assertTrue(payload["market"]["hsgt"]["available"])
        self.assertTrue(payload["sw1"]["available"])
        self.assertEqual(payload["sw1"]["sector_count"], 31)

        # Verify every SW1 industry has leaders populated
        with_leaders = sum(1 for s in payload["sw1"]["sectors"] if len(s.get("leaders", [])) > 0)
        self.assertGreaterEqual(with_leaders, 28)

        # Verify backtest structure
        sb = payload["backtest"]["sector"]
        self.assertGreater(sb["trading_days_evaluated"], 200)
        for k in ("bottom_breakout", "trend_acceleration", "crowding_warning", "trend_breakdown"):
            self.assertGreater(sb["v2"][k]["events"], 0)
            self.assertIsNotNone(sb["v2"][k]["win_rate_20d"])

        # Verify HTML generation and valid JS syntax if node is installed
        with tempfile.TemporaryDirectory() as td:
            _, latest = generate_dashboard(payload, output_dir=Path(td))
            html = latest.read_text(encoding="utf-8")
            self.assertNotIn("__DATA_JSON__", html)
            self.assertIn("申万一级 31 行业", html)
            self.assertIn("原规则 v1 vs 优化规则 v2", html)

            # Extract main <script> block and syntax-check with node if available
            scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
            self.assertEqual(len(scripts), 1)
            if shutil.which("node"):
                js_path = Path(td) / "dashboard_check.js"
                js_path.write_text(scripts[0], encoding="utf-8")
                res = subprocess.run(
                    ["node", "--check", str(js_path)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"JS syntax error: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
