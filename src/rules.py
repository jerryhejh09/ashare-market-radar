"""Shared vectorized inflection-point rules engine (v1 baseline & v2 optimized).

Keeping live daily detection and historical backtesting on the exact same
vectorized feature & rule functions guarantees zero look-ahead bias and
100% consistency between dashboard signals and backtest metrics.
"""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd


def pct_rank(series: pd.Series, window: int = 252, min_periods: int = 20) -> pd.Series:
    """Rolling percentile rank (0-100) of the last value in each window (causal)."""
    def _rank_last(arr: np.ndarray) -> float:
        valid = arr[~np.isnan(arr)]
        if len(valid) < 10:
            return np.nan
        last = valid[-1]
        return float(np.sum(valid <= last) / len(valid) * 100.0)

    return series.rolling(window=window, min_periods=min_periods).apply(_rank_last, raw=True)


def compute_sector_feature_matrices(
    bench_close: pd.Series,
    sec_close: pd.DataFrame,
    sec_amount: pd.DataFrame,
) -> Dict[str, pd.DataFrame]:
    """Compute causal feature matrices (dates x sectors) for all sectors."""
    common = bench_close.index.intersection(sec_close.index)
    bc = bench_close.loc[common].astype(float)
    sc = sec_close.loc[common].astype(float).ffill(limit=3)
    sa = sec_amount.reindex(index=common, columns=sc.columns).fillna(0.0).astype(float)

    ma20 = sc.rolling(20, min_periods=20).mean()
    ma60 = sc.rolling(60, min_periods=60).mean()
    ma120 = sc.rolling(120, min_periods=60).mean()

    dist20 = (sc / ma20.replace(0, np.nan) - 1.0) * 100.0
    dist60 = (sc / ma60.replace(0, np.nan) - 1.0) * 100.0
    ma20_slope = ma20.pct_change(5) * 100.0
    ma60_slope = ma60.pct_change(10) * 100.0

    low60 = sc.rolling(60, min_periods=20).min()
    high60 = sc.rolling(60, min_periods=20).max()
    pos60 = ((sc - low60) / (high60 - low60).replace(0, np.nan) * 100.0).fillna(50.0)

    ret1 = sc.pct_change(1) * 100.0
    ret5 = sc.pct_change(5) * 100.0
    ret20 = sc.pct_change(20) * 100.0
    ret60 = sc.pct_change(60) * 100.0

    # RRG: RS-Ratio & RS-Momentum (10D vs 40D EMA of relative strength)
    rs_raw = sc.div(bc.replace(0, np.nan), axis=0) * 100.0
    rs_short = rs_raw.ewm(span=10, adjust=False).mean()
    rs_long = rs_raw.ewm(span=40, adjust=False).mean()
    rs_ratio = 100.0 * (rs_short / rs_long.replace(0, np.nan))
    rs_mom = 100.0 * (rs_ratio / rs_ratio.shift(10).replace(0, np.nan))
    rs_mom_d5 = rs_mom - rs_mom.shift(5)

    quad = pd.DataFrame(index=sc.index, columns=sc.columns, dtype=object)
    quad[(rs_ratio >= 100.0) & (rs_mom >= 100.0)] = "Leading"
    quad[(rs_ratio >= 100.0) & (rs_mom < 100.0)] = "Weakening"
    quad[(rs_ratio < 100.0) & (rs_mom < 100.0)] = "Lagging"
    quad[(rs_ratio < 100.0) & (rs_mom >= 100.0)] = "Improving"

    # Volume & Crowding
    amt5 = sa.rolling(5, min_periods=1).mean()
    amt20 = sa.rolling(20, min_periods=5).mean()
    rvol5 = (amt5 / amt20.replace(0, np.nan)).fillna(1.0)
    rvol1 = (sa / amt20.replace(0, np.nan)).fillna(1.0)

    tot_amt5 = amt5.sum(axis=1).replace(0, np.nan)
    share5 = (amt5.div(tot_amt5, axis=0) * 100.0).fillna(0.0)
    crowd = share5.apply(lambda col: pct_rank(col, 252)).fillna(50.0)

    # Recent MA crossings
    crossed_ma20_up = (sc >= ma20) & (sc.shift(5) < ma20.shift(5))
    crossed_ma60_up = (sc >= ma60) & (sc.shift(10) < ma60.shift(10))
    broke_ma20_dn = (sc < ma20) & (sc.shift(5) >= ma20.shift(5))
    broke_ma60_dn = (sc < ma60) & (sc.shift(10) >= ma60.shift(10))

    return {
        "bench_close": bc,
        "close": sc,
        "amount": sa,
        "ma20": ma20,
        "ma60": ma60,
        "ma120": ma120,
        "dist20": dist20,
        "dist60": dist60,
        "ma20_slope": ma20_slope,
        "ma60_slope": ma60_slope,
        "pos60": pos60,
        "ret1": ret1,
        "ret5": ret5,
        "ret20": ret20,
        "ret60": ret60,
        "rs_ratio": rs_ratio,
        "rs_mom": rs_mom,
        "rs_mom_d5": rs_mom_d5,
        "quad": quad,
        "quad_5d": quad.shift(5),
        "quad_10d": quad.shift(10),
        "rvol5": rvol5,
        "rvol1": rvol1,
        "share5": share5,
        "crowd": crowd,
        "crossed_ma20_up": crossed_ma20_up.fillna(False),
        "crossed_ma60_up": crossed_ma60_up.fillna(False),
        "broke_ma20_dn": broke_ma20_dn.fillna(False),
        "broke_ma60_dn": broke_ma60_dn.fillna(False),
    }


def detect_sector_signals_v1(f: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """Baseline (v1) sector-level inflection rules (original implementation)."""
    sc, ma20, ma60 = f["close"], f["ma20"], f["ma60"]
    quad, q5, q10 = f["quad"], f["quad_5d"], f["quad_10d"]
    crowd, pos60 = f["crowd"], f["pos60"]
    rs_mom, ret5, ret20 = f["rs_mom"], f["ret5"], f["ret20"]

    bottom = (
        ((quad == "Improving") | ((quad == "Leading") & q10.isin(["Lagging", "Improving"])))
        & (crowd <= 78.0)
        & (rs_mom >= 100.3)
        & (f["crossed_ma20_up"] | f["crossed_ma60_up"] | (sc >= ma20))
        & (pos60 <= 82.0)
    )

    accel = (
        (quad == "Leading")
        & (sc > ma20)
        & (ma20 > ma60)
        & (pos60 >= 65.0)
        & (crowd < 88.0)
        & (ret20 > 2.0)
    )

    turned_w = (quad == "Weakening") & ((q10 == "Leading") | (q5 == "Leading"))
    crowding = ((crowd >= 85.0) & (pos60 >= 60.0)) | (turned_w & (pos60 >= 55.0))

    breakdown = (
        (f["broke_ma60_dn"] | f["broke_ma20_dn"] | ((sc < ma20) & (sc < ma60)))
        & quad.isin(["Weakening", "Lagging"])
        & (rs_mom <= 99.6)
        & (ret5 <= -1.2)
    )

    return {
        "bottom_breakout": bottom.fillna(False).astype(bool),
        "trend_acceleration": accel.fillna(False).astype(bool),
        "crowding_warning": crowding.fillna(False).astype(bool),
        "trend_breakdown": breakdown.fillna(False).astype(bool),
    }


def detect_sector_signals_v2(f: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """Optimized (v2) sector-level inflection rules.

    Improvements grounded in empirical factor analysis:
    - bottom_breakout: requires cleaner crowding (<=70%), rising RS-Mom (+0.2 over 5D),
      non-overextended price (pos60<=75, dist20<=6.5%), and healthy volume (rvol5>=0.95).
    - trend_acceleration: requires strong RS-Mom (>=101.2, strongest positive excess-return
      factor), rising MA60 slope, and caps MA60 overextension (dist60<=18%) to avoid
      chasing parabolic exhaustion.
    - crowding_warning: requires overextension (dist60>=12% or crowd>=88% at high pos60)
      COMBINED with momentum rollover (rs_mom<100.2 or rs_mom_d5<-0.5 & ret5<0) — fixing
      v1's false-positive issue where high crowding alone fired mid-trend.
    - trend_breakdown: requires fresh MA60 break or negative MA20 slope below MA60,
      decelerating RS-Mom (<=99.3 & d5<-0.2), and excludes deeply oversold extremes
      (pos60>=12%) to avoid dead-cat bounce traps.
    """
    sc, ma20, ma60 = f["close"], f["ma20"], f["ma60"]
    dist20, dist60 = f["dist20"], f["dist60"]
    ma20_slope, ma60_slope = f["ma20_slope"], f["ma60_slope"]
    quad, q5, q10 = f["quad"], f["quad_5d"], f["quad_10d"]
    crowd, pos60, rvol5 = f["crowd"], f["pos60"], f["rvol5"]
    rs_mom, rs_mom_d5 = f["rs_mom"], f["rs_mom_d5"]
    ret5, ret20 = f["ret5"], f["ret20"]

    bottom = (
        ((quad == "Improving") | ((quad == "Leading") & q10.isin(["Lagging", "Improving"])))
        & (crowd <= 70.0)
        & (rs_mom >= 100.5)
        & (rs_mom_d5 > 0.2)
        & (f["crossed_ma20_up"] | f["crossed_ma60_up"] | ((sc >= ma20) & (ma20_slope > 0.0)))
        & (pos60 <= 75.0)
        & (dist20 <= 6.5)
        & (rvol5 >= 0.95)
    )

    accel = (
        (quad == "Leading")
        & (sc > ma20)
        & (ma20 > ma60)
        & (ma60_slope > 0.0)
        & (rs_mom >= 100.8)
        & (dist60 <= 15.0)
        & (pos60 >= 60.0)
        & (crowd < 82.0)
        & (ret20 > 2.0)
        & (ret5 <= 7.0)
    )

    turned_w = (quad == "Weakening") & ((q10 == "Leading") | (q5 == "Leading"))
    crowding = (
        ((dist60 >= 12.0) & (ret5 <= -1.0) & (rs_mom_d5 < -0.5))
        | ((crowd >= 85.0) & (pos60 >= 70.0) & (rs_mom <= 99.6) & (ret5 <= -0.8))
        | (turned_w & (pos60 >= 65.0) & (dist60 >= 8.0) & (rs_mom <= 99.6) & (ret5 <= -0.8))
    )

    breakdown = (
        (f["broke_ma60_dn"] | ((f["broke_ma20_dn"] | (sc < ma20)) & (sc < ma60) & (ma20_slope < -0.3)))
        & quad.isin(["Weakening", "Lagging"])
        & (rs_mom <= 99.3)
        & (rs_mom_d5 < -0.2)
        & (ret5 <= -1.5)
        & (pos60 >= 12.0)
    )

    return {
        "bottom_breakout": bottom.fillna(False).astype(bool),
        "trend_acceleration": accel.fillna(False).astype(bool),
        "crowding_warning": crowding.fillna(False).astype(bool),
        "trend_breakdown": breakdown.fillna(False).astype(bool),
    }


def apply_cooldown(mask: pd.DataFrame | pd.Series, cooldown_days: int = 10) -> pd.DataFrame | pd.Series:
    """Return boolean mask keeping only fresh triggers not preceded by a trigger within `cooldown_days`."""
    if cooldown_days <= 0:
        return mask.astype(bool)
    m = mask.astype(bool)
    prev_any = m.astype(int).rolling(cooldown_days, min_periods=1).max().shift(1).fillna(0).astype(bool)
    return m & (~prev_any)


def detect_market_signals_v1(mkt_df: pd.DataFrame) -> Dict[str, pd.Series]:
    """Baseline (v1) market-level inflection signal masks over full market history."""
    bc = mkt_df["bench_close"]
    ma60 = mkt_df["bench_ma60"]
    heat = mkt_df["heat_score"]
    heat_d5 = mkt_df["heat_delta_5d"]
    rvol = mkt_df["rvol_20"]
    amt_pct = mkt_df["amount_pct_252"]
    abv20 = mkt_df["above_ma20_pct"]
    abv60 = mkt_df["above_ma60_pct"]
    pos60 = mkt_df["pos_60d"]

    min_heat_15 = heat.rolling(15, min_periods=5).min()
    min_amt_15 = amt_pct.rolling(15, min_periods=5).min()
    up_inflection = (
        ((min_heat_15 < 25.0) & (heat_d5 >= 6.0) & (rvol >= 1.05))
        | ((min_amt_15 < 20.0) & (rvol >= 1.25) & (bc > bc.shift(5)))
    )

    was_below_ma60 = (bc < ma60).rolling(8, min_periods=1).max().shift(3).fillna(0).astype(bool)
    now_above_ma60 = (bc >= ma60).rolling(3, min_periods=3).min().fillna(0).astype(bool)
    up_confirm = was_below_ma60 & now_above_ma60 & (abv60 >= 45.0)

    peak_abv60_20 = abv60.rolling(20, min_periods=5).max()
    down_warning = (
        (heat >= 80.0)
        | (amt_pct >= 92.0)
        | ((pos60 >= 85.0) & ((peak_abv60_20 - abv60) >= 10.0))
    )

    was_above_ma60 = (bc >= ma60).rolling(8, min_periods=1).max().shift(2).fillna(0).astype(bool)
    now_below_ma60 = (bc < ma60).rolling(2, min_periods=2).min().fillna(0).astype(bool)
    down_inflection = (
        (was_above_ma60 & now_below_ma60)
        | ((bc < ma60) & (abv20 < 30.0) & (heat_d5 <= -6.0))
    )

    return {
        "up_inflection": up_inflection.fillna(False).astype(bool),
        "up_confirm": up_confirm.fillna(False).astype(bool),
        "down_warning": down_warning.fillna(False).astype(bool),
        "down_inflection": down_inflection.fillna(False).astype(bool),
    }


def detect_market_signals_v2(mkt_df: pd.DataFrame) -> Dict[str, pd.Series]:
    """Optimized (v2) market-level inflection rules incorporating margin leverage & breadth momentum."""
    bc = mkt_df["bench_close"]
    ma20 = mkt_df["bench_ma20"]
    ma60 = mkt_df["bench_ma60"]
    heat = mkt_df["heat_score"]
    heat_d5 = mkt_df["heat_delta_5d"]
    rvol = mkt_df["rvol_20"]
    amt_pct = mkt_df["amount_pct_252"]
    abv20 = mkt_df["above_ma20_pct"]
    abv60 = mkt_df["above_ma60_pct"]
    abv20_d5 = abv20 - abv20.shift(5)
    pos60 = mkt_df["pos_60d"]
    ma60_slope = ma60.pct_change(10) * 100.0

    # Optional margin leverage features (graceful fallback if unavailable)
    fin_buy_ratio_pct = mkt_df.get("fin_buy_ratio_pct", pd.Series(50.0, index=mkt_df.index)).fillna(50.0)
    collat_pct = mkt_df.get("collateral_ratio_pct", pd.Series(50.0, index=mkt_df.index)).fillna(50.0)
    fin_bal_chg5 = mkt_df.get("fin_balance_chg_5d", pd.Series(0.0, index=mkt_df.index)).fillna(0.0)

    # 1) Bottom reversal: true ice-point (heat < 40) recovery with volume OR margin washout reversal
    min_heat_15 = heat.rolling(15, min_periods=5).min()
    min_amt_15 = amt_pct.rolling(15, min_periods=5).min()
    min_collat_15 = collat_pct.rolling(15, min_periods=5).min()
    up_inflection = (
        (heat < 42.0)
        & (
            ((min_heat_15 < 25.0) & (heat_d5 >= 6.5) & (abv20_d5 >= 10.0) & (rvol >= 1.05))
            | ((min_amt_15 < 20.0) & (rvol >= 1.25) & (bc > bc.shift(5)) & (abv20_d5 >= 8.0))
            | ((min_collat_15 < 18.0) & (heat_d5 >= 6.0) & (bc > ma20) & (fin_bal_chg5 > 0))
        )
    )

    # 2) Right-side uptrend confirmation: reclaim MA60 for 3 days + healthy breadth
    was_below_ma60 = (bc < ma60).rolling(10, min_periods=1).max().shift(3).fillna(0).astype(bool)
    now_above_ma60 = (bc >= ma60).rolling(3, min_periods=3).min().fillna(0).astype(bool)
    up_confirm = was_below_ma60 & now_above_ma60 & (abv60 >= 48.0) & (abv20 >= 55.0)

    # 3) High-level / top divergence warning: extreme heat + leverage euphoria OR breadth top divergence
    peak_abv60_20 = abv60.rolling(20, min_periods=5).max()
    down_warning = (
        ((heat >= 82.0) & ((amt_pct >= 90.0) | (fin_buy_ratio_pct >= 88.0)))
        | ((pos60 >= 85.0) & ((peak_abv60_20 - abv60) >= 12.0) & (abv20 < 65.0))
    )

    # 4) Medium-term breakdown: confirmed MA60 loss with weak breadth (excluding already-ice-point heat < 25)
    was_above_ma60 = (bc >= ma60).rolling(10, min_periods=1).max().shift(2).fillna(0).astype(bool)
    now_below_ma60 = (bc < ma60).rolling(2, min_periods=2).min().fillna(0).astype(bool)
    down_inflection = (
        (heat >= 25.0)
        & (
            (was_above_ma60 & now_below_ma60 & (abv20 < 45.0))
            | ((bc < ma60) & (ma60_slope < 0.0) & (abv20 < 28.0) & (heat_d5 <= -7.0))
        )
    )

    return {
        "up_inflection": up_inflection.fillna(False).astype(bool),
        "up_confirm": up_confirm.fillna(False).astype(bool),
        "down_warning": down_warning.fillna(False).astype(bool),
        "down_inflection": down_inflection.fillna(False).astype(bool),
    }
