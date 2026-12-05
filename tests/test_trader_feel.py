"""Comprehensive unit, edge-case, zero-lookahead, and JS runtime tests
for the three top-trader 'market-feel' (盘感量化) behavioral indicators.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.analytics import run_full_analysis
from src.behavioral import compute_trader_feel
from src.config import BENCHMARK_SYMBOL, DB_PATH
from src.dashboard import generate_dashboard
from src.database import MarketDatabase


def _make_base_frames(n: int = 150, seed: int = 123):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2026-01-01", periods=n).strftime("%Y-%m-%d")
    b_rets = rng.normal(0.0003, 0.013, n)
    b_close = 5000.0 * np.cumprod(1.0 + b_rets)
    bench_df = pd.DataFrame(
        {
            "close": b_close,
            "amount": rng.uniform(1.2e12, 2.0e12, n),
        },
        index=dates,
    )

    cols = [f"Sec{i}" for i in range(6)]
    sc_data, so_data, sh_data, sl_data, sa_data = {}, {}, {}, {}, {}
    for i, col in enumerate(cols):
        s_rets = b_rets * 0.8 + rng.normal(0.0002 * (i - 2), 0.015, n)
        c = 1000.0 * np.cumprod(1.0 + s_rets)
        o = c * (1.0 + rng.normal(0.0, 0.004, n))
        h = np.maximum(c, o) * (1.0 + rng.uniform(0.001, 0.012, n))
        low = np.minimum(c, o) * (1.0 - rng.uniform(0.001, 0.012, n))
        a = rng.uniform(8e9, 2.5e10, n)
        sc_data[col], so_data[col], sh_data[col], sl_data[col], sa_data[col] = c, o, h, low, a

    sc = pd.DataFrame(sc_data, index=dates)
    so = pd.DataFrame(so_data, index=dates)
    sh = pd.DataFrame(sh_data, index=dates)
    sl = pd.DataFrame(sl_data, index=dates)
    sa = pd.DataFrame(sa_data, index=dates)

    sectors_list = [
        {
            "sector": col,
            "crowding_pct": 45.0,
            "pos_60d": 40.0,
            "rs_ratio": 100.5,
            "rs_mom": 100.2,
            "ret_5d": 1.0,
            "dist_ma20": 0.5,
            "signal_tags": [],
            "lead_stock": f"Leader{i}",
        }
        for i, col in enumerate(cols)
    ]
    return bench_df, sc, so, sh, sl, sa, sectors_list


class TestTraderFeelUnitAndEdgeCases(unittest.TestCase):
    def test_zero_lookahead_in_behavioral_histories(self):
        """Appending future bars MUST NOT alter historical breakout temperature, false rate, or VP counts."""
        bench_df, sc, so, sh, sl, sa, sectors_list = _make_base_frames(n=160, seed=99)
        # Inject periodic breakouts so thermometer has plenty of active samples before cut
        for bar in range(25, 145, 4):
            sec = f"Sec{bar % 6}"
            prev_max = float(sc[sec].iloc[bar - 20 : bar].max())
            sc.iloc[bar, sc.columns.get_loc(sec)] = prev_max * 1.03
            so.iloc[bar, so.columns.get_loc(sec)] = prev_max * 1.00
            sh.iloc[bar, sh.columns.get_loc(sec)] = prev_max * 1.035
            sa.iloc[bar, sa.columns.get_loc(sec)] = float(sa[sec].iloc[bar - 20 : bar].mean()) * 1.8

        cut = 120
        tf_short = compute_trader_feel(
            bench_df.iloc[:cut],
            sc.iloc[:cut],
            so.iloc[:cut],
            sh.iloc[:cut],
            sl.iloc[:cut],
            sa.iloc[:cut],
            snap_df=None,
            sectors_list=sectors_list,
            include_backtest=False,
        )
        tf_full = compute_trader_feel(
            bench_df,
            sc,
            so,
            sh,
            sl,
            sa,
            snap_df=None,
            sectors_list=sectors_list,
            include_backtest=False,
        )

        bh_short = tf_short["breakout_thermometer"]["history"]
        bh_full = tf_full["breakout_thermometer"]["history"]
        # Align overlapping dates up to bench_df.index[cut-1]
        full_idx_map = {d: idx for idx, d in enumerate(bh_full["dates"])}
        for i, dt in enumerate(bh_short["dates"]):
            if dt in full_idx_map:
                j = full_idx_map[dt]
                self.assertEqual(bh_short["temp_score"][i], bh_full["temp_score"][j], f"Lookahead leak in temp_score at {dt}")
                self.assertEqual(bh_short["false_rate"][i], bh_full["false_rate"][j], f"Lookahead leak in false_rate at {dt}")

        vh_short = tf_short["volume_price_divergence"]["history"]
        vh_full = tf_full["volume_price_divergence"]["history"]
        v_map = {d: idx for idx, d in enumerate(vh_full["dates"])}
        for i, dt in enumerate(vh_short["dates"]):
            if dt in v_map:
                j = v_map[dt]
                self.assertEqual(vh_short["stalling_count"][i], vh_full["stalling_count"][j])
                self.assertEqual(vh_short["stabilizing_count"][i], vh_full["stabilizing_count"][j])

    def test_short_series_and_empty_inputs_graceful(self):
        bench_df, sc, so, sh, sl, sa, sectors_list = _make_base_frames(n=15)
        res = compute_trader_feel(bench_df, sc, so, sh, sl, sa, None, sectors_list)
        self.assertFalse(res["available"])
        self.assertFalse(res["down_day_resilience"]["available"])
        self.assertFalse(res["breakout_thermometer"]["available"])
        self.assertFalse(res["volume_price_divergence"]["available"])

        # Empty sector columns
        empty_sc = pd.DataFrame(index=bench_df.index)
        res_empty = compute_trader_feel(bench_df, empty_sc, empty_sc, empty_sc, empty_sc, empty_sc, None, [])
        self.assertFalse(res_empty["available"])

    def test_monotonically_rising_market_zero_down_days(self):
        """When benchmark never falls, down_day_resilience degrades cleanly with available=False."""
        dates = pd.bdate_range("2026-01-01", periods=80).strftime("%Y-%m-%d")
        bench_df = pd.DataFrame(
            {"close": np.linspace(4000.0, 4800.0, 80), "amount": np.full(80, 1.5e12)},
            index=dates,
        )
        sc = pd.DataFrame({"S0": np.linspace(1000.0, 1200.0, 80)}, index=dates)
        sa = pd.DataFrame({"S0": np.full(80, 1e10)}, index=dates)
        meta = [{"sector": "S0", "crowding_pct": 40.0, "pos_60d": 95.0, "rs_ratio": 100.0, "rs_mom": 100.0, "ret_5d": 2.0, "dist_ma20": 3.0, "signal_tags": []}]
        res = compute_trader_feel(bench_df, sc, sc, sc, sc, sa, None, meta, include_backtest=False)
        self.assertTrue(res["available"])
        self.assertFalse(res["down_day_resilience"]["available"])
        self.assertEqual(res["down_day_resilience"]["down_day_count"], 0)
        self.assertEqual(res["down_day_resilience"]["leaders_offensive"], [])

    def test_low_volatility_down_day_adaptive_fallback(self):
        """When benchmark has mild dips (-0.3%) but none <= -0.8%, adaptive fallback still ranks resilience."""
        dates = pd.bdate_range("2026-01-01", periods=80).strftime("%Y-%m-%d")
        b_rets = np.full(80, 0.001)
        for idx in (-20, -14, -8, -2):
            b_rets[idx] = -0.0035  # -0.35% mild dip
        b_close = 5000.0 * np.cumprod(1.0 + b_rets)
        bench_df = pd.DataFrame({"close": b_close, "amount": np.full(80, 1.5e12)}, index=dates)

        # S_strong rises +1.2% on every mild dip; S_weak drops -1.0% on every mild dip
        s_strong_r = b_rets.copy()
        s_weak_r = b_rets.copy()
        for idx in (-20, -14, -8, -2):
            s_strong_r[idx] = 0.012
            s_weak_r[idx] = -0.010
        sc = pd.DataFrame(
            {
                "StrongSec": 1000.0 * np.cumprod(1.0 + s_strong_r),
                "WeakSec": 1000.0 * np.cumprod(1.0 + s_weak_r),
            },
            index=dates,
        )
        sa = pd.DataFrame({"StrongSec": np.full(80, 1e10), "WeakSec": np.full(80, 1e10)}, index=dates)
        meta = [
            {"sector": "StrongSec", "crowding_pct": 35.0, "pos_60d": 40.0, "rs_ratio": 101.0, "rs_mom": 100.5, "ret_5d": 1.5, "dist_ma20": 1.0, "signal_tags": []},
            {"sector": "WeakSec", "crowding_pct": 35.0, "pos_60d": 20.0, "rs_ratio": 98.0, "rs_mom": 99.0, "ret_5d": -1.0, "dist_ma20": -1.5, "signal_tags": []},
        ]
        res = compute_trader_feel(bench_df, sc, sc, sc, sc, sa, None, meta, include_backtest=False)
        ddr = res["down_day_resilience"]
        self.assertTrue(ddr["available"])
        self.assertIn("自适应回退", ddr["window_mode"])
        self.assertEqual(ddr["leaders_offensive"][0]["sector"], "StrongSec")

    def test_archetypes_catchdown_quarantine_breakout_and_vp_divergence(self):
        """Verify catch-down quarantine, settled vs pending breakouts, stalling, and stabilizing detection."""
        bench_df, sc, so, sh, sl, sa, sectors_list = _make_base_frames(n=100, seed=7)

        # Force 4 clear benchmark down-days at -18, -14, -10, -4
        for k in (-18, -14, -10, -4):
            bench_df.iloc[k, 0] = bench_df.iloc[k - 1, 0] * 0.982  # -1.8%

        # Sec0: Low-pos non-crowded hidden leader (rises on all 4 down-days)
        for k in (-18, -14, -10, -4):
            sc.iloc[k, 0] = sc.iloc[k - 1, 0] * 1.012
            so.iloc[k, 0] = sc.iloc[k - 1, 0] * 0.998
        sectors_list[0].update({"crowding_pct": 42.0, "pos_60d": 35.0, "rs_mom": 100.4, "signal_tags": []})

        # Sec1: Previously resilient on -18,-14,-10, but now broken ("破位转弱") -> must go to catchdown_warnings, NOT leaders!
        for k in (-18, -14, -10):
            sc.iloc[k, 1] = sc.iloc[k - 1, 1] * 1.015
        sc.iloc[-4, 1] = sc.iloc[-5, 1] * 0.975
        sectors_list[1].update({"crowding_pct": 50.0, "pos_60d": 30.0, "ret_5d": -4.0, "signal_tags": ["破位转弱"]})

        # Sec2: Volume breakout at T-10 (-11 index) that traps buyers (-5% over next 5 days -> False Breakout),
        #       AND a fresh pending breakout at T-1 (-2 index) that must be marked pending (unsettled)!
        t_trap = len(sc) - 11
        prev20_max = float(sc["Sec2"].iloc[t_trap - 20 : t_trap].max())
        sc.iloc[t_trap - 1, 2] = prev20_max * 0.99
        sc.iloc[t_trap, 2] = prev20_max * 1.03  # +4% breakout above 20D high
        so.iloc[t_trap, 2] = prev20_max * 1.00
        sa.iloc[t_trap, 2] = float(sa["Sec2"].iloc[t_trap - 20 : t_trap].mean()) * 1.8
        for step in range(1, 6):
            sc.iloc[t_trap + step, 2] = sc.iloc[t_trap, 2] * (1.0 - 0.01 * step)  # drops -5% by T+5

        t_pend = len(sc) - 2
        prev20_max_p = float(sc["Sec2"].iloc[t_pend - 20 : t_pend].max())
        sc.iloc[t_pend - 1, 2] = prev20_max_p * 0.99
        sc.iloc[t_pend, 2] = prev20_max_p * 1.035
        so.iloc[t_pend, 2] = prev20_max_p * 1.00
        sa.iloc[t_pend, 2] = float(sa["Sec2"].iloc[t_pend - 20 : t_pend].mean()) * 1.9

        # Sec3: High-volume upper-wick stalling on latest bar (-1)
        hi60 = float(sc["Sec3"].tail(60).max())
        sc.iloc[-2, 3] = hi60 * 1.02
        so.iloc[-1, 3] = hi60 * 1.04
        sh.iloc[-1, 3] = hi60 * 1.08
        sc.iloc[-1, 3] = hi60 * 1.01  # closes -1% down, below open, with huge upper wick!
        sl.iloc[-1, 3] = hi60 * 1.005
        sa.iloc[-40:-1, 3] = 3.0e10  # high recent share -> crowding >= 65%
        sa.iloc[-1, 3] = 5.2e10      # RVOL1 > 1.6x

        # Sec4: Low-position low-volume stabilization on latest bar (-1) after a gradual pullback
        lo60 = float(sc["Sec4"].tail(60).min())
        for k in range(-20, -6):
            frac = (k + 20) / 14.0
            val = float(sc["Sec4"].iloc[-21]) * (1.0 - frac) + (lo60 * 1.02) * frac
            sc.iloc[k, 4] = val
            so.iloc[k, 4] = val
            sh.iloc[k, 4] = val * 1.005
            sl.iloc[k, 4] = val * 0.995
        for k in range(-6, 0):
            sc.iloc[k, 4] = lo60 * 1.02  # stabilizes at 60D low, refuses to drop
            so.iloc[k, 4] = lo60 * 1.018
            sh.iloc[k, 4] = lo60 * 1.025
            sl.iloc[k, 4] = lo60 * 1.015
        sc.iloc[-1, 4] = lo60 * 1.022  # slightly positive today
        sa.iloc[-40:-5, 4] = 1.5e10
        sa.iloc[-5:, 4] = 0.8e10  # RVOL ~0.58x, low crowding

        tf = compute_trader_feel(bench_df, sc, so, sh, sl, sa, None, sectors_list, include_backtest=False)

        ddr = tf["down_day_resilience"]
        off_secs = [x["sector"] for x in ddr["leaders_offensive"]]
        all_secs = [x["sector"] for x in ddr["leaders_all"]]
        cd_secs = [x["sector"] for x in ddr["catchdown_warnings"]]
        self.assertIn("Sec0", off_secs)
        self.assertNotIn("Sec1", off_secs)
        self.assertNotIn("Sec1", all_secs)
        self.assertIn("Sec1", cd_secs)

        brk = tf["breakout_thermometer"]
        settled = [c for c in brk["recent_cases"] if c["settled"] and c["sector"] == "Sec2"]
        pending = [c for c in brk["recent_cases"] if not c["settled"] and c["sector"] == "Sec2"]
        self.assertGreaterEqual(len(settled), 1)
        self.assertTrue(settled[0]["is_false"])
        self.assertIn("假突破", settled[0]["outcome"])
        self.assertEqual(len(pending), 1)
        self.assertIsNone(pending[0]["ret_5d"])

        vp = tf["volume_price_divergence"]
        self.assertIn("Sec3", [x["sector"] for x in vp["high_vol_stalling"]])
        self.assertIn("Sec4", [x["sector"] for x in vp["low_vol_stabilizing"]])


class TestRealDatabaseAndDomJsExecution(unittest.TestCase):
    @unittest.skipUnless(DB_PATH.exists(), "Real SQLite cache not present")
    def test_full_pipeline_narrative_and_js_runtime_interactions(self):
        db = MarketDatabase(DB_PATH)
        payload = run_full_analysis(db, include_backtest=True)

        # 1. Verify both THS90 and SW31 behavioral payloads exist and have valid metrics
        tf = payload["trader_feel"]
        sw_tf = payload["sw_trader_feel"]
        self.assertTrue(tf["available"])
        self.assertTrue(sw_tf["available"])

        self.assertTrue(tf["down_day_resilience"]["available"])
        self.assertGreater(len(tf["down_day_resilience"]["leaders_offensive"]), 0)
        self.assertTrue(tf["down_day_resilience"]["backtest"]["available"])

        self.assertTrue(tf["breakout_thermometer"]["available"])
        self.assertIsNotNone(tf["breakout_thermometer"]["score"])
        self.assertGreaterEqual(tf["breakout_thermometer"]["false_breakout_rate"], 0.0)
        self.assertLessEqual(tf["breakout_thermometer"]["false_breakout_rate"], 100.0)
        self.assertEqual(len(tf["breakout_thermometer"]["history"]["dates"]), 160)

        self.assertTrue(tf["volume_price_divergence"]["available"])
        self.assertEqual(len(tf["volume_price_divergence"]["scatter"]), payload["sector_count"])

        # 2. Verify narrative report has 6 clickable cards with raw evidence & formulas
        rep = payload["analysis_report"]
        self.assertEqual(len(rep["cards"]), 6)
        card_ids = [c["id"] for c in rep["cards"]]
        self.assertIn("feel_resilience_breakout", card_ids)
        self.assertIn("feel_vp_divergence", card_ids)
        for card in rep["cards"]:
            self.assertGreater(len(card["evidence"]), 0, f"Empty evidence in {card['id']}")
            self.assertGreater(len(card["methodology"]), 0, f"Empty methodology in {card['id']}")

        # 3. Verify HTML generation + Node.js syntax check + Full Mocked-DOM JS Runtime Execution!
        with tempfile.TemporaryDirectory() as td:
            _, latest = generate_dashboard(payload, output_dir=Path(td))
            html = latest.read_text(encoding="utf-8")
            self.assertNotIn("__DATA_JSON__", html)
            self.assertIn("大跌日逆势抗跌榜", html)
            self.assertIn("突破赚钱效应温度计", html)
            self.assertIn("量价异常背离雷达", html)

            scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
            self.assertEqual(len(scripts), 1)
            js_code = scripts[0]

            if shutil.which("node"):
                js_path = Path(td) / "check_syntax.js"
                js_path.write_text(js_code, encoding="utf-8")
                syn = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
                self.assertEqual(syn.returncode, 0, f"JS syntax error: {syn.stderr}")

                # Extract all IDs from HTML and execute the script inside a mocked DOM harness in Node!
                ids = set(re.findall(r'id="([^"]+)"', html))
                harness = f"""
const elements = new Map();
function makeEl(id = "") {{
  return {{
    id,
    textContent: "",
    innerHTML: "",
    value: "",
    style: {{}},
    dataset: {{ u: "sw", metric: "down_day_excess", filter: "all", q: "Improving", mode: "shields" }},
    classList: {{
      _set: new Set(),
      add(c) {{ this._set.add(c); }},
      remove(c) {{ this._set.delete(c); }},
      toggle(c, force) {{
        if (force === undefined) {{
          if (this._set.has(c)) {{ this._set.delete(c); return false; }}
          this._set.add(c); return true;
        }}
        if (force) this._set.add(c); else this._set.delete(c);
        return force;
      }},
      contains(c) {{ return this._set.has(c); }}
    }},
    addEventListener(ev, fn) {{ this["_on_" + ev] = fn; }},
    onclick: null,
  }};
}}
const knownIds = {list(ids)!r};
knownIds.forEach(id => elements.set(id, makeEl(id)));

global.window = {{ addEventListener() {{}} }};
global.document = {{
  getElementById(id) {{
    if (!elements.has(id)) elements.set(id, makeEl(id));
    return elements.get(id);
  }},
  querySelector(sel) {{ return makeEl(sel); }},
  querySelectorAll(sel) {{
    if (sel.includes("#universeBar")) return [makeEl("u1"), makeEl("u2")];
    if (sel.includes("#ddrFilterBtns")) return [makeEl("d1"), makeEl("d2"), makeEl("d3")];
    if (sel.includes("#heatmapMetricBtns")) return [makeEl("m1")];
    if (sel.includes("#rrgFilterBtns")) return [makeEl("r1")];
    if (sel.includes("#tableQuadBtns")) return [makeEl("q1")];
    return [];
  }}
}};
global.setTimeout = (fn) => fn();
global.echarts = {{
  init() {{
    return {{
      setOption(opt) {{
        // Invoke any formatter callbacks on first data point to catch formatter bugs!
        if (opt && opt.tooltip && typeof opt.tooltip.formatter === "function" && opt.series && opt.series[0] && opt.series[0].data && opt.series[0].data[0]) {{
          opt.tooltip.formatter({{ data: opt.series[0].data[0], value: 1 }});
        }}
      }},
      on() {{}},
      resize() {{}}
    }};
  }}
}};

{js_code}

// Exercise interactive handlers across both universes & modals!
window.openKpiModal("heat");
window.closeKpiModal();
window.toggleAllReportCards();
window.toggleReportCard("feel_resilience_breakout");
window.toggleReportCard("feel_vp_divergence");
window.toggleInlineDrawer("ddrFormulaDrawer", makeEl("btn1"));
window.toggleInlineDrawer("brkCasesDrawer", makeEl("btn2"));
window.toggleInlineDrawer("vpFormulaDrawer", makeEl("btn3"));
if (DATA.sectors.length > 0) {{
  window.openSectorModal(DATA.sectors[0].sector);
  window.closeModal();
}}
renderHeatmap("down_day_excess");
UNIVERSE = "sw";
renderUniverseAll();
if (DATA.sw_sectors && DATA.sw_sectors.length > 0) {{
  window.openSectorModal(DATA.sw_sectors[0].sector);
}}
console.log("JS_RUNTIME_OK");
"""
                run_js_path = Path(td) / "run_dom_test.js"
                run_js_path.write_text(harness, encoding="utf-8")
                exe = subprocess.run(["node", str(run_js_path)], capture_output=True, text=True)
                self.assertEqual(exe.returncode, 0, f"JS runtime error:\n{exe.stderr}")
                self.assertIn("JS_RUNTIME_OK", exe.stdout)


if __name__ == "__main__":
    unittest.main()
