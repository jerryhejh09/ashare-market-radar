"""Market-level & dual-lens sector analytics (THS 90 + Shenwan L1 31),
macro leverage/HSGT indicators, leader-stock resonance, and historical backtesting.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .backtest import (
    _pct_rank_rolling,
    _quadrant,
    evaluate_sector_signals_v2,
    run_historical_backtest,
)
from .behavioral import compute_trader_feel
from .config import BENCHMARK_SYMBOL, INDICES
from .database import MarketDatabase
from .narrative import build_analysis_report


def _safe_float(val: Any, ndigits: int = 2, default: Optional[float] = None) -> Optional[float]:
    if val is None or (isinstance(val, (float, np.floating)) and (np.isnan(val) or np.isinf(val))):
        return default
    try:
        return round(float(val), ndigits)
    except (ValueError, TypeError):
        return default


QUADRANT_CN = {
    "Leading": "领涨",
    "Weakening": "转弱",
    "Lagging": "落后",
    "Improving": "改善",
}

SIGNAL_CN = {
    "bottom_breakout": "底部启动",
    "trend_acceleration": "趋势突破",
    "crowding_warning": "拥挤预警",
    "trend_breakdown": "破位转弱",
}


def run_full_analysis(db: MarketDatabase, include_backtest: bool = True) -> Dict[str, Any]:
    """Compute complete market, macro, dual-lens sector, leader resonance, and backtest payload."""
    idx_df = db.load_indices_daily()
    sec_df = db.load_sectors_daily()
    snap_df = db.load_latest_snapshot()
    sw_meta_df = db.load_sw_meta()
    sw_daily_df = db.load_sw_daily()
    margin_df = db.load_margin_daily()
    hsgt_df = db.load_hsgt_daily()
    leader_df = db.load_leader_stocks_daily()

    if idx_df.empty or sec_df.empty:
        raise RuntimeError("Database is empty. Please run data fetch first.")

    bench_df = (
        idx_df[idx_df["symbol"] == BENCHMARK_SYMBOL]
        .sort_values("date")
        .drop_duplicates("date")
        .set_index("date")
    )
    if bench_df.empty:
        raise RuntimeError(f"Benchmark {BENCHMARK_SYMBOL} missing in database.")

    latest_date = str(bench_df.index[-1])

    # Pivot THS 90 sectors
    sec_df = sec_df[sec_df["date"] <= latest_date].copy()
    sec_close = sec_df.pivot_table(index="date", columns="sector", values="close", aggfunc="last").sort_index()
    sec_open_raw = sec_df.pivot_table(index="date", columns="sector", values="open", aggfunc="last").sort_index()
    sec_high_raw = sec_df.pivot_table(index="date", columns="sector", values="high", aggfunc="last").sort_index()
    sec_low_raw = sec_df.pivot_table(index="date", columns="sector", values="low", aggfunc="last").sort_index()
    sec_amount = sec_df.pivot_table(index="date", columns="sector", values="amount", aggfunc="last").sort_index()
    valid_secs = [c for c in sec_close.columns if sec_close[c].dropna().shape[0] >= 65]
    sec_close = sec_close[valid_secs].ffill(limit=3)
    sec_open = sec_open_raw.reindex(columns=valid_secs).combine_first(sec_close)
    sec_high = sec_high_raw.reindex(columns=valid_secs).combine_first(sec_close)
    sec_low = sec_low_raw.reindex(columns=valid_secs).combine_first(sec_close)
    sec_amount = sec_amount[valid_secs].fillna(0.0)

    # 1. Market + Macro (Margin & HSGT)
    market_info = _compute_market_analysis(
        idx_df, bench_df, sec_close, snap_df, margin_df, hsgt_df, latest_date
    )

    # 2. THS 90 Fine-Grained Sectors + 90D Drilldown Histories + Top-Trader Behavioral Feel
    sectors_list, sector_signals, sector_histories = _compute_sector_universe(
        bench_df=bench_df,
        sec_close=sec_close,
        sec_amount=sec_amount,
        snap_df=snap_df,
        sw_meta_df=None,
    )
    trader_feel = compute_trader_feel(
        bench_df=bench_df,
        sec_close=sec_close,
        sec_open=sec_open,
        sec_high=sec_high,
        sec_low=sec_low,
        sec_amount=sec_amount,
        snap_df=snap_df,
        sectors_list=sectors_list,
        include_backtest=include_backtest,
    )
    _attach_behavioral_fields(sectors_list, trader_feel.pop("sector_tags_map", {}))

    # 3. Shenwan L1 31 Industries (with PE/PB/Dividend) + 90D Drilldown Histories + Behavioral Feel
    sw_sectors: List[Dict[str, Any]] = []
    sw_signals: Dict[str, List[Dict[str, Any]]] = {
        "bottom_breakout": [],
        "trend_acceleration": [],
        "crowding_warning": [],
        "trend_breakdown": [],
    }
    sw_histories: Dict[str, Any] = {}
    sw_trader_feel: Dict[str, Any] = {"available": False}
    sw_latest_date: Optional[str] = None

    if not sw_daily_df.empty:
        sw_daily_df = sw_daily_df[sw_daily_df["date"] <= latest_date].copy()
        sw_latest_date = str(sw_daily_df["date"].max())
        sw_close = sw_daily_df.pivot_table(index="date", columns="sector", values="close", aggfunc="last").sort_index()
        sw_open_raw = sw_daily_df.pivot_table(index="date", columns="sector", values="open", aggfunc="last").sort_index()
        sw_high_raw = sw_daily_df.pivot_table(index="date", columns="sector", values="high", aggfunc="last").sort_index()
        sw_low_raw = sw_daily_df.pivot_table(index="date", columns="sector", values="low", aggfunc="last").sort_index()
        sw_amount = sw_daily_df.pivot_table(index="date", columns="sector", values="amount", aggfunc="last").sort_index()
        valid_sw = [c for c in sw_close.columns if sw_close[c].dropna().shape[0] >= 65]
        if valid_sw:
            sw_close = sw_close[valid_sw].ffill(limit=3)
            sw_open = sw_open_raw.reindex(columns=valid_sw).combine_first(sw_close)
            sw_high = sw_high_raw.reindex(columns=valid_sw).combine_first(sw_close)
            sw_low = sw_low_raw.reindex(columns=valid_sw).combine_first(sw_close)
            sw_amount = sw_amount[valid_sw].fillna(0.0)
            sw_sectors, sw_signals, sw_histories = _compute_sector_universe(
                bench_df=bench_df,
                sec_close=sw_close,
                sec_amount=sw_amount,
                snap_df=pd.DataFrame(),
                sw_meta_df=sw_meta_df,
            )
            sw_trader_feel = compute_trader_feel(
                bench_df=bench_df,
                sec_close=sw_close,
                sec_open=sw_open,
                sec_high=sw_high,
                sec_low=sw_low,
                sec_amount=sw_amount,
                snap_df=pd.DataFrame(),
                sectors_list=sw_sectors,
                include_backtest=include_backtest,
            )
            _attach_behavioral_fields(sw_sectors, sw_trader_feel.pop("sector_tags_map", {}))

    # 4. Leader-Stock Resonance Linkage (for THS sectors)
    leader_linkage = _compute_leader_linkage(sectors_list, sector_signals, leader_df)

    # 5. Historical Backtest (Market-level + Sector v1 vs v2)
    backtest_info = (
        run_historical_backtest(bench_df, sec_close, sec_amount, margin_df)
        if include_backtest
        else {"available": False}
    )

    quad_counts = {"Leading": 0, "Improving": 0, "Weakening": 0, "Lagging": 0}
    for s in sectors_list:
        if s["quadrant"] in quad_counts:
            quad_counts[s["quadrant"]] += 1

    sw_quad_counts = {"Leading": 0, "Improving": 0, "Weakening": 0, "Lagging": 0}
    for s in sw_sectors:
        if s["quadrant"] in sw_quad_counts:
            sw_quad_counts[s["quadrant"]] += 1

    # 6. Top-Tier Hotspot Sectors (Heat Score 0-100, Duration/Lifecycle, Sector Leaders)
    top_tier_hotspots = _compute_top_tier_hotspots(
        bench_df=bench_df,
        sec_close=sec_close,
        sectors_list=sectors_list,
        leader_linkage=leader_linkage,
        top_n=8,
    )
    sw_top_tier_hotspots: List[Dict[str, Any]] = []
    if sw_sectors and not sw_daily_df.empty:
        sw_top_tier_hotspots = _compute_top_tier_hotspots(
            bench_df=bench_df,
            sec_close=sw_close,
            sectors_list=sw_sectors,
            leader_linkage=[],
            top_n=6,
        )

    result = {
        "trade_date": latest_date,
        "sw_latest_date": sw_latest_date,
        "sector_count": len(sectors_list),
        "sw_sector_count": len(sw_sectors),
        "quadrant_counts": quad_counts,
        "sw_quadrant_counts": sw_quad_counts,
        "market": market_info,
        "sectors": sectors_list,
        "sector_signals": sector_signals,
        "sector_histories": sector_histories,
        "trader_feel": trader_feel,
        "top_tier_hotspots": top_tier_hotspots,
        "unified_sector_board": _build_unified_sector_board(
            sectors_list, sector_signals, trader_feel, leader_linkage
        ),
        "sw_sectors": sw_sectors,
        "sw_signals": sw_signals,
        "sw_histories": sw_histories,
        "sw_trader_feel": sw_trader_feel,
        "sw_top_tier_hotspots": sw_top_tier_hotspots,
        "sw_unified_sector_board": _build_unified_sector_board(
            sw_sectors, sw_signals, sw_trader_feel, []
        ),
        "leader_linkage": leader_linkage,
        "backtest": backtest_info,
    }
    result["analysis_report"] = build_analysis_report(result)
    result["market_cockpit"] = _build_market_cockpit(result)
    return result


def _build_market_cockpit(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build the unified Layer-1 30-second Market Decision Cockpit."""
    m = payload["market"]
    mac = m.get("macro", {})
    ki = m.get("kpi_insights", {})
    tf = payload.get("trader_feel", {})
    brk = tf.get("breakout_thermometer", {}) if tf.get("available") else {}
    bt = payload.get("backtest", {})
    indices = {x["symbol"]: x for x in m.get("indices", [])}
    bench = indices.get(BENCHMARK_SYMBOL, {})

    dist60 = float(bench.get("dist_ma60") or 0.0)
    close_now = float(bench.get("close") or 5000.0)
    ma60_lvl = round(close_now / (1.0 + dist60 / 100.0), 1) if dist60 != -100 else close_now
    abv60 = float(m.get("above_ma60_pct") or 0.0)
    heat = float(m.get("heat_score") or 50.0)
    delta5 = float(m.get("heat_delta_5d") or 0.0)

    # Position & Stance traffic light
    if heat >= 80:
        pos_range, stance, stance_cls = "40% ~ 55%（降仓锁盈）", "高位过热 · 警惕分歧", "warning"
    elif dist60 >= 0 and abv60 >= 50:
        pos_range, stance, stance_cls = "65% ~ 85%（右侧进攻）", "多头趋势 · 顺势主攻", "bullish"
    elif dist60 < -1.5 and heat < 40 and delta5 >= 5.0:
        pos_range, stance, stance_cls = "30% ~ 50%（左侧试探）", "冰点反抽 · 控仓低吸", "cool"
    elif dist60 < -2.0 and abv60 < 25:
        pos_range, stance, stance_cls = "15% ~ 35%（防守控仓）", "中期偏弱 · 耐心磨底", "bearish"
    else:
        pos_range, stance, stance_cls = "45% ~ 65%（中性轮动）", "区间震荡 · 高抛低吸", "neutral"

    # Breakout chase light
    brk_score = brk.get("score")
    brk_false = brk.get("false_breakout_rate")
    if brk_score is not None and (brk_score <= 38 or (brk_false is not None and brk_false >= 58)):
        chase_light = f"🔴 严禁追高（突破温度 {brk_score}分 · 假突破 {brk_false}%）"
        chase_cls = "bearish"
    elif brk_score is not None and brk_score >= 60 and (brk_false is None or brk_false <= 40):
        chase_light = f"🟢 可顺势追突破（突破温度 {brk_score}分 · 假突破仅 {brk_false}%）"
        chase_cls = "bullish"
    elif brk_score is not None:
        chase_light = f"🟡 谨慎追强 · 买分歧（突破温度 {brk_score}分 · 假突破 {brk_false}%）"
        chase_cls = "warning"
    else:
        chase_light = "⚪ 近期突破样本稀少 · 以低吸为主"
        chase_cls = "neutral"

    # Key defense floor from latest bottom event or 20D low
    mkt_events = bt.get("market_events", []) if bt.get("available") else []
    up_events = [e for e in mkt_events if e.get("kind") == "mkt_up"]
    if up_events:
        cut_lvl = float(up_events[-1]["bench_close"])
        cut_date = str(up_events[-1]["date"])
    else:
        h_close = [x for x in (m.get("history", {}).get("bench_close") or [])[-20:] if x is not None]
        cut_lvl = float(min(h_close)) if h_close else round(close_now * 0.96, 1)
        cut_date = "近20日低点"
    cut_dist = round((cut_lvl / close_now - 1.0) * 100.0, 2) if close_now > 0 else 0.0
    add_dist = round((ma60_lvl / close_now - 1.0) * 100.0, 2) if close_now > 0 else 0.0

    # Capital flow summary
    chg5 = mac.get("fin_balance_chg_5d")
    n_adv = mac.get("north_adv_ratio")
    if chg5 is not None and chg5 > 100 and (n_adv is not None and n_adv < 40):
        cap_verdict, cap_cls = "活跃杠杆抢跑 · 外资配置观望", "warning"
    elif chg5 is not None and chg5 > 0 and (n_adv is not None and n_adv >= 50):
        cap_verdict, cap_cls = "内外资金正向共振", "bullish"
    elif chg5 is not None and chg5 < -100:
        cap_verdict, cap_cls = "杠杆资金撤退 · 承接偏弱", "bearish"
    else:
        cap_verdict, cap_cls = "存量结构腾挪", "neutral"

    headline = (payload.get("analysis_report") or {}).get("headline") or m.get("regime_tag")

    return {
        "headline": headline,
        "position_range": pos_range,
        "stance": stance,
        "stance_cls": stance_cls,
        "chase_light": chase_light,
        "chase_cls": chase_cls,
        "key_levels": {
            "bench_name": "中证全指",
            "bench_close": round(close_now, 2),
            "bench_ret_1d": bench.get("ret_1d"),
            "bench_ret_5d": bench.get("ret_5d"),
            "add_level": ma60_lvl,
            "add_dist_pct": add_dist,
            "add_cond": "连续3日站稳MA60 且 >MA60行业占比修复突破 35%→50%",
            "cut_level": round(cut_lvl, 1),
            "cut_dist_pct": cut_dist,
            "cut_date": cut_date,
            "cut_cond": "跌破此位且两融5日转流出、温度跌回<15则确认下跌中继",
        },
        "capital": {
            "verdict": cap_verdict,
            "verdict_cls": cap_cls,
            "amount_yi": m.get("amount_yi"),
            "rvol_20": m.get("rvol_20"),
            "amount_pct": m.get("amount_pct_252"),
            "fin_balance": mac.get("fin_balance"),
            "fin_chg_5d": chg5,
            "fin_buy_ratio": mac.get("fin_buy_ratio"),
            "fin_pct": (ki.get("margin", {}).get("stats") or {}).get("pct"),
            "guar_ratio": mac.get("avg_guarantee_ratio"),
            "north_adv": n_adv,
            "south_1d": mac.get("south_net_1d"),
            "south_20d": mac.get("south_net_20d"),
        },
        "styles": m.get("styles", []),
        "quick_metrics": {
            "heat_score": m.get("heat_score"),
            "heat_delta_5d": m.get("heat_delta_5d"),
            "heat_zone": m.get("heat_zone"),
            "heat_pct": (ki.get("heat", {}).get("stats") or {}).get("pct"),
            "above_ma60_pct": m.get("above_ma60_pct"),
            "above_ma20_pct": m.get("above_ma20_pct"),
            "breadth_pct": (ki.get("breadth", {}).get("stats") or {}).get("pct"),
            "adv_ratio": m.get("adv_ratio"),
            "up_stocks": m.get("up_stocks"),
            "down_stocks": m.get("down_stocks"),
        },
    }


def _build_unified_sector_board(
    sectors_list: List[Dict[str, Any]],
    sector_signals: Dict[str, List[Dict[str, Any]]],
    trader_feel: Dict[str, Any],
    leader_linkage: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Merge inflection radar + down-day resilience + VP divergence into 4 deduplicated columns."""
    sec_map = {s["sector"]: s for s in sectors_list}
    leader_map = {x["sector"]: x for x in leader_linkage}
    ddr = (trader_feel or {}).get("down_day_resilience", {}) if (trader_feel or {}).get("available") else {}
    vpd = (trader_feel or {}).get("volume_price_divergence", {}) if (trader_feel or {}).get("available") else {}

    def _merge(entries: List[Tuple[str, str, float, str]], limit: int = 8) -> List[Dict[str, Any]]:
        grouped: Dict[str, Dict[str, Any]] = {}
        for sec, badge, score, reason in entries:
            s = sec_map.get(sec)
            if not s:
                continue
            if sec not in grouped:
                lm = leader_map.get(sec, {})
                grouped[sec] = {
                    "sector": sec,
                    "badges": [badge],
                    "score": score,
                    "reasons": [reason] if reason else [],
                    "ret_5d": s.get("ret_5d"),
                    "ret_20d": s.get("ret_20d"),
                    "crowding_pct": s.get("crowding_pct"),
                    "quadrant_cn": s.get("quadrant_cn"),
                    "lead_stock": s.get("lead_stock") or lm.get("lead_stock") or "",
                    "lead_resonance": lm.get("resonance", ""),
                    "pe_ttm": s.get("pe_ttm"),
                }
            else:
                if badge not in grouped[sec]["badges"]:
                    grouped[sec]["badges"].append(badge)
                    grouped[sec]["score"] += 15.0  # Resonance bonus for multi-signal confluence
                grouped[sec]["score"] = max(grouped[sec]["score"], score)
                if reason and reason not in grouped[sec]["reasons"]:
                    grouped[sec]["reasons"].append(reason)
        items = sorted(grouped.values(), key=lambda x: x["score"], reverse=True)[:limit]
        for it in items:
            it["reason"] = " ｜ ".join(it["reasons"][:2])
        return items

    # 1. 🌱 启动 / 潜伏
    launch_entries: List[Tuple[str, str, float, str]] = []
    for x in sector_signals.get("bottom_breakout", []):
        launch_entries.append((x["sector"], "🌱 底部启动", float(x.get("score", 60)) + 20.0, x.get("reason", "")))
    for x in (ddr.get("leaders_offensive") or [])[:6]:
        launch_entries.append((x["sector"], "🛡️ 大跌潜龙", float(x.get("score", 40)), f"大跌均超额+{x.get('avg_excess')}% · {x.get('buck_str')}"))
    for x in (vpd.get("stabilization") or [])[:5]:
        launch_entries.append((x["sector"], "🟢 缩量锁仓", float(x.get("score", 35)), x.get("reason", "")))

    # 2. 🚀 主升 / 领涨
    leading_entries: List[Tuple[str, str, float, str]] = []
    for x in sector_signals.get("trend_acceleration", []):
        leading_entries.append((x["sector"], "🚀 趋势加速", float(x.get("score", 70)) + 20.0, x.get("reason", "")))
    for s in sectors_list:
        if s.get("quadrant") == "Leading" and (s.get("ret_20d") or 0) > 0:
            leading_entries.append((s["sector"], "🔴 RRG领涨", float(s.get("rs_ratio", 100)) - 50.0, f"RS强弱{s.get('rs_ratio')} / 动量{s.get('rs_mom')} · 拥挤度{s.get('crowding_pct')}%"))

    # 3. ⚠️ 见顶 / 滞涨预警
    warning_entries: List[Tuple[str, str, float, str]] = []
    for x in sector_signals.get("crowding_warning", []):
        warning_entries.append((x["sector"], "⚠️ 高位拥挤", float(x.get("score", 60)) + 15.0, x.get("reason", "")))
    for x in (vpd.get("stall") or [])[:6]:
        warning_entries.append((x["sector"], "🔴 放量滞涨", float(x.get("score", 50)), x.get("reason", "")))
    for x in (ddr.get("defensive_shields") or [])[:4]:
        if float(x.get("crowding_pct") or 0) >= 85.0:
            warning_entries.append((x["sector"], "🛡️ 抱团拥挤", float(x.get("crowding_pct", 85)) * 0.5, f"拥挤度{x.get('crowding_pct')}%高危区，大盘企稳防抽血"))

    # 4. 📉 破位规避
    avoid_entries: List[Tuple[str, str, float, str]] = []
    for x in sector_signals.get("trend_breakdown", []):
        avoid_entries.append((x["sector"], "📉 破位转弱", float(x.get("score", 60)) + 20.0, x.get("reason", "")))
    for x in (ddr.get("catchdown_warnings") or [])[:5]:
        avoid_entries.append((x["sector"], "⚠️ 抗跌转补跌", float(x.get("score", 45)), f"前期抗跌但均线破位，警惕补跌"))

    return {
        "launch": _merge(launch_entries, limit=8),
        "leading": _merge(leading_entries, limit=8),
        "warning": _merge(warning_entries, limit=8),
        "avoid": _merge(avoid_entries, limit=8),
    }


def _compute_top_tier_hotspots(
    bench_df: pd.DataFrame,
    sec_close: pd.DataFrame,
    sectors_list: List[Dict[str, Any]],
    leader_linkage: List[Dict[str, Any]],
    top_n: int = 8,
) -> List[Dict[str, Any]]:
    """Identify Top-Tier Hotspot Sectors with 4-factor Heat Score (0-100),
    trend/RS duration, lifecycle stage, and leader stock resonance.
    """
    if not sectors_list:
        return []

    common_dates = bench_df.index.intersection(sec_close.index)
    bc = bench_df.loc[common_dates, "close"].astype(float)
    b_ret1 = bc.pct_change(1) * 100.0
    sc = sec_close.loc[common_dates]
    leader_map = {x["sector"]: x for x in leader_linkage}

    # Build cross-sectional DataFrame for clean percentile ranking across all sectors
    df = pd.DataFrame(sectors_list).set_index("sector")
    if df.empty:
        return []

    # Duration metrics per sector
    streak_ma20: Dict[str, int] = {}
    streak_rs_mom: Dict[str, int] = {}
    beat_days_20d: Dict[str, int] = {}

    for sec in df.index:
        if sec not in sc.columns:
            streak_ma20[sec] = 0
            streak_rs_mom[sec] = 0
            beat_days_20d[sec] = 0
            continue
        c = sc[sec].dropna()
        if len(c) < 30:
            streak_ma20[sec] = 0
            streak_rs_mom[sec] = 0
            beat_days_20d[sec] = 0
            continue

        ma20 = c.rolling(20).mean()
        above_arr = (c >= ma20).to_numpy(dtype=bool)
        st20 = 0
        for v in reversed(above_arr):
            if v:
                st20 += 1
            else:
                break
        streak_ma20[sec] = st20

        # Consecutive days with RS-Mom >= 100
        b_al = bc.reindex(c.index).ffill()
        rs_raw = 100.0 * (c / b_al)
        rs_r = 100.0 * (rs_raw.ewm(span=10, adjust=False).mean() / rs_raw.ewm(span=40, adjust=False).mean().replace(0, np.nan))
        rs_m = 100.0 * (rs_r / rs_r.shift(10).replace(0, np.nan))
        rsm_arr = (rs_m >= 100.0).fillna(False).to_numpy(dtype=bool)
        st_rs = 0
        for v in reversed(rsm_arr):
            if v:
                st_rs += 1
            else:
                break
        streak_rs_mom[sec] = st_rs

        # Days beating benchmark in last 20 trading days
        s_r1 = c.pct_change(1) * 100.0
        b_r1 = b_ret1.reindex(c.index).fillna(0.0)
        beat_days_20d[sec] = int((s_r1.tail(20) > b_r1.tail(20)).sum())

    # Cross-sectional percentile ranks (0-100)
    def _cs_pct(col: str) -> pd.Series:
        s = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
        return s.rank(pct=True) * 100.0

    mom_score = 0.45 * _cs_pct("ret_5d") + 0.55 * _cs_pct("excess_20d")
    fund_score = 0.50 * _cs_pct("rvol_5_20") + 0.50 * _cs_pct("amount_yi")

    quad_bonus = df["quadrant"].map({"Leading": 95.0, "Improving": 82.0, "Weakening": 45.0, "Lagging": 20.0}).fillna(30.0)
    trend_score = 0.55 * _cs_pct("rs_mom") + 0.45 * quad_bonus

    dur_days_s = pd.Series({sec: max(streak_ma20[sec], streak_rs_mom[sec]) for sec in df.index})
    # Ideal persistence curve: 1-3d warming, 5-20d peak main wave, >35d slightly penalized for fatigue
    dur_score = dur_days_s.apply(
        lambda d: 25.0 if d == 0 else (min(100.0, 40.0 + d * 4.5) if d <= 15 else (95.0 if d <= 30 else max(60.0, 95.0 - (d - 30) * 1.2)))
    )

    heat_total = (0.35 * mom_score + 0.25 * fund_score + 0.25 * trend_score + 0.15 * dur_score).clip(0.0, 100.0)

    ranked_secs = heat_total.sort_values(ascending=False).index.tolist()[:top_n]
    out: List[Dict[str, Any]] = []

    for rank, sec in enumerate(ranked_secs, 1):
        row = df.loc[sec]
        heat = round(float(heat_total.loc[sec]), 1)
        st_ma = streak_ma20[sec]
        st_rs = streak_rs_mom[sec]
        dur = max(st_ma, st_rs)
        b20 = beat_days_20d[sec]
        crowd = float(row.get("crowding_pct") or 50.0)
        quad = str(row.get("quadrant") or "Lagging")
        quad_cn = str(row.get("quadrant_cn") or "落后")

        # Lifecycle stage based on duration & quadrant
        if quad == "Weakening" or (dur >= 30 and crowd >= 85):
            stage, stage_cls = "⚠️ 成熟钝化 / 防分歧", "warning"
        elif dur <= 5:
            stage, stage_cls = "🌱 萌芽启动期", "cool"
        elif dur <= 15:
            stage, stage_cls = "🚀 主升发酵期", "bullish"
        elif dur <= 35:
            stage, stage_cls = "🔥 成熟强势期", "warning"
        else:
            stage, stage_cls = "⏳ 长周期老主线", "neutral"

        # Tier classification
        if heat >= 76.0 and dur >= 4 and crowd < 88.0 and quad in ("Leading", "Improving"):
            tier, tier_cls = "🏆 T0 核心主线", "bullish"
        elif heat >= 65.0 and quad in ("Leading", "Improving"):
            tier, tier_cls = "🔥 T1 强势热点", "cool"
        elif quad == "Weakening" or crowd >= 88.0:
            tier, tier_cls = "⚡ T2 拥挤老热点", "warning"
        else:
            tier, tier_cls = "👀 T2 升温观察", "neutral"

        lm = leader_map.get(sec, {})
        lead_name = str(row.get("lead_stock") or lm.get("lead_stock") or "")
        lead_1d = _safe_float(row.get("lead_stock_pct"), 2)
        lead_20d = lm.get("lead_ret_20d")
        lead_res = lm.get("resonance", "")

        out.append(
            {
                "rank": rank,
                "sector": sec,
                "tier": tier,
                "tier_cls": tier_cls,
                "heat_score": heat,
                "mom_sub": round(float(mom_score.loc[sec]), 1),
                "fund_sub": round(float(fund_score.loc[sec]), 1),
                "trend_sub": round(float(trend_score.loc[sec]), 1),
                "dur_sub": round(float(dur_score.loc[sec]), 1),
                "duration_days": dur,
                "streak_ma20": st_ma,
                "streak_rs_mom": st_rs,
                "beat_days_20d": b20,
                "stage": stage,
                "stage_cls": stage_cls,
                "quadrant": quad,
                "quadrant_cn": quad_cn,
                "ret_5d": _safe_float(row.get("ret_5d"), 2),
                "ret_20d": _safe_float(row.get("ret_20d"), 2),
                "excess_20d": _safe_float(row.get("excess_20d"), 2),
                "crowding_pct": round(crowd, 1),
                "rvol_5_20": _safe_float(row.get("rvol_5_20"), 2),
                "amount_yi": _safe_float(row.get("amount_yi"), 1),
                "lead_stock": lead_name,
                "lead_ret_1d": lead_1d,
                "lead_ret_20d": lead_20d,
                "lead_resonance": lead_res,
                "pe_ttm": _safe_float(row.get("pe_ttm"), 1),
                "div_yield": _safe_float(row.get("div_yield"), 2),
            }
        )

    return out


def _attach_behavioral_fields(sectors_list: List[Dict[str, Any]], tags_map: Dict[str, Dict[str, Any]]) -> None:
    """Enrich per-sector dicts with behavioral metrics for heatmap, sortable table, and 90D modal."""
    for s in sectors_list:
        info = tags_map.get(s["sector"], {})
        s["down_day_excess"] = info.get("down_day_excess")
        s["down_day_buck_str"] = info.get("down_day_buck_str", "--")
        s["down_day_role"] = info.get("down_day_role", "")
        s["down_day_role_cls"] = info.get("down_day_role_cls", "neutral")
        s["vp_tag"] = info.get("vp_tag", "")
        s["vp_cls"] = info.get("vp_cls", "")
        s["vp_detail"] = info.get("vp_detail", "")
        s["upper_wick_pct"] = info.get("upper_wick_pct")
        s["latest_breakout"] = info.get("latest_breakout")


def extract_priority_leader_names(payload: Dict[str, Any]) -> List[str]:
    """Return leader stock names for inflection-triggered, behavioral, and top momentum sectors."""
    names: List[str] = []
    sigs = payload.get("sector_signals", {})
    for cat in ("bottom_breakout", "trend_acceleration", "crowding_warning", "trend_breakdown"):
        for item in sigs.get(cat, []):
            if item.get("lead_stock"):
                names.append(str(item["lead_stock"]))
    tf = payload.get("trader_feel", {})
    for item in (tf.get("down_day_resilience", {}).get("leaders_offensive") or [])[:6]:
        if item.get("lead_stock"):
            names.append(str(item["lead_stock"]))
    vp = tf.get("volume_price_divergence", {})
    for item in (vp.get("high_vol_stalling") or [])[:4] + (vp.get("low_vol_stabilizing") or [])[:4]:
        if item.get("lead_stock"):
            names.append(str(item["lead_stock"]))
    for s in payload.get("sectors", [])[:12]:
        if s.get("lead_stock"):
            names.append(str(s["lead_stock"]))
    return list(dict.fromkeys(names))


def _compute_market_analysis(
    idx_df: pd.DataFrame,
    bench_df: pd.DataFrame,
    sec_close: pd.DataFrame,
    snap_df: pd.DataFrame,
    margin_df: pd.DataFrame,
    hsgt_df: pd.DataFrame,
    latest_date: str,
) -> Dict[str, Any]:
    indices_summary: List[Dict[str, Any]] = []
    idx_close_map: Dict[str, pd.Series] = {}

    for sym, meta in INDICES.items():
        sub = idx_df[idx_df["symbol"] == sym].sort_values("date").drop_duplicates("date").set_index("date")
        if sub.empty:
            continue
        c = sub["close"]
        idx_close_map[sym] = c
        ma20 = c.rolling(20).mean()
        ma60 = c.rolling(60).mean()
        last_c = float(c.iloc[-1])

        def _ret(n: int) -> Optional[float]:
            if len(c) > n and c.iloc[-1 - n] > 0:
                return _safe_float((last_c / float(c.iloc[-1 - n]) - 1.0) * 100.0)
            return None

        m20 = float(ma20.iloc[-1]) if pd.notna(ma20.iloc[-1]) else None
        m60 = float(ma60.iloc[-1]) if pd.notna(ma60.iloc[-1]) else None

        trend_tag = "震荡"
        if m20 and m60:
            if last_c > m20 > m60:
                trend_tag = "多头"
            elif last_c < m20 < m60:
                trend_tag = "空头"
            elif last_c > m60:
                trend_tag = "偏强震荡"
            else:
                trend_tag = "弱势反弹" if last_c > m20 else "偏弱"

        indices_summary.append(
            {
                "symbol": sym,
                "name": meta["name"],
                "role": meta["role"],
                "close": _safe_float(last_c, 2),
                "ret_1d": _ret(1),
                "ret_5d": _ret(5),
                "ret_20d": _ret(20),
                "ret_60d": _ret(60),
                "dist_ma20": _safe_float((last_c / m20 - 1.0) * 100.0) if m20 else None,
                "dist_ma60": _safe_float((last_c / m60 - 1.0) * 100.0) if m60 else None,
                "above_ma60": bool(m60 and last_c >= m60),
                "trend_tag": trend_tag,
            }
        )

    common_dates = bench_df.index.intersection(sec_close.index)
    sc = sec_close.loc[common_dates]
    sc_ma20 = sc.rolling(20).mean()
    sc_ma60 = sc.rolling(60).mean()
    sc_ma120 = sc.rolling(120).mean()

    above_ma20_pct = (sc > sc_ma20).sum(axis=1) / sc_ma20.notna().sum(axis=1).replace(0, np.nan) * 100.0
    above_ma60_pct = (sc > sc_ma60).sum(axis=1) / sc_ma60.notna().sum(axis=1).replace(0, np.nan) * 100.0
    above_ma120_pct = (sc > sc_ma120).sum(axis=1) / sc_ma120.notna().sum(axis=1).replace(0, np.nan) * 100.0
    sec_ret1d = sc.pct_change(1) * 100.0
    sec_up_pct_1d = (sec_ret1d > 0).sum(axis=1) / sec_ret1d.notna().sum(axis=1).replace(0, np.nan) * 100.0

    bc = bench_df.loc[common_dates, "close"]
    b_amt = bench_df.loc[common_dates, "amount"] / 1e8
    if b_amt.iloc[-1] <= 0 and "sh000001" in idx_close_map and "sz399001" in idx_close_map:
        sh_a = idx_df[idx_df["symbol"] == "sh000001"].set_index("date")["amount"].reindex(common_dates).fillna(0)
        sz_a = idx_df[idx_df["symbol"] == "sz399001"].set_index("date")["amount"].reindex(common_dates).fillna(0)
        b_amt = (sh_a + sz_a) / 1e8

    amt_ma20 = b_amt.rolling(20).mean()
    rvol_20 = b_amt / amt_ma20.replace(0, np.nan)
    amt_pct_252 = _pct_rank_rolling(b_amt, 252)

    low60 = bc.rolling(60).min()
    high60 = bc.rolling(60).max()
    pos_60d = (bc - low60) / (high60 - low60).replace(0, np.nan) * 100.0
    ret20_pct_252 = _pct_rank_rolling(bc.pct_change(20) * 100.0, 252)

    heat_series = (
        0.25 * above_ma20_pct.fillna(50.0)
        + 0.25 * above_ma60_pct.fillna(50.0)
        + 0.20 * amt_pct_252.fillna(50.0)
        + 0.15 * pos_60d.fillna(50.0)
        + 0.15 * ret20_pct_252.fillna(50.0)
    ).clip(0.0, 100.0)

    heat_now = float(heat_series.iloc[-1])
    heat_5d_ago = float(heat_series.iloc[-6]) if len(heat_series) >= 6 else heat_now
    heat_delta_5d = heat_now - heat_5d_ago

    if heat_now < 20:
        heat_zone = "极度冰点"
    elif heat_now < 40:
        heat_zone = "偏冷筑底"
    elif heat_now < 60:
        heat_zone = "中性震荡"
    elif heat_now < 80:
        heat_zone = "偏热多头"
    else:
        heat_zone = "极度过热"

    # Macro: Margin & HSGT
    macro_info, macro_series = _compute_macro_indicators(common_dates, b_amt, margin_df, hsgt_df)

    up_stocks = int(snap_df["up_count"].sum()) if not snap_df.empty else 0
    down_stocks = int(snap_df["down_count"].sum()) if not snap_df.empty else 0
    total_stocks = up_stocks + down_stocks
    adv_ratio = (up_stocks / total_stocks * 100.0) if total_stocks > 0 else 50.0

    bc_ma20 = bc.rolling(20).mean()
    bc_ma60 = bc.rolling(60).mean()
    bc_now = float(bc.iloc[-1])
    m20_now = float(bc_ma20.iloc[-1])
    m60_now = float(bc_ma60.iloc[-1])
    abv20_now = float(above_ma20_pct.iloc[-1])
    abv60_now = float(above_ma60_pct.iloc[-1])
    abv120_now = float(above_ma120_pct.iloc[-1]) if pd.notna(above_ma120_pct.iloc[-1]) else 50.0
    amt_now = float(b_amt.iloc[-1])
    rvol_now = float(rvol_20.iloc[-1]) if pd.notna(rvol_20.iloc[-1]) else 1.0
    amt_pct_now = float(amt_pct_252.iloc[-1]) if pd.notna(amt_pct_252.iloc[-1]) else 50.0
    pos60_now = float(pos_60d.iloc[-1]) if pd.notna(pos_60d.iloc[-1]) else 50.0

    if heat_now >= 80 and amt_pct_now >= 90:
        regime_tag, regime_level = "高位过热 / 警惕分歧", "warning"
    elif bc_now > m20_now > m60_now and abv60_now >= 55:
        regime_tag, regime_level = "多头趋势 / 健康轮动", "bullish"
    elif bc_now > m60_now and abv60_now < 45:
        regime_tag, regime_level = "权重撑盘 / 结构分化", "neutral"
    elif bc_now < m60_now and heat_now < 35 and amt_pct_now < 25:
        regime_tag, regime_level = "缩量筑底 / 磨底观望", "cool"
    elif bc_now < m20_now and bc_now < m60_now and abv20_now < 35:
        regime_tag, regime_level = "中期走弱 / 防御为主", "bearish"
    else:
        regime_tag, regime_level = "区间震荡 / 板块轮动", "neutral"

    # Market-level Inflection Signals (with Margin resonance)
    market_signals: List[Dict[str, Any]] = []
    min_heat_15d = float(heat_series.tail(15).min())
    min_amt_pct_15d = float(amt_pct_252.tail(15).min()) if amt_pct_252.tail(15).notna().any() else 50.0
    mg_note = ""
    if macro_info.get("fin_balance_chg_5d") is not None:
        chg5 = macro_info["fin_balance_chg_5d"]
        mg_note = f"；两融余额5日{'+' if chg5 >= 0 else ''}{chg5:.0f}亿（维持担保比例 {macro_info.get('avg_guarantee_ratio')}%）"

    if min_heat_15d < 25 and heat_delta_5d >= 6.0 and rvol_now >= 1.05:
        market_signals.append(
            {
                "type": "up_inflection",
                "badge": "🟢 市场级向上拐点",
                "title": "冰点放量反转信号",
                "detail": f"情绪分自近15日低点 {min_heat_15d:.1f} 回升至 {heat_now:.1f}（5日+{heat_delta_5d:.1f}），成交额放量至20日均量 {rvol_now:.2f}x{mg_note}。",
            }
        )
    elif min_amt_pct_15d < 20 and rvol_now >= 1.25 and bc_now > float(bc.iloc[-6]):
        market_signals.append(
            {
                "type": "up_inflection",
                "badge": "🟢 市场级向上拐点",
                "title": "地量回暖放量启动",
                "detail": f"两市成交额由252日低位分位（{min_amt_pct_15d:.0f}%）显著放大至 {amt_now:.0f} 亿（RVOL {rvol_now:.2f}x）{mg_note}。",
            }
        )

    if len(bc) >= 12:
        was_below_ma60 = (bc.iloc[-11:-3] < bc_ma60.iloc[-11:-3]).any()
        now_above_ma60 = (bc.iloc[-3:] >= bc_ma60.iloc[-3:]).all()
        if bool(was_below_ma60 and now_above_ma60) and abv60_now >= 45:
            market_signals.append(
                {
                    "type": "up_confirm",
                    "badge": "🚀 市场级右侧突破",
                    "title": "中证全指有效站上季度线（MA60）",
                    "detail": f"中证全指连续3日站稳MA60（{m60_now:.1f}），当前 {abv60_now:.0f}% 的细分行业同步位于MA60上方，中期多头结构确立。",
                }
            )

    fbr_now = macro_info.get("fin_buy_ratio")
    if heat_now >= 80 or amt_pct_now >= 92 or (fbr_now is not None and fbr_now >= 11.5 and heat_now >= 70):
        market_signals.append(
            {
                "type": "down_warning",
                "badge": "🟡 市场级高位预警",
                "title": "情绪/杠杆进入历史极热区间",
                "detail": f"市场温度 {heat_now:.1f}，成交额 {amt_now:.0f} 亿（近1年 {amt_pct_now:.0f}% 分位）"
                + (f"，融资买入占成交比达 {fbr_now:.1f}%" if fbr_now is not None else "")
                + "，警惕高位放量滞涨。",
            }
        )

    peak_abv60_20d = float(above_ma60_pct.tail(20).max())
    if pos60_now >= 85 and (peak_abv60_20d - abv60_now) >= 10.0:
        market_signals.append(
            {
                "type": "down_warning",
                "badge": "🟡 市场级顶背离预警",
                "title": "指数高位但行业宽度回落（顶背离）",
                "detail": f"中证全指处于60日区间 {pos60_now:.0f}% 高位，但站上MA60行业占比已从 {peak_abv60_20d:.0f}% 降至 {abv60_now:.0f}%。",
            }
        )

    if len(bc) >= 10:
        was_above = (bc.iloc[-10:-2] >= bc_ma60.iloc[-10:-2]).any()
        now_below = (bc.iloc[-2:] < bc_ma60.iloc[-2:]).all()
        if bool(was_above and now_below) or (bc_now < m60_now and abv20_now < 30 and heat_delta_5d <= -6.0):
            market_signals.append(
                {
                    "type": "down_inflection",
                    "badge": "🔴 市场级向下拐点",
                    "title": "中期支撑失守 / 宽度快速转弱",
                    "detail": f"中证全指位于MA60（{m60_now:.1f}）下方，仅 {abv20_now:.0f}% 行业站上MA20，市场温度5日回落 {heat_delta_5d:.1f} 分。",
                }
            )

    if not market_signals:
        dist_m60 = (bc_now / m60_now - 1.0) * 100.0
        watch_dir = "上方" if dist_m60 >= 0 else "下方"
        market_signals.append(
            {
                "type": "neutral_status",
                "badge": "🧭 市场周期定位",
                "title": f"当前处于「{regime_tag}」，暂未触发极端大盘拐点",
                "detail": f"中证全指位于MA60 {watch_dir} {abs(dist_m60):.2f}%，>MA60行业占比 {abv60_now:.0f}%，成交 {amt_now:.0f} 亿{mg_note}。",
            }
        )

    styles = _compute_style_ratios(idx_close_map)

    tail_n = min(160, len(common_dates))
    chart_dates = list(common_dates[-tail_n:])
    history_series = {
        "dates": chart_dates,
        "bench_close": [_safe_float(x, 2) for x in bc.iloc[-tail_n:]],
        "bench_ma60": [_safe_float(x, 2) for x in bc_ma60.iloc[-tail_n:]],
        "amount_yi": [_safe_float(x, 0) for x in b_amt.iloc[-tail_n:]],
        "above_ma20_pct": [_safe_float(x, 1) for x in above_ma20_pct.iloc[-tail_n:]],
        "above_ma60_pct": [_safe_float(x, 1) for x in above_ma60_pct.iloc[-tail_n:]],
        "heat_score": [_safe_float(x, 1) for x in heat_series.iloc[-tail_n:]],
        "sec_up_pct_1d": [_safe_float(x, 1) for x in sec_up_pct_1d.iloc[-tail_n:]],
        **{k: v[-tail_n:] for k, v in macro_series.items()},
    }

    kpi_insights = _build_kpi_insights(
        heat_series=heat_series,
        heat_delta_5d=heat_delta_5d,
        b_amt=b_amt,
        rvol_now=rvol_now,
        above_ma60_pct=above_ma60_pct,
        above_ma20_pct=above_ma20_pct,
        sec_up_pct_1d=sec_up_pct_1d,
        adv_ratio=adv_ratio,
        macro_info=macro_info,
        macro_series=macro_series,
        common_dates=common_dates,
    )

    return {
        "latest_date": latest_date,
        "heat_score": _safe_float(heat_now, 1),
        "heat_delta_5d": _safe_float(heat_delta_5d, 1),
        "heat_zone": heat_zone,
        "regime_tag": regime_tag,
        "regime_level": regime_level,
        "amount_yi": _safe_float(amt_now, 0),
        "rvol_20": _safe_float(rvol_now, 2),
        "amount_pct_252": _safe_float(amt_pct_now, 1),
        "above_ma20_pct": _safe_float(abv20_now, 1),
        "above_ma60_pct": _safe_float(abv60_now, 1),
        "above_ma120_pct": _safe_float(abv120_now, 1),
        "up_stocks": up_stocks,
        "down_stocks": down_stocks,
        "adv_ratio": _safe_float(adv_ratio, 1),
        "macro": macro_info,
        "kpi_insights": kpi_insights,
        "indices": indices_summary,
        "styles": styles,
        "signals": market_signals,
        "history": history_series,
    }


def _compute_macro_indicators(
    common_dates: pd.Index,
    b_amt: pd.Series,
    margin_df: pd.DataFrame,
    hsgt_df: pd.DataFrame,
) -> Tuple[Dict[str, Any], Dict[str, List[Optional[float]]]]:
    info: Dict[str, Any] = {}
    series: Dict[str, List[Optional[float]]] = {
        "fin_balance": [None] * len(common_dates),
        "fin_buy_ratio": [None] * len(common_dates),
        "avg_guarantee_ratio": [None] * len(common_dates),
        "south_net_buy": [None] * len(common_dates),
    }

    if not margin_df.empty:
        mg = margin_df.drop_duplicates("date").set_index("date").sort_index()
        fin_bal = mg["fin_balance"].reindex(common_dates).ffill(limit=3)
        fin_buy = mg["fin_buy"].reindex(common_dates).ffill(limit=3)
        guar = mg["avg_guarantee_ratio"].reindex(common_dates).ffill(limit=3)
        fin_buy_ratio = (fin_buy / b_amt.replace(0, np.nan)) * 100.0

        series["fin_balance"] = [_safe_float(x, 1) for x in fin_bal]
        series["fin_buy_ratio"] = [_safe_float(x, 2) for x in fin_buy_ratio]
        series["avg_guarantee_ratio"] = [_safe_float(x, 1) for x in guar]

        last_mg = mg.iloc[-1]
        bal_now = float(last_mg["fin_balance"])
        bal_5d = float(mg["fin_balance"].iloc[-6]) if len(mg) >= 6 else bal_now
        bal_20d = float(mg["fin_balance"].iloc[-21]) if len(mg) >= 21 else bal_now
        fbr_valid = fin_buy_ratio.dropna()
        fbr_now = float(fbr_valid.iloc[-1]) if not fbr_valid.empty else None

        info.update(
            {
                "margin_date": str(mg.index[-1]),
                "fin_balance": _safe_float(bal_now, 1),
                "fin_balance_chg_5d": _safe_float(bal_now - bal_5d, 1),
                "fin_balance_chg_20d": _safe_float(bal_now - bal_20d, 1),
                "fin_buy": _safe_float(last_mg["fin_buy"], 1),
                "fin_buy_ratio": _safe_float(fbr_now, 2),
                "avg_guarantee_ratio": _safe_float(last_mg["avg_guarantee_ratio"], 1),
                "active_investors_wan": _safe_float(float(last_mg["active_investors"]) / 1e4, 1)
                if pd.notna(last_mg.get("active_investors"))
                else None,
            }
        )

    if not hsgt_df.empty:
        hg = hsgt_df.drop_duplicates("date").set_index("date").sort_index()
        s_net = hg["south_net_buy"].reindex(common_dates)
        series["south_net_buy"] = [_safe_float(x, 2) for x in s_net]

        valid_s = hg["south_net_buy"].dropna()
        if not valid_s.empty:
            info["south_net_1d"] = _safe_float(valid_s.iloc[-1], 2)
            info["south_net_5d"] = _safe_float(valid_s.tail(5).sum(), 2)
            info["south_net_20d"] = _safe_float(valid_s.tail(20).sum(), 2)

        north_rows = hg.dropna(subset=["north_up_count", "north_down_count"])
        if not north_rows.empty:
            lr = north_rows.iloc[-1]
            nu = int(lr["north_up_count"])
            nd = int(lr["north_down_count"])
            info["north_date"] = str(north_rows.index[-1])
            info["north_up"] = nu
            info["north_down"] = nd
            info["north_adv_ratio"] = _safe_float(nu / (nu + nd) * 100.0, 1) if (nu + nd) > 0 else None

    return info, series


def _series_1y_stats(s: pd.Series, window: int = 252) -> Dict[str, Optional[float]]:
    valid = s.dropna().tail(window)
    if valid.empty:
        return {"cur": None, "pct": None, "min": None, "med": None, "max": None}
    cur = float(valid.iloc[-1])
    pct = float((valid <= cur).mean() * 100.0)
    return {
        "cur": round(cur, 2),
        "pct": round(pct, 1),
        "min": round(float(valid.min()), 2),
        "med": round(float(valid.median()), 2),
        "max": round(float(valid.max()), 2),
    }


def _pos_label(pct: Optional[float]) -> str:
    if pct is None:
        return "暂无分位"
    if pct <= 15:
        return "近1年极低位"
    if pct <= 35:
        return "近1年偏低位"
    if pct <= 65:
        return "近1年中位区"
    if pct <= 85:
        return "近1年偏高位"
    return "近1年极高位"


def _build_kpi_insights(
    heat_series: pd.Series,
    heat_delta_5d: float,
    b_amt: pd.Series,
    rvol_now: float,
    above_ma60_pct: pd.Series,
    above_ma20_pct: pd.Series,
    sec_up_pct_1d: pd.Series,
    adv_ratio: float,
    macro_info: Dict[str, Any],
    macro_series: Dict[str, List[Optional[float]]],
    common_dates: pd.Index,
) -> Dict[str, Dict[str, Any]]:
    """Build qualitative status, 1Y historical position, and drilldown metadata for all 6 KPI cards."""
    st_heat = _series_1y_stats(heat_series)
    st_amt = _series_1y_stats(b_amt)
    st_ma60 = _series_1y_stats(above_ma60_pct)
    st_up1d = _series_1y_stats(sec_up_pct_1d)

    fin_bal_s = pd.Series(macro_series["fin_balance"], index=common_dates, dtype=float)
    south_s = pd.Series(macro_series["south_net_buy"], index=common_dates, dtype=float)
    south_20d_s = south_s.fillna(0.0).rolling(20).sum()
    st_margin = _series_1y_stats(fin_bal_s)
    st_south20 = _series_1y_stats(south_20d_s)

    # 1. Heat
    h_cur = st_heat["cur"] or 50.0
    if h_cur < 35 and heat_delta_5d >= 6:
        h_tag, h_cls = "冰点快速修复", "cool"
        h_desc = "情绪刚从极端冰点快速回升，通常对应恐慌盘出清后的第一波超跌修复，但尚未进入右侧多头舒适区。"
    elif h_cur >= 80:
        h_tag, h_cls = "过热警惕区", "warning"
        h_desc = "情绪逼近近一年高位，一致预期过满，追高盈亏比显著下降，宜防范放量分歧。"
    elif h_cur >= 55:
        h_tag, h_cls = "偏暖多头区", "bullish"
        h_desc = "情绪处于健康偏暖区间，赚钱效应较好，适合顺势把握主线轮动。"
    else:
        h_tag, h_cls = "偏冷磨底区", "neutral"
        h_desc = "情绪处于中低位震荡，缺乏持续增量资金，宜高抛低吸或等待放量变盘。"

    # 2. Turnover
    amt_pct = st_amt["pct"] or 50.0
    if amt_pct <= 35 and rvol_now >= 1.1:
        a_tag, a_cls = "低位温和放量", "cool"
        a_desc = f"绝对成交额仍处于近一年偏低分位（{amt_pct:.0f}%），但较近20日均量放大 {rvol_now:.2f} 倍，说明有先手资金开始试探性进场。"
    elif amt_pct >= 85:
        a_tag, a_cls = "天量活跃区", "warning"
        a_desc = f"成交额处于近一年 {amt_pct:.0f}% 极高分位，资金交投沸腾，需留意高位放量滞涨风险。"
    elif amt_pct <= 20:
        a_tag, a_cls = "极度缩量地量", "cool"
        a_desc = "交投降至地量区间，抛压接近枯竭，往往是变盘前夜，等待放量方向选择。"
    else:
        a_tag, a_cls = "存量常态水平", "neutral"
        a_desc = "两市成交额处于近一年常态水平，支持结构性板块轮动但难撑全面普涨。"

    # 3. Margin
    m_chg5 = macro_info.get("fin_balance_chg_5d") or 0.0
    m_guar = macro_info.get("avg_guarantee_ratio") or 250.0
    if m_chg5 > 100:
        mg_tag, mg_cls = "止跌回流 · 活跃抢筹", "bullish"
        mg_desc = f"两融余额近5日回流 +{m_chg5:.0f} 亿，维持担保比例 {m_guar}% 处于安全充裕区，显示杠杆活跃资金风险偏好率先回暖。"
    elif m_chg5 < -100:
        mg_tag, mg_cls = "杠杆撤退 · 风险收缩", "bearish"
        mg_desc = f"两融余额近5日净流出 {m_chg5:.0f} 亿，活跃杠杆盘正在降仓避险，短期承接力偏弱。"
    else:
        mg_tag, mg_cls = "杠杆平稳观望", "neutral"
        mg_desc = f"两融余额窄幅波动，维持担保比例 {m_guar}%，杠杆情绪总体平稳。"

    # 4. HSGT
    n_adv = macro_info.get("north_adv_ratio")
    s20 = macro_info.get("south_net_20d") or 0.0
    if n_adv is not None and n_adv < 35:
        hg_tag, hg_cls = "外资池偏弱 · 配置观望", "bearish"
        hg_desc = f"北向核心重仓池当日上涨占比仅 {n_adv}%，南向近20日累计 {s20:+.1f} 亿，说明稳健配置资金尚未大举进攻。"
    elif n_adv is not None and n_adv >= 60:
        hg_tag, hg_cls = "外资池走强 · 共振偏暖", "bullish"
        hg_desc = f"北向核心重仓池上涨占比达 {n_adv}%，机构权重与外资偏好方向表现强势。"
    else:
        hg_tag, hg_cls = "跨境资金中性分化", "neutral"
        hg_desc = f"北向标的池涨跌均衡，南向近20日累计净买 {s20:+.1f} 亿，跨境资金偏结构性配置。"

    # 5. Breadth (>MA60)
    b60 = st_ma60["cur"] or 50.0
    if b60 < 20:
        br_tag, br_cls = "极端超跌底部", "cool"
        br_desc = f"仅 {b60:.1f}% 的细分行业站上季度线（处于近1年 {st_ma60['pct']}% 极低分位），中期空头极度宣泄，往往接近左侧底部区间但修复需要时间。"
    elif b60 >= 65:
        br_tag, br_cls = "广泛多头格局", "bullish"
        br_desc = f"超过六成行业稳居季度线上方，属于健康的多头扩散行情。"
    else:
        br_tag, br_cls = "中期分化修复", "neutral"
        br_desc = f"当前 {b60:.1f}% 行业位于季度线上方，市场呈结构性分化，重点关注率先站上均线的领涨板块。"

    # 6. Daily Sentiment / Adv-Dec
    if adv_ratio < 35:
        ad_tag, ad_cls = "普跌分歧 · 套牢承压", "bearish"
        ad_desc = f"今日全市场仅 {adv_ratio:.1f}% 个股收红（90行业当日上涨占比 {st_up1d['cur']}%），说明短线获利盘与上方套牢盘抛压仍重。"
    elif adv_ratio >= 65:
        ad_tag, ad_cls = "普涨赚钱效应", "bullish"
        ad_desc = f"今日 {adv_ratio:.1f}% 个股上涨，市场风险偏好高涨、赚钱效应显著。"
    else:
        ad_tag, ad_cls = "个股结构分化", "neutral"
        ad_desc = f"今日个股涨比 {adv_ratio:.1f}%，盘面呈板块轮动与个股分化特征。"

    return {
        "heat": {
            "title": "市场情绪温度 (0-100)",
            "series_key": "heat_score",
            "unit": "分",
            "tag": h_tag,
            "tag_cls": h_cls,
            "pos_label": _pos_label(st_heat["pct"]),
            "stats": st_heat,
            "ref_lines": [{"y": 20, "label": "20 极度冰点", "color": "#38bdf8"}, {"y": 80, "label": "80 过热警戒", "color": "#ef5350"}],
            "desc": h_desc,
            "formula": "0.25×(>MA20行业%) + 0.25×(>MA60行业%) + 0.20×(成交额252日分位) + 0.15×(60日价格位置) + 0.15×(20日涨幅分位)",
            "zones": [
                {"range": "< 20 分", "label": "极度冰点", "meaning": "恐慌抛售尾声，向下空间有限，高赔率左侧观察区", "is_current": h_cur < 20},
                {"range": "20 ~ 40 分", "label": "偏冷筑底", "meaning": "情绪偏冷或刚自冰点修复，适合轻仓试探、逢回踩低吸", "is_current": 20 <= h_cur < 40},
                {"range": "40 ~ 60 分", "label": "中性震荡", "meaning": "多空均衡，以板块轮动和结构性机会为主", "is_current": 40 <= h_cur < 60},
                {"range": "60 ~ 80 分", "label": "偏热多头", "meaning": "赚钱效应与趋势共振，中长线最舒服的顺势持股区", "is_current": 60 <= h_cur < 80},
                {"range": ">= 80 分", "label": "极度过热", "meaning": "一致预期过满，追高盈亏比差，警惕放量滞涨与回撤", "is_current": h_cur >= 80},
            ],
        },
        "amount": {
            "title": "全市场成交额 (亿元)",
            "series_key": "amount_yi",
            "unit": "亿",
            "tag": a_tag,
            "tag_cls": a_cls,
            "pos_label": _pos_label(st_amt["pct"]),
            "stats": st_amt,
            "ref_lines": [{"y": st_amt["med"], "label": f"1年中位数 {st_amt['med']:.0f}亿", "color": "#94a3b8"}] if st_amt["med"] else [],
            "desc": a_desc,
            "formula": "中证全指全市场日成交额（亿元）；RVOL = 当日成交额 / 过去20日日均成交额",
            "zones": [
                {"range": "< 20% 分位", "label": "极度地量", "meaning": "抛压枯竭、交投冰冷，常是变盘前夜，静待放量方向", "is_current": amt_pct < 20},
                {"range": "20% ~ 40% 分位", "label": "偏低存量", "meaning": "存量博弈为主，若 RVOL >= 1.1x 说明有先手资金试盘", "is_current": 20 <= amt_pct < 40},
                {"range": "40% ~ 75% 分位", "label": "健康活跃", "meaning": "流动性充裕，足以支撑 2~3 条主线轮动推进", "is_current": 40 <= amt_pct < 75},
                {"range": ">= 75% 分位", "label": "放量亢奋 / 天量", "meaning": "增量资金涌入；但若 >90% 分位且指数滞涨则警惕短期见顶", "is_current": amt_pct >= 75},
            ],
        },
        "margin": {
            "title": "两融融资余额 (亿元)",
            "series_key": "fin_balance",
            "unit": "亿",
            "tag": mg_tag,
            "tag_cls": mg_cls,
            "pos_label": _pos_label(st_margin["pct"]),
            "stats": st_margin,
            "ref_lines": [{"y": st_margin["med"], "label": f"1年中位数 {st_margin['med']:.0f}亿", "color": "#94a3b8"}] if st_margin["med"] else [],
            "desc": mg_desc,
            "formula": "中证金融官方全市场融资余额（亿元）；融资买入占比 = 融资买入额 / 全市场成交额；平均维持担保比例衡量杠杆安全垫",
            "zones": [
                {"range": "5日净流出 < -100亿", "label": "杠杆撤退", "meaning": "活跃杠杆资金降仓避险，短期弹性品种承压", "is_current": m_chg5 < -100},
                {"range": "5日变动 -100 ~ +100亿", "label": "杠杆观望", "meaning": "杠杆盘平稳震荡，无明显增量杠杆推动", "is_current": -100 <= m_chg5 <= 100},
                {"range": "5日净流入 > +100亿", "label": "杠杆抢筹回暖", "meaning": "高风险偏好资金积极进场；若叠加低分位往往是左侧试盘信号", "is_current": m_chg5 > 100},
                {"range": "担保比例参考", "label": f"当前 {m_guar}%", "meaning": "<230% 临近强平恐慌区；245%~265% 安全健康；>275% 杠杆偏热", "is_current": False},
            ],
        },
        "hsgt": {
            "title": "南向资金每日净买额 (亿元)",
            "series_key": "south_net_buy",
            "unit": "亿",
            "chart_type": "bar",
            "tag": hg_tag,
            "tag_cls": hg_cls,
            "pos_label": f"20日累计 {_pos_label(st_south20['pct'])}",
            "stats": st_south20,
            "ref_lines": [{"y": 0, "label": "零轴", "color": "#64748b"}],
            "desc": hg_desc,
            "formula": "北向自2024年8月起交易所停更每日净买额，故以沪深股通上涨家数占比观测外资重仓池强弱；柱状图为南向每日净买额（亿元）",
            "zones": [
                {"range": "北向涨比 < 35%", "label": "外资池偏弱", "meaning": "机构/外资核心重仓股普遍回调，大盘权重缺乏配置盘托底", "is_current": n_adv is not None and n_adv < 35},
                {"range": "北向涨比 35% ~ 60%", "label": "跨境中性分化", "meaning": "外资偏好盘涨跌均衡，结构性轮动为主", "is_current": n_adv is not None and 35 <= n_adv < 60},
                {"range": "北向涨比 >= 60%", "label": "外资池走强", "meaning": "机构核心资产普涨，通常伴随中长线配置资金回流共振", "is_current": n_adv is not None and n_adv >= 60},
            ],
        },
        "breadth": {
            "title": "行业中期趋势宽度 (>MA60 占比)",
            "series_key": "above_ma60_pct",
            "unit": "%",
            "tag": br_tag,
            "tag_cls": br_cls,
            "pos_label": _pos_label(st_ma60["pct"]),
            "stats": st_ma60,
            "ref_lines": [{"y": 20, "label": "20% 冰点底", "color": "#38bdf8"}, {"y": 50, "label": "50% 多空分界", "color": "#f59e0b"}],
            "desc": br_desc,
            "formula": "收盘价站上 60 日均线（季度线）的细分行业数 ÷ 90 个细分行业总数 × 100%",
            "zones": [
                {"range": "< 15%（不到1.5成）", "label": "极端超跌 / 空头宣泄", "meaning": "超八成半行业压在季度线下，上方套牢盘极重；接近左侧大底但反弹易反复，宜3~5成轻仓试盘", "is_current": b60 < 15},
                {"range": "15% ~ 35%（1.5~3.5成）", "label": "左侧修复 / 少数突围", "meaning": "少数先驱主线率先站上季度线，大盘整体仍弱，仅聚焦少数突围板块低吸", "is_current": 15 <= b60 < 35},
                {"range": "35% ~ 50%（3.5~5成）", "label": "多空拉锯 / 震荡轮动", "meaning": "强弱各半、轮动加快，适合买分歧卖一致、中等仓位应对", "is_current": 35 <= b60 < 50},
                {"range": "50% ~ 75%（5~7.5成）", "label": "右侧健康主升（黄金区）", "meaning": "过半行业稳居季度线上方，趋势合力形成，最适合7~8成仓位顺势做主线", "is_current": 50 <= b60 < 75},
                {"range": ">= 75%（超7.5成）", "label": "全面普涨 / 高潮防背离", "meaning": "鸡犬升天；若指数继续新高但此比例从80%+掉头回落，则是高胜率顶背离信号", "is_current": b60 >= 75},
            ],
        },
        "adv": {
            "title": "市场赚钱效应 (90行业当日上涨占比历史)",
            "series_key": "sec_up_pct_1d",
            "unit": "%",
            "tag": ad_tag,
            "tag_cls": ad_cls,
            "pos_label": _pos_label(st_up1d["pct"]),
            "stats": st_up1d,
            "ref_lines": [{"y": 50, "label": "50% 强弱线", "color": "#94a3b8"}],
            "desc": ad_desc,
            "formula": "卡片主数字为今日全市场个股上涨/下跌家数与上涨占比；历史曲线为 90 个细分行业当日收红占比（%）",
            "zones": [
                {"range": "个股涨比 < 35%", "label": "普跌分歧 / 亏钱效应", "meaning": "超六成半个股下跌，套牢盘或获利盘抛压重，切忌盘中追高", "is_current": adv_ratio < 35},
                {"range": "个股涨比 35% ~ 65%", "label": "结构分化轮动", "meaning": "盘面冷热不均，资金向少数强势主线集中", "is_current": 35 <= adv_ratio < 65},
                {"range": "个股涨比 >= 65%", "label": "普涨赚钱效应", "meaning": "市场风险偏好高涨，若伴随放量往往对应主升或强修复日", "is_current": adv_ratio >= 65},
            ],
        },
    }


def _compute_style_ratios(idx_close_map: Dict[str, pd.Series]) -> List[Dict[str, Any]]:
    pairs = [
        ("大盘 vs 小盘", "sh000300", "sh000852", "沪深300 / 中证1000", "偏大盘权重", "偏中小盘成长"),
        ("红利 vs 成长", "sh000922", "sz399006", "中证红利 / 创业板指", "偏高股息防御", "偏高弹性成长"),
    ]
    out: List[Dict[str, Any]] = []
    for title, s1, s2, subtitle, pos_label, neg_label in pairs:
        if s1 not in idx_close_map or s2 not in idx_close_map:
            continue
        df = pd.concat([idx_close_map[s1].rename("a"), idx_close_map[s2].rename("b")], axis=1).dropna()
        if len(df) < 65:
            continue
        ratio = df["a"] / df["b"]
        chg_5d = (ratio.iloc[-1] / ratio.iloc[-6] - 1.0) * 100.0
        chg_20d = (ratio.iloc[-1] / ratio.iloc[-21] - 1.0) * 100.0
        chg_60d = (ratio.iloc[-1] / ratio.iloc[-61] - 1.0) * 100.0
        bias = pos_label if chg_20d > 1.0 else (neg_label if chg_20d < -1.0 else "风格均衡")
        out.append(
            {
                "title": title,
                "subtitle": subtitle,
                "chg_5d": _safe_float(chg_5d, 2),
                "chg_20d": _safe_float(chg_20d, 2),
                "chg_60d": _safe_float(chg_60d, 2),
                "bias": bias,
            }
        )
    return out


def _compute_sector_universe(
    bench_df: pd.DataFrame,
    sec_close: pd.DataFrame,
    sec_amount: pd.DataFrame,
    snap_df: pd.DataFrame,
    sw_meta_df: Optional[pd.DataFrame],
) -> Tuple[List[Dict[str, Any]], Dict[str, List[Dict[str, Any]]], Dict[str, Any]]:
    common_dates = bench_df.index.intersection(sec_close.index)
    bc = bench_df.loc[common_dates, "close"]
    sc = sec_close.loc[common_dates]
    sa = sec_amount.loc[common_dates]

    total_sec_amt_5d = sa.rolling(5).mean().sum(axis=1).replace(0, np.nan)
    snap_map = snap_df.set_index("sector").to_dict(orient="index") if not snap_df.empty else {}
    sw_map = sw_meta_df.set_index("name").to_dict(orient="index") if sw_meta_df is not None and not sw_meta_df.empty else {}

    sectors_out: List[Dict[str, Any]] = []
    buckets: Dict[str, List[Dict[str, Any]]] = {
        "bottom_breakout": [],
        "trend_acceleration": [],
        "crowding_warning": [],
        "trend_breakdown": [],
    }
    histories: Dict[str, Any] = {}

    for sec in sc.columns:
        c = sc[sec].dropna()
        if len(c) < 65:
            continue
        a = sa[sec].reindex(c.index).fillna(0.0)
        b_aligned = bc.reindex(c.index).ffill()
        last_c = float(c.iloc[-1])

        def _ret(n: int) -> float:
            if len(c) > n and float(c.iloc[-1 - n]) > 0:
                return (last_c / float(c.iloc[-1 - n]) - 1.0) * 100.0
            return 0.0

        ret_1d, ret_5d, ret_20d, ret_60d = _ret(1), _ret(5), _ret(20), _ret(60)
        ret_120d = _ret(120) if len(c) > 120 else ret_60d

        ma20 = c.rolling(20).mean()
        ma60 = c.rolling(60).mean()
        m20, m60 = float(ma20.iloc[-1]), float(ma60.iloc[-1])
        dist_ma20 = (last_c / m20 - 1.0) * 100.0
        dist_ma60 = (last_c / m60 - 1.0) * 100.0
        ma20_slope = (m20 / float(ma20.iloc[-6]) - 1.0) * 100.0 if len(ma20) >= 6 and pd.notna(ma20.iloc[-6]) else 0.0
        ma60_slope = (m60 / float(ma60.iloc[-11]) - 1.0) * 100.0 if len(ma60) >= 11 and pd.notna(ma60.iloc[-11]) else 0.0

        low60, high60 = float(c.tail(60).min()), float(c.tail(60).max())
        pos_60d = ((last_c - low60) / (high60 - low60) * 100.0) if high60 > low60 else 50.0

        rs_raw = 100.0 * (c / b_aligned)
        rs_ratio_s = 100.0 * (rs_raw.ewm(span=10, adjust=False).mean() / rs_raw.ewm(span=40, adjust=False).mean().replace(0, np.nan))
        rs_mom_s = 100.0 * (rs_ratio_s / rs_ratio_s.shift(10).replace(0, np.nan))

        rs_ratio_now = float(rs_ratio_s.iloc[-1])
        rs_mom_now = float(rs_mom_s.iloc[-1])
        rs_mom_prev = float(rs_mom_s.iloc[-4]) if len(rs_mom_s) >= 4 and pd.notna(rs_mom_s.iloc[-4]) else rs_mom_now
        quad_now = _quadrant(rs_ratio_now, rs_mom_now)
        quad_5d = _quadrant(float(rs_ratio_s.iloc[-6]), float(rs_mom_s.iloc[-6])) if len(rs_ratio_s) >= 6 and pd.notna(rs_mom_s.iloc[-6]) else quad_now
        quad_10d = _quadrant(float(rs_ratio_s.iloc[-11]), float(rs_mom_s.iloc[-11])) if len(rs_ratio_s) >= 11 and pd.notna(rs_mom_s.iloc[-11]) else quad_now

        trail: List[List[float]] = []
        for offset in (15, 10, 5, 0):
            idx_pos = len(rs_ratio_s) - 1 - offset
            if idx_pos >= 0 and pd.notna(rs_ratio_s.iloc[idx_pos]) and pd.notna(rs_mom_s.iloc[idx_pos]):
                trail.append([round(float(rs_ratio_s.iloc[idx_pos]), 2), round(float(rs_mom_s.iloc[idx_pos]), 2)])

        bench_ret_20d = (float(b_aligned.iloc[-1]) / float(b_aligned.iloc[-21]) - 1.0) * 100.0
        excess_20d = ret_20d - bench_ret_20d

        amt_5d = a.rolling(5).mean()
        amt_20d = a.rolling(20).mean()
        rvol_5_20 = float(amt_5d.iloc[-1] / amt_20d.iloc[-1]) if amt_20d.iloc[-1] > 0 else 1.0
        rvol_1_20 = float(a.iloc[-1] / amt_20d.iloc[-1]) if amt_20d.iloc[-1] > 0 else 1.0
        amount_yi = float(a.iloc[-1]) / 1e8

        share_5d = (amt_5d / total_sec_amt_5d.reindex(c.index)) * 100.0
        crowding_pct_s = _pct_rank_rolling(share_5d, 252)
        crowding_pct = float(crowding_pct_s.iloc[-1]) if pd.notna(crowding_pct_s.iloc[-1]) else 50.0
        share_now = float(share_5d.iloc[-1]) if pd.notna(share_5d.iloc[-1]) else 0.0

        snap = snap_map.get(sec, {})
        net_inflow = _safe_float(snap.get("net_inflow"), 2, 0.0) or 0.0
        up_cnt = int(snap.get("up_count") or 0)
        down_cnt = int(snap.get("down_count") or 0)
        intra_breadth = (up_cnt / (up_cnt + down_cnt) * 100.0) if (up_cnt + down_cnt) > 0 else 50.0
        lead_stock = str(snap.get("lead_stock") or "")
        lead_stock_pct = _safe_float(snap.get("lead_stock_pct"), 2, 0.0)

        swm = sw_map.get(sec, {})
        pe_ttm = _safe_float(swm.get("pe_ttm"), 1)
        pb = _safe_float(swm.get("pb"), 2)
        div_yield = _safe_float(swm.get("dividend_yield"), 2)

        crossed_ma20_up = bool(last_c >= m20 and float(c.iloc[-6]) < float(ma20.iloc[-6]))
        crossed_ma60_up = bool(last_c >= m60 and float(c.iloc[-11]) < float(ma60.iloc[-11]))
        broke_ma20_dn = bool(last_c < m20 and float(c.iloc[-6]) >= float(ma20.iloc[-6]))
        broke_ma60_dn = bool(last_c < m60 and float(c.iloc[-11]) >= float(ma60.iloc[-11]))

        feats = {
            "quad": quad_now,
            "quad_5d": quad_5d,
            "quad_10d": quad_10d,
            "rs_ratio": rs_ratio_now,
            "rs_mom": rs_mom_now,
            "rs_mom_prev": rs_mom_prev,
            "crowd": crowding_pct,
            "rvol": rvol_5_20,
            "pos60": pos_60d,
            "ret5": ret_5d,
            "ret20": ret_20d,
            "excess20": excess_20d,
            "dist_ma20": dist_ma20,
            "above_ma20": last_c >= m20,
            "above_ma60": last_c >= m60,
            "ma20_gt_ma60": m20 >= m60,
            "ma20_slope": ma20_slope,
            "ma60_slope": ma60_slope,
            "crossed_ma20_up": crossed_ma20_up,
            "crossed_ma60_up": crossed_ma60_up,
            "broke_ma20_dn": broke_ma20_dn,
            "broke_ma60_dn": broke_ma60_dn,
        }

        fired_keys = evaluate_sector_signals_v2(feats)
        signal_tags = [SIGNAL_CN[k] for k in fired_keys]

        for k in fired_keys:
            reason, score = _build_signal_reason(
                k, feats, dist_ma60, crossed_ma20_up, crossed_ma60_up, broke_ma20_dn, broke_ma60_dn, pe_ttm, div_yield
            )
            buckets[k].append(
                {
                    "sector": sec,
                    "score": round(score, 1),
                    "ret_5d": round(ret_5d, 2),
                    "ret_20d": round(ret_20d, 2),
                    "rs_ratio": round(rs_ratio_now, 2),
                    "rs_mom": round(rs_mom_now, 2),
                    "crowding_pct": round(crowding_pct, 1),
                    "rvol_5_20": round(rvol_5_20, 2),
                    "lead_stock": lead_stock,
                    "pe_ttm": pe_ttm,
                    "div_yield": div_yield,
                    "reason": reason,
                }
            )

        # Save 90D drilldown history per sector
        h_n = min(90, len(c))
        c_ret1_s = c.pct_change(1) * 100.0
        histories[sec] = {
            "dates": [str(d) for d in c.index[-h_n:]],
            "close": [_safe_float(x, 2) for x in c.iloc[-h_n:]],
            "ma20": [_safe_float(x, 2) for x in ma20.iloc[-h_n:]],
            "ma60": [_safe_float(x, 2) for x in ma60.iloc[-h_n:]],
            "amount_yi": [_safe_float(x / 1e8, 2) for x in a.iloc[-h_n:]],
            "ret_1d": [_safe_float(x, 2) for x in c_ret1_s.iloc[-h_n:]],
            "rs_ratio": [_safe_float(x, 2) for x in rs_ratio_s.iloc[-h_n:]],
            "crowding_pct": [_safe_float(x, 1) for x in crowding_pct_s.iloc[-h_n:]],
        }

        sectors_out.append(
            {
                "sector": sec,
                "close": _safe_float(last_c, 2),
                "ret_1d": _safe_float(ret_1d, 2),
                "ret_5d": _safe_float(ret_5d, 2),
                "ret_20d": _safe_float(ret_20d, 2),
                "ret_60d": _safe_float(ret_60d, 2),
                "ret_120d": _safe_float(ret_120d, 2),
                "excess_20d": _safe_float(excess_20d, 2),
                "dist_ma20": _safe_float(dist_ma20, 2),
                "dist_ma60": _safe_float(dist_ma60, 2),
                "pos_60d": _safe_float(pos_60d, 1),
                "rs_ratio": _safe_float(rs_ratio_now, 2),
                "rs_mom": _safe_float(rs_mom_now, 2),
                "quadrant": quad_now,
                "quadrant_cn": QUADRANT_CN[quad_now],
                "trail": trail,
                "amount_yi": _safe_float(amount_yi, 2),
                "rvol_5_20": _safe_float(rvol_5_20, 2),
                "rvol_1_20": _safe_float(rvol_1_20, 2),
                "turnover_share": _safe_float(share_now, 2),
                "crowding_pct": _safe_float(crowding_pct, 1),
                "net_inflow": net_inflow,
                "up_count": up_cnt,
                "down_count": down_cnt,
                "intra_breadth": _safe_float(intra_breadth, 1),
                "lead_stock": lead_stock,
                "lead_stock_pct": lead_stock_pct,
                "pe_ttm": pe_ttm,
                "pb": pb,
                "div_yield": div_yield,
                "signal_tags": signal_tags,
            }
        )

    sectors_out.sort(key=lambda x: x["ret_20d"] if x["ret_20d"] is not None else -999, reverse=True)
    signals_out = {
        k: sorted(v, key=lambda x: x["score"], reverse=True)[:10] for k, v in buckets.items()
    }
    return sectors_out, signals_out, histories


def _build_signal_reason(
    kind: str,
    f: Dict[str, Any],
    dist_ma60: float,
    crossed_ma20_up: bool,
    crossed_ma60_up: bool,
    broke_ma20_dn: bool,
    broke_ma60_dn: bool,
    pe_ttm: Optional[float],
    div_yield: Optional[float],
) -> Tuple[str, float]:
    quad = str(f["quad"])
    rs_r, rs_m, crowd, rvol, pos60 = float(f["rs_ratio"]), float(f["rs_mom"]), float(f["crowd"]), float(f["rvol"]), float(f["pos60"])
    val_note = f"；PE {pe_ttm}x / 股息 {div_yield}%" if pe_ttm is not None else ""

    if kind == "bottom_breakout":
        parts = [f"RRG「{QUADRANT_CN[quad]}」动量加速({rs_m:.1f})"]
        parts.append("突破MA60" if crossed_ma60_up else ("站上MA20" if crossed_ma20_up else f"MA20上方+{float(f['dist_ma20']):.1f}%"))
        parts.append(f"5日放量{rvol:.2f}x")
        parts.append(f"拥挤度{crowd:.0f}%({'低位干净' if crowd < 50 else '回流区'})")
        score = (78.0 - crowd) * 0.5 + (rs_m - 100.0) * 14.0 + (12.0 if crossed_ma60_up else 6.0) + max(0.0, (rvol - 1.0) * 22.0)
        return "；".join(parts) + val_note, score

    if kind == "trend_acceleration":
        parts = [f"多头排列(高于MA60 {dist_ma60:+.1f}%)", f"RS强弱{rs_r:.1f}/动量{rs_m:.1f}", f"拥挤度{crowd:.0f}%未过热", f"60日高位{pos60:.0f}%"]
        score = (rs_r - 100.0) * 8.0 + (rs_m - 100.0) * 10.0 + (pos60 - 60.0) * 0.4 + max(0.0, (rvol - 1.0) * 15.0)
        return "；".join(parts) + val_note, score

    if kind == "crowding_warning":
        parts = []
        if crowd >= 88.0:
            parts.append(f"拥挤度飙升至{crowd:.0f}%极端高位")
        if quad == "Weakening":
            parts.append(f"RRG由领涨切入转弱(动量{rs_m:.1f})")
        parts.append(f"60日高位{pos60:.0f}%")
        score = max(0.0, crowd - 70.0) * 1.6 + max(0.0, 100.0 - rs_m) * 10.0 + (15.0 if quad == "Weakening" else 0.0)
        return "；".join(parts) + val_note, score

    # trend_breakdown
    parts = ["跌破MA60季度线" if broke_ma60_dn else "跌破MA20趋势线", f"5日{float(f['ret5']):.1f}%", f"RS动量走弱({rs_m:.1f})"]
    if rvol >= 1.1:
        parts.append(f"放量出逃({rvol:.2f}x)")
    score = abs(float(f["ret5"])) * 3.0 + max(0.0, 100.0 - rs_m) * 10.0 + (15.0 if broke_ma60_dn else 8.0)
    return "；".join(parts) + val_note, score


def _compute_leader_linkage(
    sectors_list: List[Dict[str, Any]],
    sector_signals: Dict[str, List[Dict[str, Any]]],
    leader_df: pd.DataFrame,
) -> List[Dict[str, Any]]:
    """Analyze sector-leader trend resonance for inflection & top momentum sectors."""
    sec_map = {s["sector"]: s for s in sectors_list}
    priority_secs: List[Tuple[str, str]] = []
    seen = set()

    for cat, label in (
        ("bottom_breakout", "底部启动"),
        ("trend_acceleration", "趋势突破"),
        ("crowding_warning", "拥挤预警"),
        ("trend_breakdown", "破位转弱"),
    ):
        for item in sector_signals.get(cat, []):
            sec = item["sector"]
            if sec not in seen:
                seen.add(sec)
                priority_secs.append((sec, label))

    for s in sectors_list[:10]:
        if s["sector"] not in seen:
            seen.add(s["sector"])
            priority_secs.append((s["sector"], "20日强势"))

    leader_groups = {name: grp.sort_values("date") for name, grp in leader_df.groupby("name")} if not leader_df.empty else {}

    out: List[Dict[str, Any]] = []
    for sec, source_tag in priority_secs[:18]:
        s = sec_map.get(sec)
        if not s or not s.get("lead_stock"):
            continue
        lname = s["lead_stock"]
        grp = leader_groups.get(lname)
        if grp is None or len(grp) < 25:
            out.append(
                {
                    "sector": sec,
                    "source_tag": source_tag,
                    "sector_ret_20d": s["ret_20d"],
                    "intra_breadth": s["intra_breadth"],
                    "lead_stock": lname,
                    "symbol": "",
                    "lead_ret_1d": s["lead_stock_pct"],
                    "lead_ret_5d": None,
                    "lead_ret_20d": None,
                    "lead_dist_ma20": None,
                    "lead_dist_ma60": None,
                    "excess_vs_sector": None,
                    "resonance": "待补日线",
                }
            )
            continue

        c = grp["close"].astype(float)
        last_c = float(c.iloc[-1])
        r1 = (last_c / float(c.iloc[-2]) - 1.0) * 100.0 if len(c) >= 2 else s["lead_stock_pct"]
        r5 = (last_c / float(c.iloc[-6]) - 1.0) * 100.0 if len(c) >= 6 else None
        r20 = (last_c / float(c.iloc[-21]) - 1.0) * 100.0 if len(c) >= 21 else None
        m20 = float(c.rolling(20).mean().iloc[-1])
        m60 = float(c.rolling(60).mean().iloc[-1]) if len(c) >= 60 else None
        d20 = (last_c / m20 - 1.0) * 100.0 if m20 > 0 else None
        d60 = (last_c / m60 - 1.0) * 100.0 if m60 and m60 > 0 else None
        ex_vs_sec = (r20 - s["ret_20d"]) if (r20 is not None and s["ret_20d"] is not None) else None

        # Resonance classification
        if (d20 is not None and d20 > 0) and (d60 is None or d60 > 0) and s["intra_breadth"] >= 50:
            res = "🔥 板股共振"
        elif (ex_vs_sec is not None and ex_vs_sec >= 8.0) and s["intra_breadth"] < 40:
            res = "⚠️ 龙头独舞"
        elif (d20 is not None and d20 > 0) and (ex_vs_sec is not None and ex_vs_sec > 0):
            res = "⚡ 龙头领跑"
        elif s["intra_breadth"] >= 55:
            res = "🧩 板块普涨"
        else:
            res = "🔍 弱势跟风"

        out.append(
            {
                "sector": sec,
                "source_tag": source_tag,
                "sector_ret_20d": s["ret_20d"],
                "intra_breadth": s["intra_breadth"],
                "lead_stock": lname,
                "symbol": str(grp["symbol"].iloc[-1]),
                "lead_ret_1d": _safe_float(r1, 2),
                "lead_ret_5d": _safe_float(r5, 2),
                "lead_ret_20d": _safe_float(r20, 2),
                "lead_dist_ma20": _safe_float(d20, 1),
                "lead_dist_ma60": _safe_float(d60, 1),
                "excess_vs_sector": _safe_float(ex_vs_sec, 1),
                "resonance": res,
            }
        )
    return out
