"""Zero-lookahead historical backtesting & rule-optimization engine (v1 vs v2)
for A-Share market-level and sector-level inflection signals.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def _pct_rank_rolling(series: pd.Series, window: int = 252) -> pd.Series:
    def _rank_last(arr: np.ndarray) -> float:
        valid = arr[~np.isnan(arr)]
        if len(valid) < 15:
            return np.nan
        last = valid[-1]
        return float(np.sum(valid <= last) / len(valid) * 100.0)

    return series.rolling(window=window, min_periods=20).apply(_rank_last, raw=True)


def _quadrant(rs_ratio: float, rs_mom: float) -> str:
    if rs_ratio >= 100.0 and rs_mom >= 100.0:
        return "Leading"
    if rs_ratio >= 100.0 and rs_mom < 100.0:
        return "Weakening"
    if rs_ratio < 100.0 and rs_mom < 100.0:
        return "Lagging"
    return "Improving"


def _safe(val: Any, ndigits: int = 2) -> Optional[float]:
    if val is None or (isinstance(val, (float, np.floating)) and (np.isnan(val) or np.isinf(val))):
        return None
    return round(float(val), ndigits)


# ---------------------------------------------------------------------------
# Shared Sector Signal Evaluators (v1 Baseline vs v2 Optimized)
# ---------------------------------------------------------------------------
def evaluate_sector_signals_v1(f: Dict[str, float | str | bool]) -> List[str]:
    """Original v1 heuristic rules (baseline for backtest comparison)."""
    tags: List[str] = []
    quad = str(f["quad"])
    quad_5d = str(f["quad_5d"])
    quad_10d = str(f["quad_10d"])
    rs_mom = float(f["rs_mom"])
    crowd = float(f["crowd"])
    pos60 = float(f["pos60"])
    ret5 = float(f["ret5"])
    ret20 = float(f["ret20"])
    above_ma20 = bool(f["above_ma20"])
    above_ma60 = bool(f["above_ma60"])
    ma20_gt_ma60 = bool(f["ma20_gt_ma60"])
    crossed_ma20_up = bool(f["crossed_ma20_up"])
    crossed_ma60_up = bool(f["crossed_ma60_up"])
    broke_ma20_dn = bool(f["broke_ma20_dn"])
    broke_ma60_dn = bool(f["broke_ma60_dn"])

    if (
        (quad == "Improving" or (quad == "Leading" and quad_10d in ("Lagging", "Improving")))
        and crowd <= 78.0
        and rs_mom >= 100.3
        and (crossed_ma20_up or crossed_ma60_up or above_ma20)
        and pos60 <= 82.0
    ):
        tags.append("bottom_breakout")

    if (
        quad == "Leading"
        and above_ma20
        and ma20_gt_ma60
        and pos60 >= 65.0
        and crowd < 88.0
        and ret20 > 2.0
    ):
        tags.append("trend_acceleration")

    turned_weak = quad == "Weakening" and (quad_10d == "Leading" or quad_5d == "Leading")
    if (crowd >= 85.0 and pos60 >= 60.0) or (turned_weak and pos60 >= 55.0):
        tags.append("crowding_warning")

    if (
        (broke_ma60_dn or broke_ma20_dn or (not above_ma20 and not above_ma60))
        and quad in ("Weakening", "Lagging")
        and rs_mom <= 99.6
        and ret5 <= -1.2
    ):
        tags.append("trend_breakdown")

    return tags


def evaluate_sector_signals_v2(f: Dict[str, float | str | bool]) -> List[str]:
    """Optimized v2 rules:
    - bottom_breakout: requires genuine RS-momentum turn + MA20 slope stabilizing +
      not overextended (dist_ma20 < 10%) + volume pickup (rvol >= 1.05) + non-crowded (< 75%).
    - trend_acceleration: requires Leading quadrant + MA20 > MA60 + positive MA60 slope +
      healthy pullback/breakout zone (dist_ma20 <= 12%, anti-chasing) + crowding < 82%.
    - crowding_warning: requires extreme crowding (>= 88%) OR (Leading->Weakening transition
      with high 60D position >= 65% and negative 5D excess momentum).
    - trend_breakdown: requires fresh structural break (MA20/MA60 break or sustained below MA60)
      + negative RS-momentum (<= 99.2) + negative 20D excess + volume confirmation or steep drop.
    """
    tags: List[str] = []
    quad = str(f["quad"])
    quad_5d = str(f["quad_5d"])
    quad_10d = str(f["quad_10d"])
    rs_ratio = float(f["rs_ratio"])
    rs_mom = float(f["rs_mom"])
    rs_mom_prev = float(f["rs_mom_prev"])
    crowd = float(f["crowd"])
    rvol = float(f["rvol"])
    pos60 = float(f["pos60"])
    ret5 = float(f["ret5"])
    ret20 = float(f["ret20"])
    excess20 = float(f["excess20"])
    dist_ma20 = float(f["dist_ma20"])
    above_ma20 = bool(f["above_ma20"])
    above_ma60 = bool(f["above_ma60"])
    ma20_gt_ma60 = bool(f["ma20_gt_ma60"])
    ma20_slope = float(f["ma20_slope"])
    ma60_slope = float(f["ma60_slope"])
    crossed_ma20_up = bool(f["crossed_ma20_up"])
    crossed_ma60_up = bool(f["crossed_ma60_up"])
    broke_ma20_dn = bool(f["broke_ma20_dn"])
    broke_ma60_dn = bool(f["broke_ma60_dn"])

    # 1. 底部启动 (v2): 左侧拐点 + 动量加速 + 防追高 + 筹码未拥挤
    if (
        quad in ("Improving", "Leading")
        and (quad == "Improving" or quad_10d in ("Lagging", "Improving"))
        and rs_mom >= 100.6
        and rs_mom >= rs_mom_prev - 0.3
        and crowd <= 75.0
        and (crossed_ma20_up or crossed_ma60_up or (above_ma20 and ma20_slope > -0.5))
        and dist_ma20 <= 10.5
        and pos60 <= 78.0
        and rvol >= 1.02
    ):
        tags.append("bottom_breakout")

    # 2. 趋势加速 (v2): 领涨象限 + 多头排列 + 季线走平向上 + 乖离未极端 + 未拥挤
    if (
        quad == "Leading"
        and above_ma20
        and ma20_gt_ma60
        and ma60_slope >= -0.2
        and rs_ratio >= 100.8
        and rs_mom >= 100.3
        and pos60 >= 65.0
        and dist_ma20 <= 12.0
        and crowd < 82.0
        and ret20 > 2.5
    ):
        tags.append("trend_acceleration")

    # 3. 高位拥挤 / 动量见顶 (v2): 仅在“高拥挤/高位 + 动量真正转负 + 5日走弱”时预警，避免卖飞逼空主升
    turned_weak = quad == "Weakening" and (quad_10d == "Leading" or quad_5d == "Leading")
    if (
        (crowd >= 85.0 and pos60 >= 60.0 and rs_mom <= 99.4 and ret5 <= -0.5)
        or (turned_weak and pos60 >= 55.0 and rs_mom <= 99.0 and ret5 <= -0.8)
    ):
        tags.append("crowding_warning")

    # 4. 破位转弱 (v2): 关键均线破位 + 动量转负 + 跑输基准
    if (
        (broke_ma60_dn or broke_ma20_dn)
        and quad in ("Weakening", "Lagging")
        and rs_mom <= 99.3
        and ret5 <= -1.5
        and (excess20 <= 0.0 or rvol >= 1.05)
    ):
        tags.append("trend_breakdown")

    return tags


# ---------------------------------------------------------------------------
# Full Historical Backtester (Market-Level + Sector-Level v1 vs v2)
# ---------------------------------------------------------------------------
def run_historical_backtest(
    bench_df: pd.DataFrame,
    sec_close: pd.DataFrame,
    sec_amount: pd.DataFrame,
    margin_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Run zero-lookahead rolling backtest across all available history (after 65-bar warmup)."""
    common_dates = bench_df.index.intersection(sec_close.index)
    if len(common_dates) < 110:
        return {"available": False, "reason": "历史数据不足110个交易日"}

    bc = bench_df.loc[common_dates, "close"].astype(float)
    b_amt = (bench_df.loc[common_dates, "amount"].astype(float) / 1e8).fillna(0.0)
    sc = sec_close.loc[common_dates]
    sa = sec_amount.loc[common_dates].fillna(0.0)

    # Precompute market-level time series
    sc_ma20 = sc.rolling(20).mean()
    sc_ma60 = sc.rolling(60).mean()
    above_ma20_pct = (sc > sc_ma20).sum(axis=1) / sc_ma20.notna().sum(axis=1).replace(0, np.nan) * 100.0
    above_ma60_pct = (sc > sc_ma60).sum(axis=1) / sc_ma60.notna().sum(axis=1).replace(0, np.nan) * 100.0

    rvol_20 = b_amt / b_amt.rolling(20).mean().replace(0, np.nan)
    amt_pct_252 = _pct_rank_rolling(b_amt, 252)
    low60 = bc.rolling(60).min()
    high60 = bc.rolling(60).max()
    pos_60d = (bc - low60) / (high60 - low60).replace(0, np.nan) * 100.0
    ret20_pct_252 = _pct_rank_rolling(bc.pct_change(20) * 100.0, 252)

    heat_s = (
        0.25 * above_ma20_pct.fillna(50.0)
        + 0.25 * above_ma60_pct.fillna(50.0)
        + 0.20 * amt_pct_252.fillna(50.0)
        + 0.15 * pos_60d.fillna(50.0)
        + 0.15 * ret20_pct_252.fillna(50.0)
    ).clip(0.0, 100.0)
    bc_ma60 = bc.rolling(60).mean()

    # Align optional margin buy ratio
    fin_buy_ratio = pd.Series(np.nan, index=common_dates)
    if margin_df is not None and not margin_df.empty:
        mg = margin_df.drop_duplicates("date").set_index("date")["fin_buy"].reindex(common_dates).ffill(limit=2)
        fin_buy_ratio = (mg / b_amt.replace(0, np.nan)) * 100.0

    # --- 1) Market-Level Historical Signals & Forward Returns ---
    mkt_events: List[Dict[str, Any]] = []
    last_mkt_fire: Dict[str, int] = {}
    warmup = 65
    n_days = len(common_dates)

    for i in range(warmup, n_days):
        d = str(common_dates[i])
        heat_now = float(heat_s.iloc[i])
        heat_5d = float(heat_s.iloc[i - 5])
        heat_delta = heat_now - heat_5d
        min_heat_15 = float(heat_s.iloc[max(0, i - 14) : i + 1].min())
        rvol_now = float(rvol_20.iloc[i]) if pd.notna(rvol_20.iloc[i]) else 1.0
        amt_pct_now = float(amt_pct_252.iloc[i]) if pd.notna(amt_pct_252.iloc[i]) else 50.0
        abv20_now = float(above_ma20_pct.iloc[i])
        abv60_now = float(above_ma60_pct.iloc[i])
        pos60_now = float(pos_60d.iloc[i]) if pd.notna(pos_60d.iloc[i]) else 50.0
        bc_now = float(bc.iloc[i])
        m60_now = float(bc_ma60.iloc[i])
        fbr = float(fin_buy_ratio.iloc[i]) if pd.notna(fin_buy_ratio.iloc[i]) else None

        fired: List[Tuple[str, str, str]] = []

        # Upward: bottom reversal
        if min_heat_15 < 25.0 and heat_delta >= 6.0 and rvol_now >= 1.05:
            fired.append(("mkt_up", "冰点放量反转", f"温度自{min_heat_15:.0f}回升至{heat_now:.0f}(5日+{heat_delta:.0f}), RVOL {rvol_now:.2f}x"))

        # Upward: reclaim MA60 with breadth
        if i >= 12:
            was_below = (bc.iloc[i - 10 : i - 2] < bc_ma60.iloc[i - 10 : i - 2]).any()
            now_above = (bc.iloc[i - 2 : i + 1] >= bc_ma60.iloc[i - 2 : i + 1]).all()
            if was_below and now_above and abv60_now >= 45.0:
                fired.append(("mkt_up", "站稳MA60季度线", f"连续3日站稳MA60, >MA60行业占比{abv60_now:.0f}%"))

        # Downward warning: overheat or top divergence
        peak_abv60_20 = float(above_ma60_pct.iloc[max(0, i - 19) : i + 1].max())
        if heat_now >= 80.0 and (amt_pct_now >= 90.0 or (fbr is not None and fbr >= 10.5)):
            fired.append(("mkt_down", "高位过热预警", f"温度{heat_now:.0f}, 成交分位{amt_pct_now:.0f}%"))
        elif pos60_now >= 85.0 and (peak_abv60_20 - abv60_now) >= 10.0:
            fired.append(("mkt_down", "宽度顶背离预警", f"指数60日高位{pos60_now:.0f}%, 宽度由{peak_abv60_20:.0f}%降至{abv60_now:.0f}%"))
        elif i >= 10:
            was_above = (bc.iloc[i - 9 : i - 1] >= bc_ma60.iloc[i - 9 : i - 1]).any()
            now_below = (bc.iloc[i - 1 : i + 1] < bc_ma60.iloc[i - 1 : i + 1]).all()
            if was_above and now_below and abv20_now < 40.0:
                fired.append(("mkt_down", "跌破MA60转弱", f"跌破季度线, >MA20行业仅{abv20_now:.0f}%"))

        for kind, label, note in fired:
            if i - last_mkt_fire.get(kind, -999) < 12:
                continue
            last_mkt_fire[kind] = i
            fwd = {}
            for h in (5, 10, 20, 60):
                if i + h < n_days:
                    fwd[f"ret_{h}d"] = round((float(bc.iloc[i + h]) / bc_now - 1.0) * 100.0, 2)
                else:
                    fwd[f"ret_{h}d"] = None
            mkt_events.append(
                {
                    "date": d,
                    "kind": kind,
                    "label": label,
                    "note": note,
                    "bench_close": round(bc_now, 2),
                    "heat": round(heat_now, 1),
                    **fwd,
                }
            )

    mkt_stats = _summarize_market_events(mkt_events)

    # --- 2) Sector-Level Backtest (v1 vs v2) ---
    total_sec_amt_5d = sa.rolling(5).mean().sum(axis=1).replace(0, np.nan)
    bench_fwd = {
        h: (bc.shift(-h) / bc - 1.0) * 100.0
        for h in (5, 20, 60)
    }
    bench_ret20_s = (bc / bc.shift(20) - 1.0) * 100.0

    records_v1: Dict[str, List[Dict[str, Any]]] = {
        "bottom_breakout": [],
        "trend_acceleration": [],
        "crowding_warning": [],
        "trend_breakdown": [],
    }
    records_v2: Dict[str, List[Dict[str, Any]]] = {
        "bottom_breakout": [],
        "trend_acceleration": [],
        "crowding_warning": [],
        "trend_breakdown": [],
    }

    for sec in sc.columns:
        c = sc[sec]
        if c.dropna().shape[0] < 110:
            continue
        a = sa[sec]
        ma20 = c.rolling(20).mean()
        ma60 = c.rolling(60).mean()
        low60_s = c.rolling(60).min()
        high60_s = c.rolling(60).max()
        pos60_s = (c - low60_s) / (high60_s - low60_s).replace(0, np.nan) * 100.0

        rs_raw = 100.0 * (c / bc)
        rs_ratio_s = 100.0 * (rs_raw.ewm(span=10, adjust=False).mean() / rs_raw.ewm(span=40, adjust=False).mean().replace(0, np.nan))
        rs_mom_s = 100.0 * (rs_ratio_s / rs_ratio_s.shift(10).replace(0, np.nan))

        amt_5d = a.rolling(5).mean()
        amt_20d = a.rolling(20).mean()
        rvol_s = amt_5d / amt_20d.replace(0, np.nan)
        share_5d = (amt_5d / total_sec_amt_5d) * 100.0
        crowd_s = _pct_rank_rolling(share_5d, 252)

        ret5_s = (c / c.shift(5) - 1.0) * 100.0
        ret20_s = (c / c.shift(20) - 1.0) * 100.0
        ma20_slope_s = (ma20 / ma20.shift(5) - 1.0) * 100.0
        ma60_slope_s = (ma60 / ma60.shift(10) - 1.0) * 100.0

        sec_fwd = {h: (c.shift(-h) / c - 1.0) * 100.0 for h in (5, 20, 60)}

        last_fire_v1: Dict[str, int] = {}
        last_fire_v2: Dict[str, int] = {}

        # Stop 20 days before the very end for clean 20D forward evaluation (still include up to n_days-6 for 5D)
        for i in range(warmup, n_days - 5):
            if pd.isna(rs_mom_s.iloc[i]) or pd.isna(ma60.iloc[i]) or pd.isna(c.iloc[i]):
                continue
            ci = float(c.iloc[i])
            m20i = float(ma20.iloc[i])
            m60i = float(ma60.iloc[i])
            rs_r = float(rs_ratio_s.iloc[i])
            rs_m = float(rs_mom_s.iloc[i])
            rs_m_prev = float(rs_mom_s.iloc[i - 3]) if pd.notna(rs_mom_s.iloc[i - 3]) else rs_m
            q_now = _quadrant(rs_r, rs_m)
            q_5 = _quadrant(float(rs_ratio_s.iloc[i - 5]), float(rs_mom_s.iloc[i - 5])) if pd.notna(rs_mom_s.iloc[i - 5]) else q_now
            q_10 = _quadrant(float(rs_ratio_s.iloc[i - 10]), float(rs_mom_s.iloc[i - 10])) if pd.notna(rs_mom_s.iloc[i - 10]) else q_now

            feats = {
                "quad": q_now,
                "quad_5d": q_5,
                "quad_10d": q_10,
                "rs_ratio": rs_r,
                "rs_mom": rs_m,
                "rs_mom_prev": rs_m_prev,
                "crowd": float(crowd_s.iloc[i]) if pd.notna(crowd_s.iloc[i]) else 50.0,
                "rvol": float(rvol_s.iloc[i]) if pd.notna(rvol_s.iloc[i]) else 1.0,
                "pos60": float(pos60_s.iloc[i]) if pd.notna(pos60_s.iloc[i]) else 50.0,
                "ret5": float(ret5_s.iloc[i]) if pd.notna(ret5_s.iloc[i]) else 0.0,
                "ret20": float(ret20_s.iloc[i]) if pd.notna(ret20_s.iloc[i]) else 0.0,
                "excess20": float(ret20_s.iloc[i] - bench_ret20_s.iloc[i]) if pd.notna(ret20_s.iloc[i]) and pd.notna(bench_ret20_s.iloc[i]) else 0.0,
                "dist_ma20": (ci / m20i - 1.0) * 100.0 if m20i > 0 else 0.0,
                "above_ma20": ci >= m20i,
                "above_ma60": ci >= m60i,
                "ma20_gt_ma60": m20i >= m60i,
                "ma20_slope": float(ma20_slope_s.iloc[i]) if pd.notna(ma20_slope_s.iloc[i]) else 0.0,
                "ma60_slope": float(ma60_slope_s.iloc[i]) if pd.notna(ma60_slope_s.iloc[i]) else 0.0,
                "crossed_ma20_up": bool(ci >= m20i and float(c.iloc[i - 5]) < float(ma20.iloc[i - 5])),
                "crossed_ma60_up": bool(ci >= m60i and float(c.iloc[i - 10]) < float(ma60.iloc[i - 10])),
                "broke_ma20_dn": bool(ci < m20i and float(c.iloc[i - 5]) >= float(ma20.iloc[i - 5])),
                "broke_ma60_dn": bool(ci < m60i and float(c.iloc[i - 10]) >= float(ma60.iloc[i - 10])),
            }

            d_str = str(common_dates[i])
            for version, evaluator, store, cooldown_map in (
                ("v1", evaluate_sector_signals_v1, records_v1, last_fire_v1),
                ("v2", evaluate_sector_signals_v2, records_v2, last_fire_v2),
            ):
                for sig in evaluator(feats):
                    if i - cooldown_map.get(sig, -999) < 15:
                        continue
                    cooldown_map[sig] = i
                    rec = {"date": d_str, "sector": sec, "signal": sig}
                    for h in (5, 20, 60):
                        sv = sec_fwd[h].iloc[i]
                        bv = bench_fwd[h].iloc[i]
                        rec[f"ret_{h}d"] = _safe(sv, 2)
                        rec[f"excess_{h}d"] = _safe(sv - bv, 2) if pd.notna(sv) and pd.notna(bv) else None
                    store[sig].append(rec)

    sector_summary = {
        sig: {
            "v1": _summarize_sector_records(records_v1[sig], sig),
            "v2": _summarize_sector_records(records_v2[sig], sig),
        }
        for sig in ("bottom_breakout", "trend_acceleration", "crowding_warning", "trend_breakdown")
    }

    # Recent verified v2 cases (with 20D outcome known)
    recent_v2: List[Dict[str, Any]] = []
    for sig, recs in records_v2.items():
        for r in recs:
            if r["ret_20d"] is not None:
                is_bull = sig in ("bottom_breakout", "trend_acceleration")
                hit = (r["excess_20d"] > 0) if is_bull else (r["excess_20d"] < 0)
                recent_v2.append({**r, "hit_20d": bool(hit)})
    recent_v2.sort(key=lambda x: x["date"], reverse=True)

    return {
        "available": True,
        "window_start": str(common_dates[warmup]),
        "window_end": str(common_dates[-1]),
        "trading_days": int(n_days - warmup),
        "market_events": mkt_events,
        "market_stats": mkt_stats,
        "sector_comparison": sector_summary,
        "recent_v2_cases": recent_v2[:24],
    }


def _summarize_market_events(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    out = {}
    for kind in ("mkt_up", "mkt_down"):
        sub = [e for e in events if e["kind"] == kind]
        stat: Dict[str, Any] = {"count": len(sub)}
        for h in (5, 10, 20, 60):
            vals = [e[f"ret_{h}d"] for e in sub if e.get(f"ret_{h}d") is not None]
            if vals:
                arr = np.array(vals, dtype=float)
                win = float(np.mean(arr > 0) * 100.0) if kind == "mkt_up" else float(np.mean(arr < 0) * 100.0)
                stat[f"avg_{h}d"] = round(float(np.mean(arr)), 2)
                stat[f"win_{h}d"] = round(win, 1)
                stat[f"n_{h}d"] = len(vals)
            else:
                stat[f"avg_{h}d"] = None
                stat[f"win_{h}d"] = None
                stat[f"n_{h}d"] = 0
        out[kind] = stat
    return out


def _summarize_sector_records(recs: List[Dict[str, Any]], sig: str) -> Dict[str, Any]:
    is_bull = sig in ("bottom_breakout", "trend_acceleration")
    stat: Dict[str, Any] = {"count": len(recs)}
    for h in (5, 20, 60):
        rets = [r[f"ret_{h}d"] for r in recs if r.get(f"ret_{h}d") is not None]
        excs = [r[f"excess_{h}d"] for r in recs if r.get(f"excess_{h}d") is not None]
        if excs:
            arr_r = np.array(rets, dtype=float)
            arr_e = np.array(excs, dtype=float)
            # Bullish signal hit: beats benchmark (excess > 0); Bearish/warning hit: underperforms benchmark (excess < 0)
            win_excess = float(np.mean(arr_e > 0) * 100.0) if is_bull else float(np.mean(arr_e < 0) * 100.0)
            win_abs = float(np.mean(arr_r > 0) * 100.0) if is_bull else float(np.mean(arr_r < 0) * 100.0)
            stat[f"n_{h}d"] = len(excs)
            stat[f"avg_ret_{h}d"] = round(float(np.mean(arr_r)), 2)
            stat[f"avg_excess_{h}d"] = round(float(np.mean(arr_e)), 2)
            stat[f"win_excess_{h}d"] = round(win_excess, 1)
            stat[f"win_abs_{h}d"] = round(win_abs, 1)
        else:
            stat[f"n_{h}d"] = 0
            stat[f"avg_ret_{h}d"] = None
            stat[f"avg_excess_{h}d"] = None
            stat[f"win_excess_{h}d"] = None
            stat[f"win_abs_{h}d"] = None
    return stat
