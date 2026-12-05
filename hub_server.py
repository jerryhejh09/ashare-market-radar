#!/usr/bin/env python3
"""Lightweight A-Share Market Data Hub (FastAPI) for deployment on a China VPS.

Provides unified, read-only market data endpoints + WAL-safe SQLite snapshot download +
on-demand individual stock caching so multiple overseas Agents share one data center.

Run locally or on VPS:
    HUB_API_KEY=your_secret .venv/bin/uvicorn hub_server:app --host 0.0.0.0 --port 8765
"""

from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import akshare as ak
import numpy as np
import pandas as pd
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse

from src.config import DB_PATH, DEFAULT_LOOKBACK_CALENDAR_DAYS, ROOT_DIR
from src.database import MarketDatabase
from src.fetcher import _resolve_stock_symbol_tencent, update_all_data
from src.stock_store import StockDailyStore, code_to_symbol, to_pinyin_initials

app = FastAPI(
    title="A-Share Market Data Hub",
    description="Unified China-VPS market data service for multi-Agent A-share workflows",
    version="1.1.0",
)

DB = MarketDatabase(DB_PATH)
STOCK_STORE = StockDailyStore()
API_KEY = os.environ.get("HUB_API_KEY", "").strip()

_sync_lock = threading.Lock()
_sync_state: Dict[str, Any] = {
    "running": False,
    "last_started": None,
    "last_finished": None,
    "last_trade_date": None,
    "last_error": None,
}


# ---------------------------------------------------------------------------
# Auth & Helpers
# ---------------------------------------------------------------------------
def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


def _df_to_records(df: pd.DataFrame) -> List[Dict[str, Any]]:
    if df.empty:
        return []
    cleaned = df.replace({np.nan: None, np.inf: None, -np.inf: None})
    return cleaned.to_dict(orient="records")


def _filter_dates(
    df: pd.DataFrame, start_date: Optional[str], end_date: Optional[str]
) -> pd.DataFrame:
    if df.empty:
        return df
    if start_date:
        df = df[df["date"] >= start_date]
    if end_date:
        df = df[df["date"] <= end_date]
    return df


def _normalize_stock_query(query: str) -> tuple[Optional[str], str]:
    """Normalize a 6-digit code, prefixed symbol, or Chinese stock name into (symbol, name)."""
    q = query.strip()
    if not q:
        return None, ""

    # Check full A-share stock_list first (fast indexed lookup)
    sym_found, name_found = STOCK_STORE.resolve_symbol(q)
    if sym_found:
        return sym_found, name_found or sym_found

    # Already prefixed: sh600519 / sz002371 / bj920002
    if re.fullmatch(r"(sh|sz|bj)\d{6}", q.lower()):
        return q.lower(), q.lower()

    # Bare 6-digit A-share code
    if re.fullmatch(r"\d{6}", q):
        return code_to_symbol(q), q

    # Chinese name lookup (check SQLite cache first, then Tencent smartbox)
    cache = DB.get_stock_code_cache()
    if q in cache:
        return cache[q], q
    sym = _resolve_stock_symbol_tencent(q)
    if sym:
        DB.upsert_stock_codes({q: sym})
        return sym, q
    return None, q


def _run_background_sync(lookback_days: int, force_backfill: bool = False) -> None:
    if not _sync_lock.acquire(blocking=False):
        return
    try:
        _sync_state["running"] = True
        _sync_state["last_started"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _sync_state["last_error"] = None
        trade_date = update_all_data(DB, lookback_days=lookback_days, force_backfill=force_backfill)
        _sync_state["last_trade_date"] = trade_date
        _sync_state["last_finished"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except Exception as exc:
        _sync_state["last_error"] = str(exc)
        _sync_state["last_finished"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    finally:
        _sync_state["running"] = False
        _sync_lock.release()


# ---------------------------------------------------------------------------
# Health & Sync Control
# ---------------------------------------------------------------------------
@app.get("/health")
def health() -> Dict[str, Any]:
    with sqlite3.connect(DB.db_path) as conn:
        stats = {}
        for tbl in (
            "indices_daily",
            "sectors_daily",
            "sectors_snapshot",
            "sw_sectors_daily",
            "margin_daily",
            "hsgt_daily",
            "leader_stocks_daily",
        ):
            try:
                cnt, min_d, max_d = conn.execute(
                    f"SELECT COUNT(*), MIN(date), MAX(date) FROM {tbl}"
                ).fetchone()
                stats[tbl] = {"rows": cnt, "earliest_date": min_d, "latest_date": max_d}
            except sqlite3.OperationalError:
                stats[tbl] = {"rows": 0, "earliest_date": None, "latest_date": None}

    return {
        "status": "ok",
        "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "auth_enabled": bool(API_KEY),
        "sync": _sync_state,
        "tables": stats,
        "stocks_db": STOCK_STORE.get_stats(),
    }


@app.post("/api/sync", dependencies=[Depends(verify_api_key)])
def trigger_sync(
    background_tasks: BackgroundTasks,
    lookback_days: int = Query(default=DEFAULT_LOOKBACK_CALENDAR_DAYS, ge=30, le=4000),
    force_backfill: bool = Query(default=False),
) -> Dict[str, Any]:
    if _sync_state["running"]:
        return {"accepted": False, "message": "Sync already running", "state": _sync_state}
    background_tasks.add_task(_run_background_sync, lookback_days, force_backfill)
    return {"accepted": True, "message": "Sync started in background", "state": _sync_state}


@app.get("/api/sync/status", dependencies=[Depends(verify_api_key)])
def sync_status() -> Dict[str, Any]:
    return _sync_state


# ---------------------------------------------------------------------------
# Read-Only Market Data Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/indices/daily", dependencies=[Depends(verify_api_key)])
def get_indices_daily(
    symbol: Optional[str] = Query(default=None, description="e.g. sh000985, sh000300"),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = DB.load_indices_daily()
    if symbol:
        df = df[df["symbol"] == symbol]
    df = _filter_dates(df, start_date, end_date)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/sectors/daily", dependencies=[Depends(verify_api_key)])
def get_sectors_daily(
    sector: Optional[str] = Query(default=None, description="THS sector name, e.g. 半导体"),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = DB.load_sectors_daily()
    if sector:
        df = df[df["sector"] == sector]
    df = _filter_dates(df, start_date, end_date)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/sectors/snapshot", dependencies=[Depends(verify_api_key)])
def get_sectors_snapshot(
    trade_date: Optional[str] = Query(default=None, alias="date", description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = DB.load_latest_snapshot(trade_date)
    return {
        "trade_date": str(df["date"].iloc[0]) if not df.empty else None,
        "count": len(df),
        "data": _df_to_records(df),
    }


@app.get("/api/sw/meta", dependencies=[Depends(verify_api_key)])
def get_sw_meta() -> Dict[str, Any]:
    df = DB.load_sw_meta()
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/sw/daily", dependencies=[Depends(verify_api_key)])
def get_sw_daily(
    sector: Optional[str] = Query(default=None, description="Shenwan L1 name, e.g. 电子"),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = DB.load_sw_daily()
    if sector:
        df = df[df["sector"] == sector]
    df = _filter_dates(df, start_date, end_date)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/macro/margin", dependencies=[Depends(verify_api_key)])
def get_macro_margin(
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = _filter_dates(DB.load_margin_daily(), start_date, end_date)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/macro/hsgt", dependencies=[Depends(verify_api_key)])
def get_macro_hsgt(
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    df = _filter_dates(DB.load_hsgt_daily(), start_date, end_date)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/stock/{query}", dependencies=[Depends(verify_api_key)])
def get_stock_daily(
    query: str,
    days: int = Query(default=250, ge=1, le=3000),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    refresh: bool = Query(default=False, description="Force fetch from upstream even if cached"),
) -> Dict[str, Any]:
    """Individual A-share daily OHLCV (qfq). Reads 10y StockDailyStore first, falls back to live fetch."""
    symbol, display_name = _normalize_stock_query(query)
    if not symbol:
        raise HTTPException(status_code=404, detail=f"Cannot resolve A-share symbol for '{query}'")

    latest_bench = DB.get_latest_index_date("sh000985") or date.today().strftime("%Y-%m-%d")

    # 1) Prefer indexed 10-year StockDailyStore
    if not refresh:
        store_df = STOCK_STORE.query_daily(
            symbol=symbol, start_date=start_date, end_date=end_date
        )
        if not store_df.empty:
            if not start_date and not end_date:
                store_df = store_df.tail(days)
            return {
                "symbol": symbol,
                "name": str(store_df["name"].iloc[-1]) if "name" in store_df.columns else display_name,
                "source": "stocks_db",
                "fetched_from_upstream": False,
                "count": len(store_df),
                "data": _df_to_records(store_df),
            }

    # 2) Fallback to leader_stocks_daily / live Tencent fetch
    all_cached = DB.load_leader_stocks_daily()
    cached_sub = all_cached[all_cached["symbol"] == symbol] if not all_cached.empty else pd.DataFrame()
    cached_latest = str(cached_sub["date"].max()) if not cached_sub.empty else None

    need_fetch = refresh or cached_sub.empty or (cached_latest is not None and cached_latest < latest_bench)
    fetched = False

    if need_fetch:
        end_ymd = (end_date.replace("-", "") if end_date else date.today().strftime("%Y%m%d"))
        start_ymd = (
            start_date.replace("-", "")
            if start_date
            else (date.today() - timedelta(days=int(days * 1.6))).strftime("%Y%m%d")
        )
        try:
            raw = ak.stock_zh_a_hist_tx(symbol=symbol, start_date=start_ymd, end_date=end_ymd, adjust="qfq")
            if raw is not None and not raw.empty:
                df_new = pd.DataFrame(
                    {
                        "symbol": symbol,
                        "name": display_name,
                        "date": pd.to_datetime(raw["date"]).dt.strftime("%Y-%m-%d"),
                        "open": pd.to_numeric(raw["open"], errors="coerce"),
                        "high": pd.to_numeric(raw["high"], errors="coerce"),
                        "low": pd.to_numeric(raw["low"], errors="coerce"),
                        "close": pd.to_numeric(raw["close"], errors="coerce"),
                        "volume": pd.to_numeric(raw["volume"], errors="coerce"),
                        "amount": pd.to_numeric(raw.get("amount", 0.0), errors="coerce"),
                    }
                ).dropna(subset=["date", "close"])
                DB.upsert_leader_stocks_daily(df_new)
                cached_sub = df_new
                fetched = True
        except Exception as exc:
            if cached_sub.empty:
                raise HTTPException(status_code=502, detail=f"Upstream fetch failed for {symbol}: {exc}")

    cached_sub = _filter_dates(cached_sub, start_date, end_date).sort_values("date")
    if not start_date and not end_date:
        cached_sub = cached_sub.tail(days)
    return {
        "symbol": symbol,
        "name": display_name,
        "source": "leader_cache",
        "fetched_from_upstream": fetched,
        "count": len(cached_sub),
        "data": _df_to_records(cached_sub),
    }


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/chart", response_class=HTMLResponse, include_in_schema=False)
def serve_chart_page() -> HTMLResponse:
    """Serve the interactive A-share K-line web UI."""
    html_path = ROOT_DIR / "web" / "index.html"
    if not html_path.exists():
        raise HTTPException(status_code=404, detail="Chart UI (web/index.html) not found")
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/api/stocks/search", dependencies=[Depends(verify_api_key)])
def search_stocks(
    q: str = Query(default="", description="Code, prefixed symbol, pinyin initials (e.g. gzmt), or Chinese name"),
    limit: int = Query(default=15, ge=1, le=50),
) -> Dict[str, Any]:
    """Autocomplete search across all 5,500+ A-share stocks by pinyin initials, code, or name."""
    results = STOCK_STORE.search_stocks(query=q, limit=limit)
    return {"query": q, "count": len(results), "data": results}


@app.get("/api/stocks/kline/{query}", dependencies=[Depends(verify_api_key)])
def get_stock_kline(
    query: str,
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
) -> Dict[str, Any]:
    """Return daily, weekly, or monthly K-lines (qfq) with MA20 and MA60 for any A-share stock."""
    symbol, display_name = _normalize_stock_query(query)
    if not symbol:
        # Also allow direct pinyin initials query (e.g. /api/stocks/kline/gzmt)
        matches = STOCK_STORE.search_stocks(query, limit=1)
        if matches:
            symbol = matches[0]["symbol"]
            display_name = matches[0]["name"]
    if not symbol:
        raise HTTPException(status_code=404, detail=f"Cannot resolve A-share stock for '{query}'")

    df = STOCK_STORE.get_kline(
        symbol=symbol, period=period, start_date=start_date, end_date=end_date
    )
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No daily history found for '{symbol}'")

    name = str(df["name"].iloc[-1]) if "name" in df.columns else display_name
    records = _df_to_records(df)
    return {
        "symbol": symbol,
        "code": symbol[2:] if len(symbol) == 8 else symbol,
        "name": name,
        "market": symbol[:2] if len(symbol) == 8 else "",
        "pinyin": to_pinyin_initials(name),
        "period": period,
        "count": len(records),
        "latest": records[-1] if records else None,
        "data": records,
    }


@app.get("/api/stocks/stats", dependencies=[Depends(verify_api_key)])
def get_stocks_stats() -> Dict[str, Any]:
    """Coverage, row count, date range, and DB size of the 10-year all-A-share stock store."""
    return STOCK_STORE.get_stats()


@app.get("/api/stocks/list", dependencies=[Depends(verify_api_key)])
def get_stocks_list(
    market: Optional[str] = Query(default=None, description="Optional filter: sh / sz / bj"),
    q: Optional[str] = Query(default=None, description="Substring match on symbol, code, or name"),
) -> Dict[str, Any]:
    df = STOCK_STORE.list_stocks(market=market, query=q)
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/stocks/daily", dependencies=[Depends(verify_api_key)])
def get_stocks_daily(
    symbol: Optional[str] = Query(default=None, description="Single stock code/symbol/name, e.g. sh600519 or 600519"),
    symbols: Optional[str] = Query(default=None, description="Comma-separated symbols/codes (max 50)"),
    trade_date: Optional[str] = Query(default=None, alias="date", description="Single trading date YYYY-MM-DD for full-market cross-section"),
    start_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    end_date: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    limit: Optional[int] = Query(default=None, ge=1, le=50000),
) -> Dict[str, Any]:
    """Query 10-year all-A-share qfq daily bars by symbol, symbol batch, or single-date cross-section."""
    if not symbol and not symbols and not trade_date:
        raise HTTPException(
            status_code=400,
            detail="Provide at least one of: symbol, symbols, or date (YYYY-MM-DD)",
        )

    norm_symbol: Optional[str] = None
    norm_symbols: Optional[List[str]] = None

    if symbol:
        norm_symbol, _ = _normalize_stock_query(symbol)
        if not norm_symbol:
            raise HTTPException(status_code=404, detail=f"Cannot resolve A-share symbol '{symbol}'")
    elif symbols:
        raw_list = [s.strip() for s in symbols.split(",") if s.strip()]
        if len(raw_list) > 50:
            raise HTTPException(status_code=400, detail="At most 50 symbols per request")
        resolved: List[str] = []
        for item in raw_list:
            s_norm, _ = _normalize_stock_query(item)
            if s_norm:
                resolved.append(s_norm)
        if not resolved:
            raise HTTPException(status_code=404, detail="None of the requested symbols could be resolved")
        norm_symbols = resolved

    df = STOCK_STORE.query_daily(
        symbol=norm_symbol,
        symbols=norm_symbols,
        trade_date=trade_date,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return {"count": len(df), "data": _df_to_records(df)}


@app.get("/api/db/download", dependencies=[Depends(verify_api_key)])
def download_sqlite_snapshot(background_tasks: BackgroundTasks) -> FileResponse:
    """Create a WAL-safe online SQLite backup and stream it to overseas clients/Agents."""
    if not DB.db_path.exists():
        raise HTTPException(status_code=404, detail="SQLite database not found")

    tmp = tempfile.NamedTemporaryFile(prefix="market_snap_", suffix=".sqlite", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()

    src = sqlite3.connect(DB.db_path)
    dst = sqlite3.connect(tmp_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()

    background_tasks.add_task(lambda p: p.unlink(missing_ok=True), tmp_path)
    return FileResponse(
        path=tmp_path,
        filename=f"market_cache_{date.today().strftime('%Y-%m-%d')}.sqlite",
        media_type="application/octet-stream",
    )
