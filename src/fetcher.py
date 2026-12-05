"""Incremental A-share data fetcher:
- 7 major indices (Tencent + Sina fallback)
- 90 THS fine-grained industry boards + daily closing snapshot
- 31 Shenwan L1 industries (valuation + daily history)
- Full-market Margin (两融余额 & 担保比例) via CSRC
- HSGT Cross-border flows (北向标的宽度 + 南向净买额历史)
- Leader stock daily history (Tencent) for sector-leader resonance
"""

from __future__ import annotations

import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

import akshare as ak
import pandas as pd
import requests

from .config import (
    BENCHMARK_SYMBOL,
    DEFAULT_LOOKBACK_CALENDAR_DAYS,
    FETCH_MAX_WORKERS,
    FETCH_RETRIES,
    FETCH_SLEEP_SECONDS,
    INDICES,
)
from .database import MarketDatabase

warnings.filterwarnings("ignore", message="Unverified HTTPS request")


def _fmt_ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def _parse_iso(s: str) -> date:
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


# ---------------------------------------------------------------------------
# 1. Major Indices
# ---------------------------------------------------------------------------
def fetch_all_indices(
    db: MarketDatabase,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> str:
    today = date.today()
    end_ymd = _fmt_ymd(today)
    default_start = today - timedelta(days=lookback_days)

    print(f"[Fetcher] Updating {len(INDICES)} major A-share indices...")
    today_iso = today.strftime("%Y-%m-%d")
    for symbol, meta in INDICES.items():
        name = meta["name"]
        last_date = db.get_latest_index_date(symbol)
        if not force_backfill and last_date and last_date >= today_iso:
            continue
        start_dt = (
            default_start
            if force_backfill or not last_date
            else (_parse_iso(last_date) - timedelta(days=5))
        )
        start_ymd = _fmt_ymd(start_dt)

        df = _fetch_single_index(symbol, name, start_ymd, end_ymd)
        if df is not None and not df.empty:
            n = db.upsert_indices_daily(df)
            print(f"  ✓ {symbol} ({name}): +{n} rows (latest {df['date'].max()})")
        else:
            print(f"  ! {symbol} ({name}): failed or empty")

    bench_latest = db.get_latest_index_date(BENCHMARK_SYMBOL)
    if not bench_latest:
        raise RuntimeError(f"Failed to fetch benchmark index {BENCHMARK_SYMBOL}")
    return bench_latest


def _fetch_single_index(
    symbol: str, name: str, start_ymd: str, end_ymd: str
) -> Optional[pd.DataFrame]:
    for attempt in range(FETCH_RETRIES + 1):
        try:
            raw = ak.index_zh_daily_tx(symbol=symbol, start_date=start_ymd, end_date=end_ymd)
            if raw is not None and not raw.empty:
                return pd.DataFrame(
                    {
                        "symbol": symbol,
                        "name": name,
                        "date": pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d"),
                        "open": pd.to_numeric(raw["open"], errors="coerce"),
                        "high": pd.to_numeric(raw["high"], errors="coerce"),
                        "low": pd.to_numeric(raw["low"], errors="coerce"),
                        "close": pd.to_numeric(raw["close"], errors="coerce"),
                        "volume": pd.to_numeric(raw["volume"], errors="coerce"),
                        "amount": pd.to_numeric(raw.get("amount", 0.0), errors="coerce"),
                    }
                ).dropna(subset=["date", "close"])
        except Exception as e:
            if attempt == FETCH_RETRIES:
                print(f"    tx failed for {symbol}: {e}, trying sina fallback...")
            else:
                time.sleep(0.5)

    try:
        raw = ak.index_zh_daily_sina(symbol=symbol)
        if raw is not None and not raw.empty:
            dates = pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d")
            start_iso = f"{start_ymd[:4]}-{start_ymd[4:6]}-{start_ymd[6:]}"
            mask = dates >= start_iso
            sub = raw.loc[mask]
            return pd.DataFrame(
                {
                    "symbol": symbol,
                    "name": name,
                    "date": dates.loc[mask],
                    "open": pd.to_numeric(sub["open"], errors="coerce"),
                    "high": pd.to_numeric(sub["high"], errors="coerce"),
                    "low": pd.to_numeric(sub["low"], errors="coerce"),
                    "close": pd.to_numeric(sub["close"], errors="coerce"),
                    "volume": pd.to_numeric(sub.get("volume", 0.0), errors="coerce"),
                    "amount": 0.0,
                }
            ).dropna(subset=["date", "close"])
    except Exception as e:
        print(f"    sina fallback also failed for {symbol}: {e}")
    return None


# ---------------------------------------------------------------------------
# 2. THS 90 Fine-Grained Industry Boards
# ---------------------------------------------------------------------------
def fetch_ths_sectors_snapshot(db: MarketDatabase, trade_date: str) -> pd.DataFrame:
    cached = db.load_latest_snapshot(trade_date)
    if not cached.empty and len(cached) >= 80:
        print(f"[Fetcher] THS snapshot for {trade_date} already cached ({len(cached)} sectors).")
        return cached

    print("[Fetcher] Fetching THS industry sector snapshot (90 sectors)...")
    raw = None
    last_err: Optional[Exception] = None
    for attempt in range(FETCH_RETRIES + 2):
        try:
            raw = ak.stock_board_industry_summary_ths()
            if raw is not None and not raw.empty:
                break
        except Exception as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))

    if raw is None or raw.empty:
        fallback = db.load_latest_snapshot()
        if not fallback.empty:
            print(f"  ! THS snapshot fetch failed ({last_err}), using cached snapshot ({len(fallback)} sectors)")
            return fallback
        raise RuntimeError(f"THS industry summary failed: {last_err}")

    df = pd.DataFrame(
        {
            "sector": raw["板块"].astype(str).str.strip(),
            "pct_change": pd.to_numeric(raw["涨跌幅"], errors="coerce"),
            "total_volume": pd.to_numeric(raw["总成交量"], errors="coerce"),
            "total_amount": pd.to_numeric(raw["总成交额"], errors="coerce"),
            "net_inflow": pd.to_numeric(raw["净流入"], errors="coerce"),
            "up_count": pd.to_numeric(raw["上涨家数"], errors="coerce").fillna(0).astype(int),
            "down_count": pd.to_numeric(raw["下跌家数"], errors="coerce").fillna(0).astype(int),
            "avg_price": pd.to_numeric(raw["均价"], errors="coerce"),
            "lead_stock": raw["领涨股"].astype(str).str.strip(),
            "lead_stock_price": pd.to_numeric(raw["领涨股-最新价"], errors="coerce"),
            "lead_stock_pct": pd.to_numeric(raw["领涨股-涨跌幅"], errors="coerce"),
        }
    )
    db.upsert_sectors_snapshot(df, trade_date)
    print(f"  ✓ Saved snapshot for {len(df)} sectors (trade_date={trade_date})")
    return df


def fetch_all_sectors_history(
    db: MarketDatabase,
    snapshot_df: pd.DataFrame,
    trade_date: str,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> Tuple[int, int]:
    sectors = snapshot_df["sector"].tolist()
    today_dt = _parse_iso(trade_date)
    end_ymd = _fmt_ymd(today_dt)
    default_start = today_dt - timedelta(days=lookback_days)

    tasks: List[Tuple[str, str]] = []
    for sec in sectors:
        last_real = db.get_latest_sector_date(sec, exclude_synthetic=True)
        if not force_backfill and last_real and last_real >= trade_date:
            continue
        start_dt = (
            default_start
            if force_backfill or not last_real
            else (_parse_iso(last_real) - timedelta(days=5))
        )
        tasks.append((sec, _fmt_ymd(start_dt)))

    if not tasks:
        print("[Fetcher] All THS sector histories are already up to date.")
    else:
        print(f"[Fetcher] Updating historical daily bars for {len(tasks)}/{len(sectors)} THS sectors...")

    ok_count = 0
    fail_list: List[str] = []

    def _worker(sec_name: str, start_ymd: str) -> Tuple[str, Optional[pd.DataFrame], Optional[str]]:
        for attempt in range(FETCH_RETRIES + 1):
            try:
                time.sleep(FETCH_SLEEP_SECONDS)
                raw = ak.stock_board_industry_index_ths(
                    symbol=sec_name, start_date=start_ymd, end_date=end_ymd
                )
                if raw is not None and not raw.empty:
                    out = pd.DataFrame(
                        {
                            "sector": sec_name,
                            "date": pd.to_datetime(raw["日期"]).dt.strftime("%Y-%m-%d"),
                            "open": pd.to_numeric(raw["开盘价"], errors="coerce"),
                            "high": pd.to_numeric(raw["最高价"], errors="coerce"),
                            "low": pd.to_numeric(raw["最低价"], errors="coerce"),
                            "close": pd.to_numeric(raw["收盘价"], errors="coerce"),
                            "volume": pd.to_numeric(raw["成交量"], errors="coerce"),
                            "amount": pd.to_numeric(raw["成交额"], errors="coerce"),
                        }
                    ).dropna(subset=["date", "close"])
                    return sec_name, out, None
            except Exception as e:
                if attempt == FETCH_RETRIES:
                    return sec_name, None, str(e)
                time.sleep(0.8 * (attempt + 1))
        return sec_name, None, "empty"

    if tasks:
        # py_mini_racer (V8 used by akshare for 10jqka hexin-v) is not thread-safe on Linux
        # and crashes with PartitionAlloc Check failed if initialized concurrently across threads.
        done = 0
        for sec, s_ymd in tasks:
            sec_name, df, _ = _worker(sec, s_ymd)
            done += 1
            if df is not None and not df.empty:
                db.upsert_sectors_daily(df, is_synthetic=0)
                ok_count += 1
            else:
                fail_list.append(sec_name)
            if done % 30 == 0 or done == len(tasks):
                print(
                    f"  ... THS progress: {done}/{len(tasks)} (ok={ok_count}, failed={len(fail_list)})",
                    flush=True,
                )

    if fail_list:
        print(f"  ! Failed THS sectors ({len(fail_list)}): {', '.join(fail_list[:10])}")

    synth_count = _append_synthetic_today_if_needed(db, snapshot_df, trade_date)
    if synth_count > 0:
        print(f"  ✓ Appended {synth_count} latest-day bars ({trade_date}) from THS closing snapshot")
    return ok_count, len(fail_list)


def _append_synthetic_today_if_needed(
    db: MarketDatabase, snapshot_df: pd.DataFrame, trade_date: str
) -> int:
    hist = db.load_sectors_daily()
    if hist.empty:
        return 0

    latest_per_sec = (
        hist[hist["date"] <= trade_date]
        .sort_values("date")
        .groupby("sector")
        .tail(1)
        .set_index("sector")
    )

    synth_rows: List[Dict] = []
    for _, snap in snapshot_df.iterrows():
        sec = snap["sector"]
        if sec not in latest_per_sec.index:
            continue
        prev = latest_per_sec.loc[sec]
        if prev["date"] >= trade_date and prev["is_synthetic"] == 0:
            continue
        if prev["date"] == trade_date and prev["is_synthetic"] == 1:
            prev_bars = hist[(hist["sector"] == sec) & (hist["date"] < trade_date)]
            if prev_bars.empty:
                continue
            prev = prev_bars.iloc[-1]

        prev_close = float(prev["close"])
        pct = float(snap["pct_change"]) if pd.notna(snap["pct_change"]) else 0.0
        new_close = prev_close * (1.0 + pct / 100.0)
        amount_yuan = (
            float(snap["total_amount"]) * 1e8
            if pd.notna(snap["total_amount"])
            else float(prev["amount"] or 0.0)
        )
        vol = (
            float(snap["total_volume"]) * 1e4
            if pd.notna(snap["total_volume"])
            else float(prev["volume"] or 0.0)
        )
        synth_rows.append(
            {
                "sector": sec,
                "date": trade_date,
                "open": prev_close,
                "high": max(prev_close, new_close),
                "low": min(prev_close, new_close),
                "close": new_close,
                "volume": vol,
                "amount": amount_yuan,
            }
        )

    if not synth_rows:
        return 0
    return db.upsert_sectors_daily(pd.DataFrame(synth_rows), is_synthetic=1)


# ---------------------------------------------------------------------------
# 3. Shenwan Level-1 (31 Industries + Valuation)
# ---------------------------------------------------------------------------
def fetch_shenwan_l1(
    db: MarketDatabase,
    trade_date: str,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> int:
    print("[Fetcher] Updating Shenwan Level-1 (31 industries + PE/PB/Dividend)...")
    try:
        info = ak.index_first_info_sw()
    except Exception as e:
        print(f"  ! Failed to fetch Shenwan L1 info: {e}")
        return 0

    if info is None or info.empty:
        return 0

    meta_df = pd.DataFrame(
        {
            "code": info["行业代码"].astype(str).str.split(".").str[0].str.strip(),
            "name": info["行业名称"].astype(str).str.strip(),
            "constituent_count": pd.to_numeric(info["成份个数"], errors="coerce"),
            "pe_static": pd.to_numeric(info["静态市盈率"], errors="coerce"),
            "pe_ttm": pd.to_numeric(info["TTM(滚动)市盈率"], errors="coerce"),
            "pb": pd.to_numeric(info["市净率"], errors="coerce"),
            "dividend_yield": pd.to_numeric(info["静态股息率"], errors="coerce"),
        }
    )
    db.upsert_sw_meta(meta_df, trade_date)

    cutoff_iso = (_parse_iso(trade_date) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    tasks: List[Tuple[str, str]] = []
    for _, row in meta_df.iterrows():
        code, name = row["code"], row["name"]
        last_d = db.get_latest_sw_date(code)
        # Shenwan research website often updates with a slight delay; skip if already within 2 days
        if not force_backfill and last_d and last_d >= trade_date:
            continue
        tasks.append((code, name))

    if not tasks:
        print("  ✓ All 31 Shenwan L1 histories are up to date.")
        return len(meta_df)

    ok_count = 0

    def _worker(code: str, name: str) -> Tuple[str, Optional[pd.DataFrame]]:
        for attempt in range(FETCH_RETRIES + 1):
            try:
                time.sleep(0.12)
                raw = ak.index_hist_sw(symbol=code, period="day")
                if raw is not None and not raw.empty:
                    dates = pd.to_datetime(raw["日期"]).dt.strftime("%Y-%m-%d")
                    sub = raw.loc[dates >= cutoff_iso]
                    out = pd.DataFrame(
                        {
                            "code": code,
                            "sector": name,
                            "date": dates.loc[dates >= cutoff_iso],
                            "open": pd.to_numeric(sub["开盘"], errors="coerce"),
                            "high": pd.to_numeric(sub["最高"], errors="coerce"),
                            "low": pd.to_numeric(sub["最低"], errors="coerce"),
                            "close": pd.to_numeric(sub["收盘"], errors="coerce"),
                            "volume": pd.to_numeric(sub["成交量"], errors="coerce"),
                            # index_hist_sw 成交额 is in 亿元 -> convert to 元 for uniform storage
                            "amount": pd.to_numeric(sub["成交额"], errors="coerce") * 1e8,
                        }
                    ).dropna(subset=["date", "close"])
                    return code, out
            except Exception:
                time.sleep(0.6 * (attempt + 1))
        return code, None

    with ThreadPoolExecutor(max_workers=FETCH_MAX_WORKERS) as pool:
        futs = [pool.submit(_worker, c, n) for c, n in tasks]
        for fut in as_completed(futs):
            _, df = fut.result()
            if df is not None and not df.empty:
                db.upsert_sw_daily(df)
                ok_count += 1

    print(f"  ✓ Shenwan L1 updated: {ok_count}/{len(tasks)} industries")
    return ok_count


# ---------------------------------------------------------------------------
# 4. Full-Market Margin (两融余额 & 担保比例)
# ---------------------------------------------------------------------------
def fetch_margin_history(
    db: MarketDatabase,
    trade_date: str,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> int:
    last_d = db.get_latest_margin_date()
    # Margin data is published T+1 morning; skip if already at T-1 or newer
    prev_day = (_parse_iso(trade_date) - timedelta(days=1)).strftime("%Y-%m-%d")
    if not force_backfill and last_d and last_d >= prev_day:
        print(f"[Fetcher] Margin data already up to date (latest {last_d}).")
        return 0

    print("[Fetcher] Fetching full-market margin history (两融余额 & 担保比例)...")
    try:
        raw = ak.stock_margin_account_info()
        if raw is None or raw.empty:
            return 0
        cutoff_iso = (_parse_iso(trade_date) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        dates = pd.to_datetime(raw["日期"]).dt.strftime("%Y-%m-%d")
        sub = raw.loc[dates >= cutoff_iso]
        df = pd.DataFrame(
            {
                "date": dates.loc[dates >= cutoff_iso],
                "fin_balance": pd.to_numeric(sub["融资余额"], errors="coerce"),
                "sec_balance": pd.to_numeric(sub["融券余额"], errors="coerce"),
                "fin_buy": pd.to_numeric(sub["融资买入额"], errors="coerce"),
                "sec_sell": pd.to_numeric(sub["融券卖出额"], errors="coerce"),
                "active_investors": pd.to_numeric(sub["参与交易的投资者数量"], errors="coerce"),
                "collateral_value": pd.to_numeric(sub["担保物总价值"], errors="coerce"),
                "avg_guarantee_ratio": pd.to_numeric(sub["平均维持担保比例"], errors="coerce"),
            }
        ).dropna(subset=["date", "fin_balance"])
        n = db.upsert_margin_daily(df)
        print(f"  ✓ Saved {n} margin records (latest {df['date'].max()})")
        return n
    except Exception as e:
        print(f"  ! Margin fetch failed: {e}")
        return 0


# ---------------------------------------------------------------------------
# 5. HSGT Cross-Border Flows (北向标的宽度 + 南向净买额历史)
# ---------------------------------------------------------------------------
def fetch_hsgt_data(
    db: MarketDatabase,
    trade_date: str,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> int:
    print("[Fetcher] Updating HSGT cross-border flows (北向宽度 + 南向资金历史)...")
    total_saved = 0
    cutoff_iso = (_parse_iso(trade_date) - timedelta(days=lookback_days)).strftime("%Y-%m-%d")

    # 5a) Southbound historical net buy
    last_h = db.get_latest_hsgt_date()
    if force_backfill or not last_h or last_h < trade_date:
        try:
            raw_s = ak.stock_hsgt_hist_em(symbol="南向资金")
            if raw_s is not None and not raw_s.empty:
                dates = pd.to_datetime(raw_s["日期"]).dt.strftime("%Y-%m-%d")
                sub = raw_s.loc[dates >= cutoff_iso]
                df_s = pd.DataFrame(
                    {
                        "date": dates.loc[dates >= cutoff_iso],
                        "south_net_buy": pd.to_numeric(sub["当日成交净买额"], errors="coerce"),
                    }
                ).dropna(subset=["date"])
                total_saved += db.upsert_hsgt_daily(df_s)
                print(f"  ✓ Southbound history updated ({len(df_s)} rows, latest {df_s['date'].max()})")
        except Exception as e:
            print(f"  ! Southbound hist failed: {e}")

    # 5b) Today's summary (Northbound up/down breadth + Southbound net buy)
    try:
        summary = ak.stock_hsgt_fund_flow_summary_em()
        if summary is not None and not summary.empty:
            s_date = str(summary["交易日"].iloc[0])[:10]
            north = summary[summary["资金方向"] == "北向"]
            south = summary[summary["资金方向"] == "南向"]
            row = {
                "date": s_date,
                "south_net_buy": float(pd.to_numeric(south["成交净买额"], errors="coerce").sum()),
                "north_up_count": int(pd.to_numeric(north["上涨数"], errors="coerce").sum()),
                "north_down_count": int(pd.to_numeric(north["下跌数"], errors="coerce").sum()),
                "south_up_count": int(pd.to_numeric(south["上涨数"], errors="coerce").sum()),
                "south_down_count": int(pd.to_numeric(south["下跌数"], errors="coerce").sum()),
            }
            db.upsert_hsgt_daily(pd.DataFrame([row]))
            total_saved += 1
            print(
                f"  ✓ HSGT summary ({s_date}): Northbound {row['north_up_count']}↑/{row['north_down_count']}↓, "
                f"Southbound net {row['south_net_buy']:+.2f}亿"
            )
    except Exception as e:
        print(f"  ! HSGT summary failed: {e}")

    return total_saved


# ---------------------------------------------------------------------------
# 6. Leader Stock Lookup & Daily History (for Sector-Leader Resonance)
# ---------------------------------------------------------------------------
def _resolve_stock_symbol_tencent(name: str) -> Optional[str]:
    """Fast 50ms stock name -> Tencent symbol (e.g. 'sz002371') via gtimg smartbox."""
    clean = name.strip()
    if not clean:
        return None
    try:
        resp = requests.get(
            "https://smartbox.gtimg.cn/s3/",
            params={"v": "2", "q": clean, "t": "gp"},
            timeout=5,
        )
        resp.encoding = "utf-8"
        text = resp.text
        # Format: v_hint="sz~002371~北方华创~bfhc~GP-A^..."
        m = re.search(r'"([^"]+)"', text)
        if not m:
            return None
        for item in m.group(1).split("^"):
            parts = item.split("~")
            if len(parts) >= 5 and parts[0] in ("sh", "sz", "bj") and parts[4].startswith("GP"):
                if parts[2] == clean:
                    return f"{parts[0]}{parts[1]}"
        # Fallback to first A-share GP match
        for item in m.group(1).split("^"):
            parts = item.split("~")
            if len(parts) >= 5 and parts[0] in ("sh", "sz", "bj") and parts[4].startswith("GP"):
                return f"{parts[0]}{parts[1]}"
    except Exception:
        return None
    return None


def fetch_leader_stocks_history(
    db: MarketDatabase,
    leader_names: Iterable[str],
    trade_date: str,
    lookback_days: int = 160,
) -> int:
    """Resolve & fetch 90-trading-day history for leading stocks of key/inflection sectors."""
    names = sorted({n.strip() for n in leader_names if n and str(n).strip()})
    if not names:
        return 0

    cache = db.get_stock_code_cache()
    new_codes: Dict[str, str] = {}
    targets: List[Tuple[str, str]] = []

    for name in names:
        sym = cache.get(name)
        if not sym:
            sym = _resolve_stock_symbol_tencent(name)
            if sym:
                new_codes[name] = sym
        if sym:
            targets.append((name, sym))

    if new_codes:
        db.upsert_stock_codes(new_codes)

    end_ymd = _fmt_ymd(_parse_iso(trade_date))
    start_ymd = _fmt_ymd(_parse_iso(trade_date) - timedelta(days=lookback_days))

    todo = []
    for name, sym in targets:
        last_d = db.get_latest_leader_date(sym)
        if last_d and last_d >= trade_date:
            continue
        todo.append((name, sym))

    if not todo:
        return 0

    print(f"[Fetcher] Updating daily bars for {len(todo)} sector leader stocks...")
    ok = 0

    def _worker(name: str, sym: str) -> Optional[pd.DataFrame]:
        try:
            time.sleep(0.1)
            raw = ak.stock_zh_a_hist_tx(symbol=sym, start_date=start_ymd, end_date=end_ymd, adjust="qfq")
            if raw is not None and not raw.empty:
                return pd.DataFrame(
                    {
                        "symbol": sym,
                        "name": name,
                        "date": pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d"),
                        "open": pd.to_numeric(raw["open"], errors="coerce"),
                        "high": pd.to_numeric(raw["high"], errors="coerce"),
                        "low": pd.to_numeric(raw["low"], errors="coerce"),
                        "close": pd.to_numeric(raw["close"], errors="coerce"),
                        "volume": pd.to_numeric(raw["volume"], errors="coerce"),
                        "amount": pd.to_numeric(raw.get("amount", 0.0), errors="coerce"),
                    }
                ).dropna(subset=["date", "close"])
        except Exception:
            return None
        return None

    with ThreadPoolExecutor(max_workers=FETCH_MAX_WORKERS) as pool:
        futs = [pool.submit(_worker, n, s) for n, s in todo]
        for fut in as_completed(futs):
            df = fut.result()
            if df is not None and not df.empty:
                db.upsert_leader_stocks_daily(df)
                ok += 1

    print(f"  ✓ Updated {ok}/{len(todo)} leader stock histories")
    return ok


# ---------------------------------------------------------------------------
# Master Orchestrator
# ---------------------------------------------------------------------------
def update_all_data(
    db: MarketDatabase,
    lookback_days: int = DEFAULT_LOOKBACK_CALENDAR_DAYS,
    force_backfill: bool = False,
) -> str:
    """Full incremental update across all A-share data sources."""
    trade_date = fetch_all_indices(db, lookback_days=lookback_days, force_backfill=force_backfill)
    snapshot_df = fetch_ths_sectors_snapshot(db, trade_date)
    fetch_all_sectors_history(
        db, snapshot_df, trade_date, lookback_days=lookback_days, force_backfill=force_backfill
    )
    fetch_shenwan_l1(db, trade_date, lookback_days=lookback_days, force_backfill=force_backfill)
    fetch_margin_history(db, trade_date, lookback_days=lookback_days, force_backfill=force_backfill)
    fetch_hsgt_data(db, trade_date, lookback_days=lookback_days, force_backfill=force_backfill)
    return trade_date
