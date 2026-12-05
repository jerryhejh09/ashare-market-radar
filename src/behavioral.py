"""Top-trader 'market-feel' (盘感量化) behavioral analytics engine.

Implements three institutional/active-trader behavioral lenses with zero lookahead,
qualitative regime classification, 160D historical context, and full formula traceability:
1. 「大跌日逆势抗跌榜」 (Down-Day Resilience & Hidden Leadership Leaderboard)
2. 「突破赚钱效应温度计（假突破率）」 (Volume-Breakout Follow-Through Thermometer & False-Breakout Rate)
3. 「量价异常背离雷达（放量滞涨 & 缩量抗跌）」 (Wyckoff Effort-vs-Result Volume-Price Divergence Radar)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


def _sf(val: Any, ndigits: int = 2, default: Optional[float] = None) -> Optional[float]:
    if val is None or (isinstance(val, (float, np.floating)) and (np.isnan(val) or np.isinf(val))):
        return default
    try:
        v = float(val)
        if math.isnan(v) or math.isinf(v):
            return default
        return round(v, ndigits)
    except (ValueError, TypeError):
        return default


def _pct_rank_rolling(series: pd.Series, window: int = 252) -> pd.Series:
    def _rank_last(arr: np.ndarray) -> float:
        valid = arr[~np.isnan(arr)]
        if len(valid) < 15:
            return np.nan
        last = valid[-1]
        return float(np.sum(valid <= last) / len(valid) * 100.0)

    return series.rolling(window=window, min_periods=20).apply(_rank_last, raw=True)


def _series_1y_stats(s: pd.Series, window: int = 252) -> Dict[str, Optional[float]]:
    valid = s.dropna().tail(window)
    if valid.empty:
        return {"cur": None, "pct": None, "min": None, "med": None, "max": None}
    cur = float(valid.iloc[-1])
    pct = float((valid <= cur).mean() * 100.0)
    return {
        "cur": round(cur, 1),
        "pct": round(pct, 1),
        "min": round(float(valid.min()), 1),
        "med": round(float(valid.median()), 1),
        "max": round(float(valid.max()), 1),
    }


def _pos_label(pct: Optional[float]) -> str:
    if pct is None:
        return "暂无历史分位"
    if pct <= 15:
        return "近1年极低冰点"
    if pct <= 35:
        return "近1年偏低位"
    if pct <= 65:
        return "近1年中位区"
    if pct <= 85:
        return "近1年偏高位"
    return "近1年极高位"


def compute_trader_feel(
    bench_df: pd.DataFrame,
    sec_close: pd.DataFrame,
    sec_open: pd.DataFrame,
    sec_high: pd.DataFrame,
    sec_low: pd.DataFrame,
    sec_amount: pd.DataFrame,
    snap_df: Optional[pd.DataFrame],
    sectors_list: List[Dict[str, Any]],
    include_backtest: bool = True,
) -> Dict[str, Any]:
    """Compute all three behavioral 'market-feel' modules for a sector universe."""
    common_dates = bench_df.index.intersection(sec_close.index)
    if len(common_dates) < 25 or sec_close.shape[1] == 0:
        return {
            "available": False,
            "reason": "有效交易日不足25天或行业为空",
            "down_day_resilience": {"available": False, "leaders_all": [], "leaders_offensive": []},
            "breakout_thermometer": {"available": False, "recent_cases": [], "history": {"dates": [], "temp_score": [], "false_rate": [], "bench_close": []}},
            "volume_price_divergence": {"available": False, "high_vol_stalling": [], "low_vol_stabilizing": [], "scatter": []},
            "sector_tags_map": {},
        }

    bc = bench_df.loc[common_dates, "close"].astype(float)
    b_amt = bench_df.loc[common_dates, "amount"].astype(float).fillna(0.0)

    cols = list(sec_close.columns)
    sc = sec_close.loc[common_dates, cols].astype(float)
    so = sec_open.reindex(index=common_dates, columns=cols).astype(float).combine_first(sc)
    sh = sec_high.reindex(index=common_dates, columns=cols).astype(float).combine_first(sc)
    sl = sec_low.reindex(index=common_dates, columns=cols).astype(float).combine_first(sc)
    sa = sec_amount.reindex(index=common_dates, columns=cols).astype(float).fillna(0.0)

    sec_meta_map = {s["sector"]: s for s in sectors_list}
    snap_map = (
        snap_df.set_index("sector").to_dict(orient="index")
        if snap_df is not None and not snap_df.empty and "sector" in snap_df.columns
        else {}
    )

    latest_date = str(common_dates[-1])

    # 1. Down-Day Resilience Leaderboard
    resilience, res_sec_map = _compute_down_day_resilience(
        common_dates=common_dates,
        bc=bc,
        sc=sc,
        so=so,
        sa=sa,
        sec_meta_map=sec_meta_map,
        snap_map=snap_map,
        include_backtest=include_backtest,
    )

    # 2. Breakout Profit-Effect Thermometer (False-Breakout Rate)
    thermometer, brk_sec_map = _compute_breakout_thermometer(
        common_dates=common_dates,
        bc=bc,
        sc=sc,
        so=so,
        sa=sa,
        sec_meta_map=sec_meta_map,
    )

    # 3. Volume-Price Anomaly Divergence Radar (Effort vs Result)
    vp_divergence, vp_sec_map = _compute_vp_divergence(
        common_dates=common_dates,
        bc=bc,
        b_amt=b_amt,
        sc=sc,
        so=so,
        sh=sh,
        sl=sl,
        sa=sa,
        sec_meta_map=sec_meta_map,
        include_backtest=include_backtest,
    )

    sector_tags_map: Dict[str, Dict[str, Any]] = {}
    for sec in cols:
        r_info = res_sec_map.get(sec, {})
        b_info = brk_sec_map.get(sec)
        v_info = vp_sec_map.get(sec, {})
        sector_tags_map[sec] = {
            "down_day_excess": r_info.get("avg_excess"),
            "down_day_weighted_excess": r_info.get("weighted_excess"),
            "down_day_buck_str": r_info.get("buck_str", "--"),
            "down_day_role": r_info.get("role_tag", ""),
            "down_day_role_cls": r_info.get("role_cls", "neutral"),
            "vp_tag": v_info.get("vp_tag", ""),
            "vp_cls": v_info.get("vp_cls", ""),
            "vp_detail": v_info.get("vp_detail", ""),
            "upper_wick_pct": v_info.get("upper_wick_pct"),
            "latest_breakout": b_info,
        }

    return {
        "available": True,
        "latest_date": latest_date,
        "down_day_resilience": resilience,
        "breakout_thermometer": thermometer,
        "volume_price_divergence": vp_divergence,
        "sector_tags_map": sector_tags_map,
    }


# ---------------------------------------------------------------------------
# 1. 「大跌日逆势抗跌榜」 (Down-Day Resilience & Hidden Leadership)
# ---------------------------------------------------------------------------
def _select_recent_down_days(bret1: pd.Series) -> Tuple[pd.Series, int, str]:
    """Select recent market down-days with adaptive fallback for low-volatility regimes."""
    valid = bret1.dropna()
    if valid.empty:
        return pd.Series(dtype=float), 0, "无有效涨跌序列"

    # Primary: benchmark daily drop <= -0.80% in last 25 trading days (keep latest up to 6)
    w25 = valid.tail(25)
    dd_strict = w25[w25 <= -0.80]
    if len(dd_strict) >= 3:
        return dd_strict.tail(6), 25, "近25交易日大盘跌幅 ≤ -0.80% 大跌日"

    # Secondary: widen to 40 trading days for <= -0.80%
    w40 = valid.tail(40)
    dd_40 = w40[w40 <= -0.80]
    if len(dd_40) >= 3:
        return dd_40.tail(6), 40, "近40交易日大盘跌幅 ≤ -0.80% 大跌日"

    # Low-volatility fallback: take worst up to 5 negative days (< -0.10%) in last 30 trading days
    w30 = valid.tail(30)
    neg = w30[w30 < -0.10]
    if len(neg) >= 1:
        worst_dates = neg.nsmallest(min(5, len(neg))).sort_index()
        return worst_dates, 30, "近30交易日大盘显著回调日（低波环境自适应回退）"

    return pd.Series(dtype=float), 30, "近期基准指数无明显下跌交易日"


def _compute_down_day_resilience(
    common_dates: pd.Index,
    bc: pd.Series,
    sc: pd.DataFrame,
    so: pd.DataFrame,
    sa: pd.DataFrame,
    sec_meta_map: Dict[str, Dict[str, Any]],
    snap_map: Dict[str, Dict[str, Any]],
    include_backtest: bool,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    bret1 = bc.pct_change(1) * 100.0
    sret1 = sc.pct_change(1) * 100.0
    rvol1_df = sa / sa.rolling(20, min_periods=5).mean().replace(0, np.nan)

    dd_series, win_days, win_mode = _select_recent_down_days(bret1)
    formula_txt = (
        "筛选窗口内基准指数大跌日（默认单日跌幅≤-0.80%，取最近最多6次）；"
        "计算各行业在大跌日的算术均超额 AvgExcess = Mean(行业当日% - 基准当日%)、"
        "时间递增加权超额 WeightedExcess、逆势收红次数（行业当日>0%）及收阳承接次数（收盘≥开盘）。"
        "核心分层（经300+日历史回测验证）：将「🌟低位逆势潜龙（60日位置≤55% 且 拥挤度≤75% 且 均超额≥+0.35%）」"
        "与「🛡️高拥挤避险盾 / 🏔️高位抗跌（位置>55%或拥挤度>75%）」及「⚠️抗跌转补跌」严格剥离，精准锁定低位暗中吸筹的下轮主线。"
    )

    if dd_series.empty:
        return (
            {
                "available": False,
                "window_days": win_days,
                "window_mode": win_mode,
                "down_day_count": 0,
                "avg_bench_drop": None,
                "down_days": [],
                "verdict": "暂无大跌样本",
                "verdict_cls": "neutral",
                "summary": "观察窗口内大盘未出现有效下跌日，暂不构成逆势抗跌检验条件。",
                "leaders_all": [],
                "leaders_offensive": [],
                "defensive_shields": [],
                "catchdown_warnings": [],
                "formula": formula_txt,
                "backtest": {"available": False},
            },
            {},
        )

    dd_dates = list(dd_series.index)
    n_dd = len(dd_dates)
    weights = np.arange(1, n_dd + 1, dtype=float)
    weights = weights / weights.sum()

    down_days_meta: List[Dict[str, Any]] = []
    for dt in dd_dates:
        b_r = float(dd_series.loc[dt])
        row_r = sret1.loc[dt].dropna()
        n_sec = len(row_r)
        beat_pct = float((row_r > b_r).sum() / n_sec * 100.0) if n_sec > 0 else 0.0
        buck_pct = float((row_r > 0.0).sum() / n_sec * 100.0) if n_sec > 0 else 0.0
        down_days_meta.append(
            {
                "date": str(dt),
                "bench_ret": round(b_r, 2),
                "beat_pct": round(beat_pct, 1),
                "buck_pct": round(buck_pct, 1),
            }
        )

    sec_map_out: Dict[str, Dict[str, Any]] = {}
    items_all: List[Dict[str, Any]] = []

    for sec in sc.columns:
        sr = sret1.loc[dd_dates, sec]
        if sr.isna().all():
            continue
        sr_filled = sr.fillna(dd_series)
        ex_arr = (sr_filled - dd_series).to_numpy(dtype=float)
        ret_arr = sr_filled.to_numpy(dtype=float)
        yang_arr = (sc.loc[dd_dates, sec] >= so.loc[dd_dates, sec]).to_numpy(dtype=bool)
        rv_arr = rvol1_df.loc[dd_dates, sec].fillna(1.0).to_numpy(dtype=float)

        avg_ex = float(np.mean(ex_arr))
        w_ex = float(np.sum(ex_arr * weights))
        avg_ret = float(np.mean(ret_arr))
        latest_dd_ret = float(ret_arr[-1])
        latest_dd_ex = float(ex_arr[-1])
        buck_cnt = int(np.sum(ret_arr > 0.0))
        yang_cnt = int(np.sum(yang_arr))
        win_cnt = int(np.sum(ex_arr > 0.0))
        dd_rvol = float(np.mean(rv_arr))

        meta = sec_meta_map.get(sec, {})
        crowd = float(meta.get("crowding_pct") or 50.0)
        pos_60d = float(meta.get("pos_60d") or 50.0)
        rs_mom = float(meta.get("rs_mom") or 100.0)
        rs_ratio = float(meta.get("rs_ratio") or 100.0)
        ret_5d = float(meta.get("ret_5d") or 0.0)
        dist_ma20 = float(meta.get("dist_ma20") or 0.0)
        sig_tags = meta.get("signal_tags") or []
        lead_stock = str(meta.get("lead_stock") or "")

        snap_row = snap_map.get(sec, {})
        net_inflow = _sf(snap_row.get("net_inflow"), 2) if snap_row else None

        # Archetype classification (empirically separating low-pos/uncrowded hidden leaders from high-pos/crowded refuges)
        is_broken = ("破位转弱" in sig_tags) or (ret_5d <= -2.5 and latest_dd_ex < -0.3)
        is_low_clean = (pos_60d <= 55.0) and (crowd <= 75.0)

        if avg_ex <= 0.0:
            role_tag, role_cls, role_note = "随大盘波动", "neutral", "大跌日未展现显著超额抗跌"
        elif is_broken:
            role_tag, role_cls = "⚠️ 抗跌转补跌", "bearish"
            role_note = "前期曾逆势抗跌，但近期均线破位走弱，警惕强势板块末端补跌风险"
        elif crowd > 75.0:
            role_tag, role_cls = "🛡️ 高拥挤避险盾", "warning"
            role_note = f"抗跌源于防御抱团，但拥挤度已达 {crowd:.0f}% 偏高区间，大盘企稳后谨防资金高低切抽血"
        elif not is_low_clean:
            role_tag, role_cls = "🏔️ 高位强势护盘", "neutral"
            role_note = f"处于60日较高位置({pos_60d:.0f}%)，属强势趋势抗跌，左侧赔率弱于低位潜龙"
        elif avg_ex >= 0.35 and (rs_mom >= 98.5 or buck_cnt >= 2 or (net_inflow is not None and net_inflow >= 1.0)):
            role_tag, role_cls = "🌟 低位逆势潜龙", "bullish"
            inflow_txt = f" · 当日净流入+{net_inflow:.1f}亿" if (net_inflow is not None and net_inflow >= 1.0) else ""
            role_note = f"60日低中位({pos_60d:.0f}%)且筹码干净(拥挤度{crowd:.0f}%){inflow_txt}，大跌日反复抗跌吸筹，最具下轮领涨潜质"
        elif yang_cnt >= max(2, math.ceil(n_dd * 0.5)) or (net_inflow is not None and net_inflow > 0.3):
            role_tag, role_cls = "💰 恐慌吸筹承接", "cool"
            role_note = f"低位筹码干净({crowd:.0f}%)，大跌日 {yang_cnt}/{n_dd} 次低开高走收阳，恐慌盘获资金主动承接"
        else:
            role_tag, role_cls = "⚓ 低位抗跌观察", "cool"
            role_note = f"处于低中位({pos_60d:.0f}%)且近 {n_dd} 个大跌日跑赢基准 {win_cnt} 次，观察放量确认信号"

        # Composite score prioritizes low-pos clean hidden leaders + recency-weighted excess + bucking/yang support
        score = (
            w_ex * 15.0
            + avg_ex * 10.0
            + (buck_cnt / n_dd) * 16.0
            + (yang_cnt / n_dd) * 9.0
            + (8.0 if (is_low_clean and avg_ex >= 0.35) else 0.0)
            + (4.0 if (net_inflow is not None and net_inflow > 0.5) else 0.0)
            - (28.0 if is_broken else 0.0)
            - (7.0 if crowd >= 82.0 else 0.0)
        )

        day_details = [
            {
                "date": str(dd_dates[k]),
                "bench_ret": round(float(dd_series.iloc[k]), 2),
                "sec_ret": round(float(ret_arr[k]), 2),
                "excess": round(float(ex_arr[k]), 2),
                "is_yang": bool(yang_arr[k]),
            }
            for k in range(n_dd)
        ]

        item = {
            "sector": sec,
            "score": round(score, 1),
            "avg_excess": round(avg_ex, 2),
            "weighted_excess": round(w_ex, 2),
            "avg_ret": round(avg_ret, 2),
            "latest_dd_ret": round(latest_dd_ret, 2),
            "latest_dd_excess": round(latest_dd_ex, 2),
            "buck_count": buck_cnt,
            "yang_count": yang_cnt,
            "win_count": win_cnt,
            "down_day_count": n_dd,
            "buck_str": f"{buck_cnt}/{n_dd} 逆势收红",
            "dd_rvol": round(dd_rvol, 2),
            "pos_60d": round(pos_60d, 1),
            "crowding_pct": round(crowd, 1),
            "rs_ratio": round(rs_ratio, 2),
            "rs_mom": round(rs_mom, 2),
            "dist_ma20": round(dist_ma20, 2),
            "net_inflow": net_inflow,
            "lead_stock": lead_stock,
            "pe_ttm": meta.get("pe_ttm"),
            "div_yield": meta.get("div_yield"),
            "role_tag": role_tag,
            "role_cls": role_cls,
            "role_note": role_note,
            "is_low_clean": is_low_clean,
            "is_broken": is_broken,
            "day_details": day_details,
        }
        items_all.append(item)
        sec_map_out[sec] = item

    # Sort resilient candidates: all resilient (by raw weighted/avg excess + bucking) vs clean low-pos hidden leaders
    resilient_valid = [x for x in items_all if x["avg_excess"] > 0.05 and not x["is_broken"]]
    resilient_all_sorted = sorted(resilient_valid, key=lambda x: (x["weighted_excess"] * 0.6 + x["avg_excess"] * 0.4), reverse=True)

    offensive = sorted(
        [x for x in resilient_valid if x["is_low_clean"] and x["avg_excess"] >= 0.25],
        key=lambda x: x["score"],
        reverse=True,
    )
    shields = sorted(
        [x for x in resilient_valid if not x["is_low_clean"]],
        key=lambda x: x["avg_excess"],
        reverse=True,
    )
    catchdowns = sorted(
        [x for x in items_all if x["avg_excess"] >= 0.40 and x["is_broken"]],
        key=lambda x: x["avg_excess"],
        reverse=True,
    )

    avg_bench_drop = round(float(dd_series.mean()), 2)
    top_off_names = [x["sector"] for x in offensive[:4]]
    top_sh_names = [x["sector"] for x in shields[:2]]

    # Qualitative diagnosis
    if top_off_names and top_sh_names:
        verdict = "抱团护盘 · 低位潜龙吸筹"
        verdict_cls = "cool"
        summary = (
            f"近 {n_dd} 个大跌日（基准均值 {avg_bench_drop:+.2f}%）呈现双层抗跌结构："
            f"表层是高拥挤/高位方向「{'、'.join(top_sh_names)}」防御护盘（企稳后赔率一般）；"
            f"更有价值的暗线是低位非拥挤的「{'、'.join(top_off_names)}」反复逆势抗跌收阳，属主力借急跌低位拿货的下轮潜伏池。"
        )
    elif top_off_names:
        verdict = "低位潜龙暗中承接"
        verdict_cls = "bullish"
        summary = (
            f"近 {n_dd} 个大跌日（基准均值 {avg_bench_drop:+.2f}%）中，低位干净筹码方向「{'、'.join(top_off_names)}」显著抗跌收阳，"
            "具备极佳的左侧赔率与下轮领涨潜质。"
        )
    elif top_sh_names:
        verdict = "纯避险抱团主导"
        verdict_cls = "warning"
        summary = f"近 {n_dd} 个大跌日主要由高位/高拥挤防御盾「{'、'.join(top_sh_names)}」抗跌，低位成长/周期尚未出现集中承接。"
    else:
        verdict = "泥沙俱下 · 弱承接"
        verdict_cls = "neutral"
        summary = f"近 {n_dd} 个大跌日（基准均值 {avg_bench_drop:+.2f}%）中逆势板块稀少，市场尚在寻底出清。"

    bt_res = _backtest_down_day_resilience(common_dates, bc, sc, sa) if include_backtest else {"available": False}

    return (
        {
            "available": True,
            "window_days": win_days,
            "window_mode": win_mode,
            "down_day_count": n_dd,
            "avg_bench_drop": avg_bench_drop,
            "down_days": down_days_meta,
            "verdict": verdict,
            "verdict_cls": verdict_cls,
            "summary": summary,
            "leaders_all": resilient_all_sorted[:10],
            "leaders_offensive": offensive[:10],
            "defensive_shields": shields[:6],
            "catchdown_warnings": catchdowns[:5],
            "formula": formula_txt,
            "backtest": bt_res,
        },
        sec_map_out,
    )


def _backtest_down_day_resilience(
    common_dates: pd.Index,
    bc: pd.Series,
    sc: pd.DataFrame,
    sa: pd.DataFrame,
) -> Dict[str, Any]:
    """Zero-lookahead backtest comparing Low-Pos Non-Crowded Down-Day Resilient sectors vs High-Pos/Crowded Shields."""
    n = len(common_dates)
    if n < 110:
        return {"available": False}

    bret1 = bc.pct_change(1) * 100.0
    sret1 = sc.pct_change(1) * 100.0
    sret5 = (sc / sc.shift(5) - 1.0) * 100.0
    low60 = sc.rolling(60, min_periods=20).min()
    high60 = sc.rolling(60, min_periods=20).max()
    pos60 = (sc - low60) / (high60 - low60).replace(0, np.nan) * 100.0
    tot5 = sa.rolling(5).mean().sum(axis=1).replace(0, np.nan)
    share5 = sa.rolling(5).mean().div(tot5, axis=0) * 100.0
    crowd = _pct_rank_rolling_df(share5, 252)

    low_ex20: List[float] = []
    high_ex20: List[float] = []
    last_eval = -999

    for i in range(65, n - 20):
        if pd.isna(bret1.iloc[i]) or float(bret1.iloc[i]) > -0.80 or (i - last_eval < 10):
            continue
        w = bret1.iloc[max(1, i - 24) : i + 1]
        dd = w[w <= -0.80].tail(6)
        if len(dd) < 3:
            continue

        last_eval = i
        ex_mean = sret1.loc[dd.index].sub(dd, axis=0).mean()
        cr_row = crowd.iloc[i].fillna(50.0)
        p60_row = pos60.iloc[i].fillna(50.0)
        r5_row = sret5.iloc[i].fillna(0.0)
        b_f20 = (float(bc.iloc[i + 20]) / float(bc.iloc[i]) - 1.0) * 100.0

        for sec in sc.columns:
            if pd.isna(ex_mean[sec]) or float(ex_mean[sec]) <= 0.35 or float(r5_row[sec]) <= -3.0:
                continue
            c0 = float(sc[sec].iloc[i])
            c20 = float(sc[sec].iloc[i + 20])
            if c0 <= 0 or math.isnan(c20):
                continue
            f20_ex = (c20 / c0 - 1.0) * 100.0 - b_f20
            if float(p60_row[sec]) <= 55.0 and float(cr_row[sec]) <= 75.0:
                low_ex20.append(f20_ex)
            else:
                high_ex20.append(f20_ex)

    if not low_ex20:
        return {"available": False}

    arr_low = np.array(low_ex20, dtype=float)
    arr_high = np.array(high_ex20, dtype=float) if high_ex20 else np.array([0.0])
    return {
        "available": True,
        "low_clean_count": len(low_ex20),
        "low_clean_excess_20d": round(float(np.mean(arr_low)), 2),
        "low_clean_win_20d": round(float(np.mean(arr_low > 0) * 100.0), 1),
        "high_shield_count": len(high_ex20),
        "high_shield_excess_20d": round(float(np.mean(arr_high)), 2) if high_ex20 else None,
        "high_shield_win_20d": round(float(np.mean(arr_high > 0) * 100.0), 1) if high_ex20 else None,
    }


def _pct_rank_rolling_df(df: pd.DataFrame, window: int = 252) -> pd.DataFrame:
    out = {}
    for col in df.columns:
        out[col] = _pct_rank_rolling(df[col], window=window)
    return pd.DataFrame(out, index=df.index)


# ---------------------------------------------------------------------------
# 2. 「突破赚钱效应温度计（假突破率）」 (Volume-Breakout Follow-Through Thermometer)
# ---------------------------------------------------------------------------
def _compute_breakout_thermometer(
    common_dates: pd.Index,
    bc: pd.Series,
    sc: pd.DataFrame,
    so: pd.DataFrame,
    sa: pd.DataFrame,
    sec_meta_map: Dict[str, Dict[str, Any]],
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    n = len(common_dates)
    sret1 = sc.pct_change(1) * 100.0
    ma20 = sc.rolling(20, min_periods=15).mean()
    prev_h20 = sc.shift(1).rolling(20, min_periods=15).max()
    prev_h10 = sc.shift(1).rolling(10, min_periods=8).max()
    amt_ma20_prev = sa.shift(1).rolling(20, min_periods=10).mean().replace(0, np.nan)
    rvol1 = sa / amt_ma20_prev

    # Zero-lookahead breakout event definition at bar t:
    # (Close breaks 20D prior high OR reclaims MA20 + 10D high) + 1D gain >= 1.8% + bullish close >= open + RVOL >= 1.25x
    raw_brk = (
        ((sc >= prev_h20) | ((sc >= prev_h10) & (sc >= ma20) & (sc.shift(1) < ma20.shift(1))))
        & (sret1 >= 1.8)
        & (sc >= so)
        & (rvol1 >= 1.25)
    )

    # Per-sector 5-trading-day cooldown (strictly causal forward pass)
    brk_mask = pd.DataFrame(False, index=common_dates, columns=sc.columns)
    for col in sc.columns:
        arr = raw_brk[col].to_numpy(dtype=bool)
        clean = np.zeros(n, dtype=bool)
        last_fire = -999
        for i in range(n):
            if arr[i] and (i - last_fire >= 5):
                clean[i] = True
                last_fire = i
        brk_mask[col] = clean

    formula_txt = (
        "放量突破定义（无未来函数）：行业收盘创过去20日新高（或放量上穿MA20且创10日新高）+ 当日涨幅≥+1.8%且收阳 + "
        "当日成交额≥前20日均量1.25倍（同行业5日冷却去重）。"
        "在今日 T，仅统计已完整走完5日窗口的历史突破样本（触发日 t ≤ T-5）计算5日真实胜率与假突破率；"
        "假突破判定：突破后第5日跌破突破收盘价超 -1.0%，或第3日与第5日均处于亏损状态（冲高回落被套）。"
        "温度计得分(0-100) = 0.45×5日胜率 + 0.25×(100-假突破率) + 0.30×均值映射分。"
    )

    # Precompute forward returns strictly indexed by trigger bar k (used ONLY when k + h <= t!)
    fwd3_df = (sc.shift(-3) / sc - 1.0) * 100.0
    fwd5_df = (sc.shift(-5) / sc - 1.0) * 100.0
    bfwd5_s = (bc.shift(-5) / bc - 1.0) * 100.0

    brk_np = brk_mask.to_numpy(dtype=bool)
    f3_np = fwd3_df.to_numpy(dtype=float)
    f5_np = fwd5_df.to_numpy(dtype=float)

    # Rolling historical series (zero lookahead: at bar t, only inspect k <= t - 5!)
    temp_hist = np.full(n, np.nan, dtype=float)
    false_hist = np.full(n, np.nan, dtype=float)

    for t in range(30, n):
        end_k = t - 4  # exclusive upper bound -> k <= t - 5 so k + 5 <= t!
        if end_k <= 20:
            continue
        start_k = max(20, t - 20)
        sub_b = brk_np[start_k:end_k]
        cnt = int(sub_b.sum())
        if cnt < 3 and t >= 26:
            # Adaptive widen up to 35 trading days in quiet markets (still strictly k <= t - 5!)
            start_k = max(20, t - 35)
            sub_b = brk_np[start_k:end_k]
            cnt = int(sub_b.sum())
        if cnt >= 2:
            v5 = f5_np[start_k:end_k][sub_b]
            v3 = f3_np[start_k:end_k][sub_b]
            valid_mask = ~np.isnan(v5)
            v5 = v5[valid_mask]
            v3 = v3[valid_mask]
            if len(v5) >= 2:
                win5 = float(np.mean(v5 > 0.0) * 100.0)
                false_r = float(np.mean((v5 <= -1.0) | ((v3 < 0.0) & (v5 < 0.0))) * 100.0)
                avg5 = float(np.mean(v5))
                avg_score = float(np.clip((avg5 + 4.0) / 8.0 * 100.0, 0.0, 100.0))
                temp_hist[t] = round(float(np.clip(0.45 * win5 + 0.25 * (100.0 - false_r) + 0.30 * avg_score, 0.0, 100.0)), 1)
                false_hist[t] = round(false_r, 1)

    # Forward-fill short quiet gaps (strictly causal ffill, limit 8 bars)
    temp_s = pd.Series(temp_hist, index=common_dates).ffill(limit=8)
    false_s = pd.Series(false_hist, index=common_dates).ffill(limit=8)

    # Detailed evaluation at latest bar T = n - 1
    t_now = n - 1
    eval_win = 20
    start_5d = max(20, t_now - 20)
    end_5d = max(20, t_now - 4)  # k <= t_now - 5
    if int(brk_np[start_5d:end_5d].sum()) < 4 and n > 30:
        eval_win = 35
        start_5d = max(20, t_now - 35)

    start_3d = max(20, t_now - max(18, eval_win - 2))
    end_3d = max(20, t_now - 2)  # k <= t_now - 3

    # Collect 5D settled events
    recs_5d: List[Dict[str, Any]] = []
    for k in range(start_5d, end_5d):
        dt_k = str(common_dates[k])
        bf5 = float(bfwd5_s.iloc[k]) if pd.notna(bfwd5_s.iloc[k]) else 0.0
        for j, sec in enumerate(sc.columns):
            if not brk_np[k, j]:
                continue
            r3 = float(f3_np[k, j])
            r5 = float(f5_np[k, j])
            if math.isnan(r5):
                continue
            ex5 = r5 - bf5
            is_false = bool((r5 <= -1.0) or (r3 < 0.0 and r5 < 0.0))
            if r5 >= 1.5 and not is_false:
                outcome, out_cls = "✅ 真突破走强", "bullish"
            elif is_false:
                outcome, out_cls = "❌ 假突破吃面", "bearish"
            elif r5 > 0:
                outcome, out_cls = "🟢 小幅收正", "cool"
            else:
                outcome, out_cls = "⚪ 冲高回吐", "neutral"

            recs_5d.append(
                {
                    "date": dt_k,
                    "sector": sec,
                    "brk_ret_1d": round(float(sret1.iloc[k, j]), 2),
                    "brk_rvol": round(float(rvol1.iloc[k, j]), 2),
                    "ret_3d": round(r3, 2) if not math.isnan(r3) else None,
                    "ret_5d": round(r5, 2),
                    "excess_5d": round(ex5, 2),
                    "is_false": is_false,
                    "outcome": outcome,
                    "outcome_cls": out_cls,
                    "settled": True,
                }
            )

    # Collect 3D settled stats
    v3_all: List[float] = []
    for k in range(start_3d, end_3d):
        for j in range(len(sc.columns)):
            if brk_np[k, j] and not math.isnan(f3_np[k, j]):
                v3_all.append(float(f3_np[k, j]))

    # Collect recent unsettled/pending breakouts (t_now - 4 <= k <= t_now)
    pending_recs: List[Dict[str, Any]] = []
    for k in range(max(20, end_5d), n):
        dt_k = str(common_dates[k])
        bars_held = t_now - k
        for j, sec in enumerate(sc.columns):
            if not brk_np[k, j]:
                continue
            r3_known = round(float(f3_np[k, j]), 2) if (k + 3 <= t_now and not math.isnan(f3_np[k, j])) else None
            hold_ret = round((float(sc.iloc[t_now, j]) / float(sc.iloc[k, j]) - 1.0) * 100.0, 2) if bars_held > 0 else 0.0
            pending_recs.append(
                {
                    "date": dt_k,
                    "sector": sec,
                    "brk_ret_1d": round(float(sret1.iloc[k, j]), 2),
                    "brk_rvol": round(float(rvol1.iloc[k, j]), 2),
                    "ret_3d": r3_known,
                    "ret_5d": None,
                    "excess_5d": None,
                    "hold_ret": hold_ret,
                    "bars_held": bars_held,
                    "is_false": False,
                    "outcome": f"⏳ 待验证({bars_held}日{hold_ret:+.1f}%)" if bars_held > 0 else "🆕 今日新突破",
                    "outcome_cls": "neutral",
                    "settled": False,
                }
            )

    n5 = len(recs_5d)
    n3 = len(v3_all)
    win_rate_3d = round(float(np.mean(np.array(v3_all) > 0.0) * 100.0), 1) if n3 > 0 else None
    avg_ret_3d = round(float(np.mean(v3_all)), 2) if n3 > 0 else None

    if n5 > 0:
        arr5 = np.array([r["ret_5d"] for r in recs_5d], dtype=float)
        arr_ex5 = np.array([r["excess_5d"] for r in recs_5d], dtype=float)
        arr_false = np.array([r["is_false"] for r in recs_5d], dtype=bool)
        win_rate_5d = round(float(np.mean(arr5 > 0.0) * 100.0), 1)
        loss_rate_5d = round(100.0 - win_rate_5d, 1)
        false_rate = round(float(np.mean(arr_false) * 100.0), 1)
        avg_ret_5d = round(float(np.mean(arr5)), 2)
        avg_ex_5d = round(float(np.mean(arr_ex5)), 2)
        avg_score = float(np.clip((avg_ret_5d + 4.0) / 8.0 * 100.0, 0.0, 100.0))
        score_now = round(float(np.clip(0.45 * win_rate_5d + 0.25 * (100.0 - false_rate) + 0.30 * avg_score, 0.0, 100.0)), 1)
    elif pd.notna(temp_s.iloc[-1]):
        score_now = round(float(temp_s.iloc[-1]), 1)
        false_rate = round(float(false_s.iloc[-1]), 1) if pd.notna(false_s.iloc[-1]) else None
        win_rate_5d = None
        loss_rate_5d = None
        avg_ret_5d = None
        avg_ex_5d = None
    else:
        score_now = None
        false_rate = None
        win_rate_5d = None
        loss_rate_5d = None
        avg_ret_5d = None
        avg_ex_5d = None

    stats_1y = _series_1y_stats(temp_s)
    if score_now is not None and stats_1y["cur"] is None:
        stats_1y["cur"] = score_now

    # Qualitative zone & trader guidance
    if score_now is None:
        zone, zone_cls = "样本稀少 · 观望", "neutral"
        summary = "近期满足严格放量突破标准的板块极少，市场缺乏右侧进攻信号，以左侧缩量低吸观察为主。"
    elif score_now >= 60.0 and (false_rate is not None and false_rate <= 40.0):
        zone, zone_cls = "右侧追涨奖励期", "bullish"
        summary = (
            f"突破温度 {score_now} 分（近 {eval_win} 日内 {n5} 次放量突破，5日赚钱胜率 {win_rate_5d}%、假突破率仅 {false_rate}%、"
            f"平均延续收益 {avg_ret_5d:+.2f}%）。市场对右侧放量突破给予正反馈，主线放量突围时可顺势跟随。"
        )
    elif score_now <= 38.0 or (false_rate is not None and false_rate >= 58.0):
        zone, zone_cls = "假突破绞肉机 · 忌追高", "bearish"
        summary = (
            f"突破温度仅 {score_now} 分（近 {eval_win} 日已验证 {n5} 次放量突破，假突破吃面率高达 {false_rate}%，"
            f"5日胜率仅 {win_rate_5d}%，追高5日均亏 {avg_ret_5d:+.2f}%）。"
            "当前盘面属于典型“追涨杀跌绞肉机”，见到脉冲大阳线切忌右侧追高，仅适合在缩量回踩支撑时左侧低吸。"
        )
    else:
        zone, zone_cls = "突破分化试错期", "warning"
        summary = (
            f"突破温度 {score_now} 分（近 {eval_win} 日 {n5} 次突破样本，5日胜率 {win_rate_5d}%、假突破率 {false_rate}%、"
            f"5日均值 {avg_ret_5d:+.2f}%）。右侧突破盈亏参半，仅低拥挤且板股共振的真主线能走出来，忌盲目追高跟风板块。"
        )

    # Combine recent cases (newest first: pending first, then settled)
    all_cases = sorted(pending_recs, key=lambda x: x["date"], reverse=True) + sorted(
        recs_5d, key=lambda x: x["date"], reverse=True
    )
    sec_latest_brk: Dict[str, Dict[str, Any]] = {}
    for c in all_cases:
        if c["sector"] not in sec_latest_brk:
            sec_latest_brk[c["sector"]] = c

    tail_n = min(160, n)
    hist_payload = {
        "dates": [str(d) for d in common_dates[-tail_n:]],
        "temp_score": [_sf(x, 1) for x in temp_s.iloc[-tail_n:]],
        "false_rate": [_sf(x, 1) for x in false_s.iloc[-tail_n:]],
        "bench_close": [_sf(x, 2) for x in bc.iloc[-tail_n:]],
    }

    return (
        {
            "available": score_now is not None or len(all_cases) > 0,
            "score": score_now,
            "zone": zone,
            "zone_cls": zone_cls,
            "pos_label": _pos_label(stats_1y["pct"]),
            "stats_1y": stats_1y,
            "eval_window_days": eval_win,
            "sample_5d": n5,
            "win_rate_5d": win_rate_5d,
            "loss_rate_5d": loss_rate_5d,
            "false_breakout_rate": false_rate,
            "avg_ret_5d": avg_ret_5d,
            "avg_excess_5d": avg_ex_5d,
            "sample_3d": n3,
            "win_rate_3d": win_rate_3d,
            "avg_ret_3d": avg_ret_3d,
            "pending_count": len(pending_recs),
            "summary": summary,
            "formula": formula_txt,
            "zones": [
                {"range": "温度 >= 60分 且 假突破 <= 40%", "label": "右侧追涨奖励期（好）", "meaning": "放量突破后大概率延续上涨，顺势追强胜率高", "is_current": score_now is not None and score_now >= 60.0 and (false_rate is not None and false_rate <= 40.0)},
                {"range": "温度 38 ~ 60分", "label": "突破分化试错期（中性）", "meaning": "真假突破参半，只做极少数低拥挤核心主线，忌无脑追跟风", "is_current": score_now is not None and 38.0 < score_now < 60.0 and not (false_rate is not None and false_rate >= 58.0)},
                {"range": "温度 <= 38分 或 假突破 >= 58%", "label": "假突破绞肉机（差）", "meaning": "追放量阳线大概率吃面被套，严禁右侧追高，仅适合回踩左侧低吸", "is_current": score_now is not None and (score_now <= 38.0 or (false_rate is not None and false_rate >= 58.0))},
                {"range": "假突破率标尺", "label": f"当前 {false_rate}%" if false_rate is not None else "--", "meaning": "<35% 突破扎实；40%~55% 分歧较大；>=58% 极易冲高回落被埋（每追4次约3次挨打）", "is_current": False},
            ],
            "recent_cases": all_cases[:20],
            "history": hist_payload,
        },
        sec_latest_brk,
    )


# ---------------------------------------------------------------------------
# 3. 「量价异常背离雷达（放量滞涨 & 缩量抗跌）」 (Wyckoff Effort vs Result)
# ---------------------------------------------------------------------------
def _compute_vp_divergence(
    common_dates: pd.Index,
    bc: pd.Series,
    b_amt: pd.Series,
    sc: pd.DataFrame,
    so: pd.DataFrame,
    sh: pd.DataFrame,
    sl: pd.DataFrame,
    sa: pd.DataFrame,
    sec_meta_map: Dict[str, Dict[str, Any]],
    include_backtest: bool,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    n = len(common_dates)
    bret1 = bc.pct_change(1) * 100.0
    mkt_rvol1 = b_amt / b_amt.rolling(20, min_periods=5).mean().replace(0, np.nan)

    sret1 = sc.pct_change(1) * 100.0
    sret3 = (sc / sc.shift(3) - 1.0) * 100.0
    sret5 = (sc / sc.shift(5) - 1.0) * 100.0
    min_r1_3d = sret1.rolling(3, min_periods=1).min()

    low60 = sc.rolling(60, min_periods=20).min()
    high60 = sc.rolling(60, min_periods=20).max()
    pos60 = (sc - low60) / (high60 - low60).replace(0, np.nan) * 100.0

    ma20 = sc.rolling(20, min_periods=10).mean()
    dist20 = (sc / ma20.replace(0, np.nan) - 1.0) * 100.0

    amt_ma20 = sa.rolling(20, min_periods=5).mean().replace(0, np.nan)
    rvol1 = sa / amt_ma20
    rvol5 = sa.rolling(5, min_periods=3).mean() / amt_ma20

    hl_span = (sh - sl).replace(0, np.nan)
    upper_wick = ((sh - sc) / hl_span).fillna(0.0).clip(0.0, 1.0)
    is_yin = sc < so

    amp_1d = ((sh - sl) / sc.shift(1).replace(0, np.nan) * 100.0).fillna(0.0)
    amp_ratio_5_20 = (amp_1d.rolling(5, min_periods=3).mean() / amp_1d.rolling(20, min_periods=5).mean().replace(0, np.nan)).fillna(1.0)

    tot5 = sa.rolling(5, min_periods=3).mean().sum(axis=1).replace(0, np.nan)
    share5 = sa.rolling(5, min_periods=3).mean().div(tot5, axis=0) * 100.0
    crowd_df = _pct_rank_rolling_df(share5, 252).fillna(50.0)

    rs_raw = 100.0 * sc.div(bc, axis=0)
    rs_ratio_df = 100.0 * (rs_raw.ewm(span=10, adjust=False).mean() / rs_raw.ewm(span=40, adjust=False).mean().replace(0, np.nan))
    rs_mom_df = (100.0 * (rs_ratio_df / rs_ratio_df.shift(10).replace(0, np.nan))).fillna(100.0)

    # Vectorized boolean masks across full history for both 160D count curve and optional backtest!
    pat_stall_5d = (
        (pos60 >= 52.0)
        & (crowd_df >= 70.0)
        & (rvol5 >= 1.16)
        & (sret5 >= -3.5)
        & (sret5 <= 1.8)
        & (rs_mom_df <= 100.8)
    )
    pat_stall_1d = (
        ((pos60 >= 44.0) | (dist20 >= 4.5))
        & (crowd_df >= 60.0)
        & (rvol1 >= 1.30)
        & (upper_wick >= 0.65)
        & is_yin
        & (sret1 <= -0.30)
    )
    stall_mask = pat_stall_5d | pat_stall_1d

    ex1_df = sret1.sub(bret1, axis=0)
    rel_rvol1 = rvol1.div(mkt_rvol1.replace(0, np.nan), axis=0).fillna(rvol1)
    dry_vol_cond = ((rvol5 <= 0.86) & (rvol1 <= 0.92)) | ((rel_rvol1 <= 0.78) & (rvol1 <= 0.92))
    stab_mask = (
        (pos60 <= 42.0)
        & (crowd_df <= 58.0)
        & dry_vol_cond
        & ((ex1_df >= 0.20) | (sret1 >= -0.30))
        & (sret3 >= -1.60)
        & (sret5 >= -2.20)
        & (min_r1_3d > -2.20)
        & (rs_mom_df >= 95.5)
    )

    # Latest day extraction
    stalling_list: List[Dict[str, Any]] = []
    stabilizing_list: List[Dict[str, Any]] = []
    scatter_list: List[Dict[str, Any]] = []
    vp_sec_map: Dict[str, Dict[str, Any]] = {}

    b1_now = float(bret1.iloc[-1]) if pd.notna(bret1.iloc[-1]) else 0.0
    mrv_now = float(mkt_rvol1.iloc[-1]) if pd.notna(mkt_rvol1.iloc[-1]) and mkt_rvol1.iloc[-1] > 0 else 1.0

    for sec in sc.columns:
        meta = sec_meta_map.get(sec, {})
        p60 = float(pos60[sec].iloc[-1]) if pd.notna(pos60[sec].iloc[-1]) else 50.0
        d20 = float(dist20[sec].iloc[-1]) if pd.notna(dist20[sec].iloc[-1]) else 0.0
        r1 = float(sret1[sec].iloc[-1]) if pd.notna(sret1[sec].iloc[-1]) else 0.0
        r3 = float(sret3[sec].iloc[-1]) if pd.notna(sret3[sec].iloc[-1]) else 0.0
        r5 = float(sret5[sec].iloc[-1]) if pd.notna(sret5[sec].iloc[-1]) else 0.0
        rv1 = float(rvol1[sec].iloc[-1]) if pd.notna(rvol1[sec].iloc[-1]) else 1.0
        rv5 = float(rvol5[sec].iloc[-1]) if pd.notna(rvol5[sec].iloc[-1]) else 1.0
        wk = float(upper_wick[sec].iloc[-1]) if pd.notna(upper_wick[sec].iloc[-1]) else 0.0
        wk_pct = round(wk * 100.0, 0)
        ar = float(amp_ratio_5_20[sec].iloc[-1])
        cr = float(crowd_df[sec].iloc[-1])
        ex1 = r1 - b1_now
        rel_rv = rv1 / mrv_now
        lead_stock = str(meta.get("lead_stock") or "")

        is_st_5d = bool(pat_stall_5d[sec].iloc[-1])
        is_st_1d = bool(pat_stall_1d[sec].iloc[-1])
        is_stab = bool(stab_mask[sec].iloc[-1])

        vp_tag = ""
        vp_cls = ""
        vp_detail = ""

        if is_st_5d or is_st_1d:
            if p60 >= 55.0 and cr >= 80.0:
                sub_tag = "🔴 高位放量派发"
            elif is_st_5d:
                sub_tag = "🟠 高位换手滞涨"
            else:
                sub_tag = "⚡ 放量长上影受阻"

            score = (
                max(0.0, (rv1 - 1.0) * 35.0)
                + max(0.0, (rv5 - 1.0) * 30.0)
                + wk * 22.0
                + max(0.0, cr - 55.0) * 0.45
            )
            reason_parts = []
            if is_st_1d:
                reason_parts.append(f"单日放量{rv1:.2f}x收阴({r1:+.2f}%)，上影线占振幅{wk_pct:.0f}%")
            if is_st_5d:
                reason_parts.append(f"5日放量{rv5:.2f}x但5日仅{r5:+.2f}%滞涨")
            reason_parts.append(f"60日位置{p60:.0f}% · 拥挤度{cr:.0f}%，买盘消耗大而推升乏力")
            reason = "；".join(reason_parts)

            stalling_list.append(
                {
                    "sector": sec,
                    "sub_tag": sub_tag,
                    "score": round(score, 1),
                    "pos_60d": round(p60, 1),
                    "dist_ma20": round(d20, 2),
                    "ret_1d": round(r1, 2),
                    "ret_5d": round(r5, 2),
                    "rvol_1_20": round(rv1, 2),
                    "rvol_5_20": round(rv5, 2),
                    "upper_wick_pct": int(wk_pct),
                    "crowding_pct": round(cr, 1),
                    "lead_stock": lead_stock,
                    "reason": reason,
                }
            )
            vp_tag, vp_cls, vp_detail = sub_tag, "warning", reason

        elif is_stab:
            if r1 > 0.0 and b1_now <= -0.5:
                sub_tag = "🟢 地量逆势翻红"
            elif ar <= 0.88:
                sub_tag = "💎 缩量窄幅磨底"
            else:
                sub_tag = "🛡️ 低位缩量抗跌"

            score = (
                max(0.0, 1.0 - min(rv1, rv5, rel_rv)) * 65.0
                + max(0.0, ex1) * 14.0
                + max(0.0, 45.0 - p60) * 0.45
                + max(0.0, 1.0 - ar) * 18.0
            )
            vol_desc = (
                f"当日量比{rv1:.2f}x(相对大盘{rel_rv:.2f}x)"
                if rel_rv < rv1 - 0.05
                else f"当日量比{rv1:.2f}x / 5日{rv5:.2f}x"
            )
            reason = (
                f"60日低位{p60:.0f}%且拥挤度仅{cr:.0f}%；{vol_desc}显著缩量，"
                f"当日{r1:+.2f}%(跑赢基准{ex1:+.2f}%)、近3日{r3:+.2f}%拒绝深跌，浮筹抛压趋于枯竭"
            )
            stabilizing_list.append(
                {
                    "sector": sec,
                    "sub_tag": sub_tag,
                    "score": round(score, 1),
                    "pos_60d": round(p60, 1),
                    "dist_ma20": round(d20, 2),
                    "ret_1d": round(r1, 2),
                    "excess_1d": round(ex1, 2),
                    "ret_5d": round(r5, 2),
                    "rvol_1_20": round(rv1, 2),
                    "rvol_5_20": round(rv5, 2),
                    "rel_rvol_1d": round(rel_rv, 2),
                    "amp_ratio": round(ar, 2),
                    "crowding_pct": round(cr, 1),
                    "lead_stock": lead_stock,
                    "reason": reason,
                }
            )
            vp_tag, vp_cls, vp_detail = sub_tag, "cool", reason

        # Classify every sector into 4 Wyckoff quadrants for the interactive scatter plot
        eff_x = round(max(rv1, rv5) if rv1 >= 1.0 else min(rv1, rv5), 2)
        if is_st_5d or is_st_1d:
            z_key, z_cn = "stalling", "放量滞涨/派发"
        elif is_stab:
            z_key, z_cn = "stabilizing", "缩量抗跌/惜售"
        elif eff_x >= 1.05 and r5 >= 1.5:
            z_key, z_cn = "thrust", "放量上攻"
        elif eff_x >= 1.05 and r5 < 1.5:
            z_key, z_cn = "churn_weak", "放量承压"
        elif eff_x < 1.05 and ex1 >= 0.0:
            z_key, z_cn = "quiet_firm", "缩量偏稳"
        else:
            z_key, z_cn = "quiet_bleed", "缩量阴跌"

        scatter_list.append(
            {
                "sector": sec,
                "rvol": eff_x,
                "rvol_1d": round(rv1, 2),
                "rvol_5d": round(rv5, 2),
                "ret_5d": round(r5, 2),
                "ret_1d": round(r1, 2),
                "excess_1d": round(ex1, 2),
                "pos_60d": round(p60, 1),
                "crowding_pct": round(cr, 1),
                "upper_wick_pct": int(wk_pct),
                "zone": z_key,
                "zone_cn": z_cn,
            }
        )
        vp_sec_map[sec] = {
            "vp_tag": vp_tag,
            "vp_cls": vp_cls,
            "vp_detail": vp_detail,
            "upper_wick_pct": int(wk_pct),
        }

    stalling_list.sort(key=lambda x: x["score"], reverse=True)
    stabilizing_list.sort(key=lambda x: x["score"], reverse=True)

    # Qualitative summary
    st_names = [x["sector"] for x in stalling_list[:4]]
    sb_names = [x["sector"] for x in stabilizing_list[:4]]
    if st_names and sb_names:
        verdict = "高位分歧派发 · 低位惜售磨底"
        verdict_cls = "warning"
        summary = (
            f"量价雷达同时捕捉到冰火两极信号：「{'、'.join(st_names)}」出现显著放量长上影或高位换手滞涨，"
            f"显示上方抛压沉重（努力无果，忌追高）；而低位非拥挤的「{'、'.join(sb_names)}」量能萎缩却逆势抗跌（抛压枯竭，可纳入左侧观察池）。"
        )
    elif st_names:
        verdict = "局部放量滞涨预警"
        verdict_cls = "warning"
        summary = f"「{'、'.join(st_names)}」出现放量收阴长上影或高位换手不涨（努力大于结果），短期筹码分歧加剧，防范冲高回落。"
    elif sb_names:
        verdict = "低位地量惜售浮现"
        verdict_cls = "cool"
        summary = f"「{'、'.join(sb_names)}」在60日低位显著缩量且拒绝跟随下跌，卖盘接近枯竭，等待放量右侧点火信号。"
    else:
        verdict = "量价结构常态匹配"
        verdict_cls = "neutral"
        summary = "今日未出现极端的高位巨量派发或低位地量背离，量价配合处于常态区间（详见下方全行业量价象限分布）。"

    formula_stalling = (
        "满足其一即触发：①【5日高位滞涨】60日区间位置≥52% 且 拥挤度≥70% 且 5日量比RVOL5≥1.16x，但5日涨跌卡在[-3.5%, +1.8%]且RS动量未加速(≤100.8)；"
        "②【放量长上影受阻】(60日位置≥44% 或 距MA20乖离≥+4.5%) 且 拥挤度≥60% 且 单日量比RVOL1≥1.30x 且 收阴跌(当日≤-0.30%且收盘<开盘) 且 上影线占全天振幅≥65%。"
    )
    formula_stabilizing = (
        "同时满足：①【低位干净】60日位置≤42% 且 拥挤度≤58%；"
        "②【显著缩量】(RVOL5≤0.86x 且 RVOL1≤0.92x) 或 (相对大盘量比≤0.78x 且 RVOL1≤0.92x)；"
        "③【抗跌企稳】(当日超额≥+0.20% 或 当日涨跌≥-0.30%) 且 3日涨跌≥-1.6% 且 5日≥-2.2% 且 近3日无单日大跌(>-2.2%) 且 RS动量未崩塌(≥95.5)。"
    )

    bt_vp = _backtest_vp_divergence(common_dates, bc, sc, stall_mask, stab_mask) if include_backtest else {"available": False}

    tail_n = min(160, n)
    hist_vp = {
        "dates": [str(d) for d in common_dates[-tail_n:]],
        "stalling_count": [int(x) for x in stall_mask.sum(axis=1).iloc[-tail_n:]],
        "stabilizing_count": [int(x) for x in stab_mask.sum(axis=1).iloc[-tail_n:]],
    }

    return (
        {
            "available": True,
            "verdict": verdict,
            "verdict_cls": verdict_cls,
            "summary": summary,
            "high_vol_stalling": stalling_list[:10],
            "low_vol_stabilizing": stabilizing_list[:10],
            "scatter": scatter_list,
            "formula_stalling": formula_stalling,
            "formula_stabilizing": formula_stabilizing,
            "backtest": bt_vp,
            "history": hist_vp,
        },
        vp_sec_map,
    )


def _backtest_vp_divergence(
    common_dates: pd.Index,
    bc: pd.Series,
    sc: pd.DataFrame,
    stall_mask: pd.DataFrame,
    stab_mask: pd.DataFrame,
) -> Dict[str, Any]:
    """Zero-lookahead backtest of Volume-Price Stalling (5D/10D underperformance) & Stabilizing (10D/20D outperformance)."""
    n = len(common_dates)
    if n < 110:
        return {"available": False}

    st_np = stall_mask.to_numpy(dtype=bool)
    sb_np = stab_mask.to_numpy(dtype=bool)
    sc_np = sc.to_numpy(dtype=float)
    bc_np = bc.to_numpy(dtype=float)

    stall_ex5: List[float] = []
    stall_ex10: List[float] = []
    stab_ex10: List[float] = []
    stab_ex20: List[float] = []

    last_st = np.full(sc.shape[1], -999, dtype=int)
    last_sb = np.full(sc.shape[1], -999, dtype=int)

    for i in range(65, n - 20):
        b0 = bc_np[i]
        if b0 <= 0 or math.isnan(b0):
            continue
        bf5 = (bc_np[i + 5] / b0 - 1.0) * 100.0
        bf10 = (bc_np[i + 10] / b0 - 1.0) * 100.0
        bf20 = (bc_np[i + 20] / b0 - 1.0) * 100.0

        for j in range(sc.shape[1]):
            c0 = sc_np[i, j]
            if c0 <= 0 or math.isnan(c0):
                continue
            if st_np[i, j] and (i - last_st[j] >= 12):
                c5, c10 = sc_np[i + 5, j], sc_np[i + 10, j]
                if not math.isnan(c5) and not math.isnan(c10):
                    last_st[j] = i
                    stall_ex5.append((c5 / c0 - 1.0) * 100.0 - bf5)
                    stall_ex10.append((c10 / c0 - 1.0) * 100.0 - bf10)

            if sb_np[i, j] and (i - last_sb[j] >= 12):
                c10, c20 = sc_np[i + 10, j], sc_np[i + 20, j]
                if not math.isnan(c10) and not math.isnan(c20):
                    last_sb[j] = i
                    stab_ex10.append((c10 / c0 - 1.0) * 100.0 - bf10)
                    stab_ex20.append((c20 / c0 - 1.0) * 100.0 - bf20)

    res: Dict[str, Any] = {"available": bool(stall_ex5 or stab_ex20)}
    if stall_ex5:
        a5 = np.array(stall_ex5, dtype=float)
        a10 = np.array(stall_ex10, dtype=float)
        res["stalling"] = {
            "count": len(stall_ex5),
            "avg_excess_5d": round(float(np.mean(a5)), 2),
            "underperform_rate_5d": round(float(np.mean(a5 < 0) * 100.0), 1),
            "avg_excess_10d": round(float(np.mean(a10)), 2),
        }
    else:
        res["stalling"] = {"count": 0, "avg_excess_5d": None, "underperform_rate_5d": None, "avg_excess_10d": None}

    if stab_ex20:
        b10 = np.array(stab_ex10, dtype=float)
        b20 = np.array(stab_ex20, dtype=float)
        res["stabilizing"] = {
            "count": len(stab_ex20),
            "avg_excess_10d": round(float(np.mean(b10)), 2),
            "avg_excess_20d": round(float(np.mean(b20)), 2),
            "win_excess_20d": round(float(np.mean(b20 > 0) * 100.0), 1),
        }
    else:
        res["stabilizing"] = {"count": 0, "avg_excess_10d": None, "avg_excess_20d": None, "win_excess_20d": None}

    return res
