#!/usr/bin/env python3
"""Resumable 10-year backfill & daily incremental sync for ALL A-share stocks (qfq daily).

Stores data in `data/ashare_stocks_daily.sqlite` via `StockDailyStore`, keeping the main
`market_cache.sqlite` lightweight for fast overseas dashboard snapshots.

Usage:
    # Full 10-year backfill (resumable; skips already-backfilled & up-to-date stocks)
    .venv/bin/python sync_all_stocks.py --years 10 --workers 5

    # Daily incremental sync (run after market close; auto-heals qfq drift on dividends)
    .venv/bin/python sync_all_stocks.py --years 10 --workers 5

    # Retry only previously failed symbols
    .venv/bin/python sync_all_stocks.py --retry-errors
"""

from __future__ import annotations

import os

# Keep log files clean (akshare uses tqdm internally)
os.environ.setdefault("TQDM_DISABLE", "1")

import argparse
import gc
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import akshare as ak
import pandas as pd

from src.database import MarketDatabase
from src.stock_store import StockDailyStore, code_to_symbol


def _fmt_ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def _parse_iso(s: str) -> date:
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def _detect_latest_trade_date() -> str:
    """Use benchmark index latest date from market_cache.sqlite, falling back to live index."""
    try:
        db = MarketDatabase()
        d = db.get_latest_index_date("sh000985") or db.get_latest_index_date("sh000001")
        if d:
            return d
    except Exception:
        pass
    try:
        today = date.today()
        raw = ak.index_zh_daily_tx(
            symbol="sh000001",
            start_date=_fmt_ymd(today - timedelta(days=20)),
            end_date=_fmt_ymd(today),
        )
        if raw is not None and not raw.empty:
            return pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d").max()
    except Exception:
        pass
    return date.today().strftime("%Y-%m-%d")


def refresh_universe(store: StockDailyStore, trade_date: str) -> pd.DataFrame:
    """Fetch full A-share universe (SH + SZ + BJ) via ak.stock_info_a_code_name()."""
    print("[StockSync] Refreshing full A-share stock universe...")
    raw = ak.stock_info_a_code_name()
    if raw is None or raw.empty:
        existing = store.list_stocks()
        if not existing.empty:
            print(f"  ! Universe fetch returned empty, using cached {len(existing)} symbols")
            return existing
        raise RuntimeError("Failed to fetch A-share stock universe")

    rows: List[Tuple[str, str, str, str]] = []
    for _, r in raw.iterrows():
        code = str(r["code"]).strip().zfill(6)
        name = str(r["name"]).strip()
        sym = code_to_symbol(code)
        market = sym[:2]
        rows.append((sym, code, name, market))

    n = store.upsert_stock_list(rows, updated_date=trade_date)
    print(f"  ✓ Universe updated: {n} A-share symbols")
    return store.list_stocks()


def _fetch_tx_qfq(
    symbol: str, start_ymd: str, end_ymd: str, retries: int = 3
) -> Tuple[Optional[pd.DataFrame], Optional[str]]:
    last_err: Optional[str] = None
    for attempt in range(retries):
        try:
            raw = ak.stock_zh_a_hist_tx(
                symbol=symbol,
                start_date=start_ymd,
                end_date=end_ymd,
                adjust="qfq",
            )
            if raw is None or raw.empty:
                return pd.DataFrame(), None
            df = pd.DataFrame(
                {
                    "date": pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d"),
                    "open": pd.to_numeric(raw["open"], errors="coerce"),
                    "high": pd.to_numeric(raw["high"], errors="coerce"),
                    "low": pd.to_numeric(raw["low"], errors="coerce"),
                    "close": pd.to_numeric(raw["close"], errors="coerce"),
                    "volume": pd.to_numeric(raw["volume"], errors="coerce"),
                    "amount": pd.to_numeric(raw.get("amount", 0.0), errors="coerce"),
                    "turnover": pd.to_numeric(raw.get("turnover", None), errors="coerce"),
                }
            ).dropna(subset=["date", "close"])
            return df, None
        except Exception as exc:
            last_err = str(exc)
            time.sleep(0.5 * (attempt + 1))
    return None, last_err


def sync_all_stocks(
    years: int = 10,
    workers: int = 5,
    batch_size: int = 25,
    retry_errors_only: bool = False,
    skip_universe_refresh: bool = False,
    limit: Optional[int] = None,
    trade_date: Optional[str] = None,
) -> Dict[str, Any]:
    store = StockDailyStore()
    t0 = time.time()
    latest_trade_date = trade_date or _detect_latest_trade_date()
    end_dt = _parse_iso(latest_trade_date)
    # Use 365 * years + 5 days buffer so 10 full years are guaranteed
    target_start_dt = end_dt - timedelta(days=years * 365 + 5)
    target_start_iso = target_start_dt.strftime("%Y-%m-%d")
    target_start_ymd = _fmt_ymd(target_start_dt)
    end_ymd = _fmt_ymd(end_dt)

    if skip_universe_refresh:
        universe = store.list_stocks()
        if universe.empty:
            universe = refresh_universe(store, latest_trade_date)
    else:
        universe = refresh_universe(store, latest_trade_date)

    meta_map = store.load_sync_meta()

    # Build work queue: (symbol, mode, start_ymd, prev_latest_date, prev_close)
    tasks: List[Tuple[str, str, str, Optional[str], Optional[float]]] = []
    skipped = 0

    for sym in universe["symbol"].tolist():
        m = meta_map.get(sym)
        if retry_errors_only:
            if m and m.get("status") == "error":
                tasks.append((sym, "backfill", target_start_ymd, None, None))
            else:
                skipped += 1
            continue

        if m is None or m.get("status") == "error":
            tasks.append((sym, "backfill", target_start_ymd, None, None))
            continue

        bf_start = m.get("backfill_start")
        last_d = m.get("latest_date")

        # Need deeper backfill if previous backfill_start is newer than target_start_iso
        if not bf_start or bf_start > target_start_iso:
            tasks.append((sym, "backfill", target_start_ymd, None, None))
            continue

        # Already backfilled to target_start_iso; check if incremental update needed
        if last_d and last_d >= latest_trade_date:
            skipped += 1
            continue

        if m.get("status") == "empty" and m.get("updated_at", "")[:10] >= latest_trade_date:
            skipped += 1
            continue

        if last_d:
            inc_start = _fmt_ymd(_parse_iso(last_d) - timedelta(days=10))
            prev_close = store.get_close_on_date(sym, last_d)
            tasks.append((sym, "incremental", inc_start, last_d, prev_close))
        else:
            tasks.append((sym, "backfill", target_start_ymd, None, None))

    if limit and limit > 0:
        tasks = tasks[:limit]

    print(
        f"[StockSync] target={target_start_iso}..{latest_trade_date} | "
        f"universe={len(universe)} | todo={len(tasks)} | skipped={skipped} | workers={workers}"
    )

    if not tasks:
        stats = store.get_stats()
        print(f"[StockSync] Everything up to date! {stats}")
        return stats

    def _worker(
        task: Tuple[str, str, str, Optional[str], Optional[float]]
    ) -> Tuple[str, Optional[pd.DataFrame], str, str, Optional[str], bool, bool]:
        sym, mode, start_ymd, prev_date, prev_close = task
        df, err = _fetch_tx_qfq(sym, start_ymd, end_ymd)
        if err is not None:
            return sym, None, target_start_iso, "error", err, False, False

        healed = False
        replace_symbol = False

        # Auto-heal qfq drift if ex-dividend/split shifted previous close
        if mode == "incremental" and prev_date and prev_close and df is not None and not df.empty:
            overlap = df[df["date"] == prev_date]
            if not overlap.empty:
                new_close = float(overlap["close"].iloc[0])
                if prev_close > 0 and abs(new_close - prev_close) / prev_close > 1e-4:
                    full_df, full_err = _fetch_tx_qfq(sym, target_start_ymd, end_ymd)
                    if full_err is None and full_df is not None and not full_df.empty:
                        df = full_df
                        replace_symbol = True
                        healed = True

        status = "ok" if (df is not None and not df.empty) else "empty"
        return sym, df, target_start_iso, status, None, replace_symbol, healed

    pending_batch: List[Tuple[str, Optional[pd.DataFrame], str, str, Optional[str], bool]] = []
    done = 0
    ok_cnt = 0
    empty_cnt = 0
    err_cnt = 0
    healed_cnt = 0
    rows_written = 0

    chunk_size = 200
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for offset in range(0, len(tasks), chunk_size):
            chunk = tasks[offset : offset + chunk_size]
            futs = [pool.submit(_worker, t) for t in chunk]
            for fut in as_completed(futs):
                sym, df, bf_start, status, err_msg, replace_sym, healed = fut.result()
                pending_batch.append((sym, df, bf_start, status, err_msg, replace_sym))
                done += 1
                if status == "ok":
                    ok_cnt += 1
                elif status == "empty":
                    empty_cnt += 1
                else:
                    err_cnt += 1
                if healed:
                    healed_cnt += 1

                if len(pending_batch) >= batch_size or done == len(tasks):
                    rows_written += store.upsert_batch(pending_batch)
                    pending_batch.clear()

                if done % 200 == 0 or done == len(tasks):
                    elapsed = time.time() - t0
                    rate = done / max(elapsed, 0.1)
                    eta_min = (len(tasks) - done) / max(rate, 0.01) / 60.0
                    print(
                        f"  [StockSync] {done}/{len(tasks)} ({done/len(tasks)*100:.1f}%) | "
                        f"ok={ok_cnt} empty={empty_cnt} err={err_cnt} qfq_healed={healed_cnt} | "
                        f"+{rows_written:,} rows | {rate:.2f} sym/s | ETA {eta_min:.1f}m",
                        flush=True,
                    )
            gc.collect()

    stats = store.get_stats()
    elapsed_min = (time.time() - t0) / 60.0
    print(
        f"[StockSync] Finished in {elapsed_min:.2f}m! "
        f"ok={ok_cnt} empty={empty_cnt} err={err_cnt} qfq_healed={healed_cnt} | "
        f"DB={stats['db_size_mb']} MB, total_rows={stats['total_rows']:,}, "
        f"range={stats['earliest_date']}..{stats['latest_date']}",
        flush=True,
    )
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="All A-share 10-year qfq daily backfill & incremental sync")
    parser.add_argument("--years", type=int, default=10, help="History window in years (default: 10)")
    parser.add_argument("--workers", type=int, default=5, help="Concurrent fetch workers (default: 5)")
    parser.add_argument("--batch-size", type=int, default=25, help="SQLite commit batch size (default: 25)")
    parser.add_argument("--retry-errors", action="store_true", help="Retry only symbols with status='error'")
    parser.add_argument("--skip-universe", action="store_true", help="Reuse cached stock_list without refreshing")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of symbols (for testing)")
    args = parser.parse_args()

    sync_all_stocks(
        years=args.years,
        workers=args.workers,
        batch_size=args.batch_size,
        retry_errors_only=args.retry_errors,
        skip_universe_refresh=args.skip_universe,
        limit=args.limit,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
