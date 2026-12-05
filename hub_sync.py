#!/usr/bin/env python3
"""Standalone incremental sync script for China VPS cronjob (e.g., Mon-Fri 15:35 CST).

Usage:
    .venv/bin/python hub_sync.py
    .venv/bin/python hub_sync.py --days 3660 --backfill
    .venv/bin/python hub_sync.py --skip-stocks
"""

from __future__ import annotations

import os

os.environ.setdefault("TQDM_DISABLE", "1")

import argparse
import sys
from datetime import datetime

from src.analytics import extract_priority_leader_names, run_full_analysis
from src.config import DEFAULT_LOOKBACK_CALENDAR_DAYS
from src.database import MarketDatabase
from src.fetcher import fetch_leader_stocks_history, update_all_data
from src.stock_store import STOCKS_DB_PATH
from sync_all_stocks import sync_all_stocks


def main() -> int:
    parser = argparse.ArgumentParser(description="China VPS A-Share Data Hub incremental sync")
    parser.add_argument("--days", type=int, default=DEFAULT_LOOKBACK_CALENDAR_DAYS)
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Force backfill full --days window even if latest dates are already present",
    )
    parser.add_argument(
        "--skip-leaders",
        action="store_true",
        help="Skip fetching priority sector leader stock histories",
    )
    parser.add_argument(
        "--skip-stocks",
        action="store_true",
        help="Skip daily incremental sync of full A-share stock database",
    )
    parser.add_argument(
        "--stock-years",
        type=int,
        default=10,
        help="History window in years for full A-share stock database (default: 10)",
    )
    args = parser.parse_args()

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[HubSync] Starting sync at {ts} (days={args.days}, backfill={args.backfill})...")
    db = MarketDatabase()
    trade_date = update_all_data(db, lookback_days=args.days, force_backfill=args.backfill)

    if not args.skip_leaders:
        prelim = run_full_analysis(db, include_backtest=False)
        leaders = extract_priority_leader_names(prelim)
        fetch_leader_stocks_history(db, leaders, trade_date)

    if not args.skip_stocks and STOCKS_DB_PATH.exists():
        print(f"[HubSync] Running incremental sync for full A-share stocks (trade_date={trade_date})...")
        sync_all_stocks(years=args.stock_years, workers=5, trade_date=trade_date)

    print(f"[HubSync] Done! Latest trade_date={trade_date}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
