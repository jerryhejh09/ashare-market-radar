"""SQLite persistence layer for A-share indices, THS/SW sectors, macro flows, and leader stocks."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from .config import DB_PATH


class MarketDatabase:
    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS indices_daily (
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    PRIMARY KEY (symbol, date)
                );
                CREATE INDEX IF NOT EXISTS idx_indices_date ON indices_daily(date);

                CREATE TABLE IF NOT EXISTS sectors_daily (
                    sector TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    is_synthetic INTEGER DEFAULT 0,
                    PRIMARY KEY (sector, date)
                );
                CREATE INDEX IF NOT EXISTS idx_sectors_date ON sectors_daily(date);

                CREATE TABLE IF NOT EXISTS sectors_snapshot (
                    sector TEXT NOT NULL,
                    date TEXT NOT NULL,
                    pct_change REAL,
                    total_volume REAL,
                    total_amount REAL,
                    net_inflow REAL,
                    up_count INTEGER,
                    down_count INTEGER,
                    avg_price REAL,
                    lead_stock TEXT,
                    lead_stock_price REAL,
                    lead_stock_pct REAL,
                    PRIMARY KEY (sector, date)
                );

                CREATE TABLE IF NOT EXISTS sw_sectors_meta (
                    code TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    constituent_count INTEGER,
                    pe_static REAL,
                    pe_ttm REAL,
                    pb REAL,
                    dividend_yield REAL,
                    updated_date TEXT
                );

                CREATE TABLE IF NOT EXISTS sw_sectors_daily (
                    code TEXT NOT NULL,
                    sector TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    PRIMARY KEY (code, date)
                );
                CREATE INDEX IF NOT EXISTS idx_sw_sectors_date ON sw_sectors_daily(date);

                CREATE TABLE IF NOT EXISTS margin_daily (
                    date TEXT PRIMARY KEY,
                    fin_balance REAL,
                    sec_balance REAL,
                    fin_buy REAL,
                    sec_sell REAL,
                    active_investors REAL,
                    collateral_value REAL,
                    avg_guarantee_ratio REAL
                );

                CREATE TABLE IF NOT EXISTS hsgt_daily (
                    date TEXT PRIMARY KEY,
                    south_net_buy REAL,
                    north_up_count INTEGER,
                    north_down_count INTEGER,
                    south_up_count INTEGER,
                    south_down_count INTEGER
                );

                CREATE TABLE IF NOT EXISTS stock_code_cache (
                    name TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS leader_stocks_daily (
                    symbol TEXT NOT NULL,
                    name TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    PRIMARY KEY (symbol, date)
                );
                CREATE INDEX IF NOT EXISTS idx_leader_date ON leader_stocks_daily(date);
                """
            )

    # ---------- Latest date helpers ----------
    def get_latest_index_date(self, symbol: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(date) FROM indices_daily WHERE symbol = ?", (symbol,)
            ).fetchone()
            return row[0] if row and row[0] else None

    def get_latest_sector_date(self, sector: str, exclude_synthetic: bool = True) -> Optional[str]:
        with self._connect() as conn:
            sql = (
                "SELECT MAX(date) FROM sectors_daily WHERE sector = ? AND is_synthetic = 0"
                if exclude_synthetic
                else "SELECT MAX(date) FROM sectors_daily WHERE sector = ?"
            )
            row = conn.execute(sql, (sector,)).fetchone()
            return row[0] if row and row[0] else None

    def get_latest_sw_date(self, code: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(date) FROM sw_sectors_daily WHERE code = ?", (code,)
            ).fetchone()
            return row[0] if row and row[0] else None

    def get_latest_margin_date(self) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(date) FROM margin_daily").fetchone()
            return row[0] if row and row[0] else None

    def get_latest_hsgt_date(self) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(date) FROM hsgt_daily").fetchone()
            return row[0] if row and row[0] else None

    def get_latest_leader_date(self, symbol: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(date) FROM leader_stocks_daily WHERE symbol = ?", (symbol,)
            ).fetchone()
            return row[0] if row and row[0] else None

    # ---------- Upserts ----------
    def upsert_indices_daily(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["symbol"]),
                str(r["name"]),
                str(r["date"]),
                _to_float(r.get("open")),
                _to_float(r.get("high")),
                _to_float(r.get("low")),
                _to_float(r.get("close")),
                _to_float(r.get("volume")),
                _to_float(r.get("amount")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO indices_daily
                    (symbol, name, date, open, high, low, close, volume, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, date) DO UPDATE SET
                    name=excluded.name, open=excluded.open, high=excluded.high,
                    low=excluded.low, close=excluded.close, volume=excluded.volume,
                    amount=excluded.amount
                """,
                rows,
            )
        return len(rows)

    def upsert_sectors_daily(self, df: pd.DataFrame, is_synthetic: int = 0) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["sector"]),
                str(r["date"]),
                _to_float(r.get("open")),
                _to_float(r.get("high")),
                _to_float(r.get("low")),
                _to_float(r.get("close")),
                _to_float(r.get("volume")),
                _to_float(r.get("amount")),
                int(is_synthetic),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO sectors_daily
                    (sector, date, open, high, low, close, volume, amount, is_synthetic)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sector, date) DO UPDATE SET
                    open=excluded.open, high=excluded.high, low=excluded.low,
                    close=excluded.close, volume=excluded.volume, amount=excluded.amount,
                    is_synthetic=excluded.is_synthetic
                """,
                rows,
            )
        return len(rows)

    def upsert_sectors_snapshot(self, df: pd.DataFrame, trade_date: str) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["sector"]),
                trade_date,
                _to_float(r.get("pct_change")),
                _to_float(r.get("total_volume")),
                _to_float(r.get("total_amount")),
                _to_float(r.get("net_inflow")),
                _to_int(r.get("up_count")),
                _to_int(r.get("down_count")),
                _to_float(r.get("avg_price")),
                str(r.get("lead_stock", "") or ""),
                _to_float(r.get("lead_stock_price")),
                _to_float(r.get("lead_stock_pct")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO sectors_snapshot
                    (sector, date, pct_change, total_volume, total_amount, net_inflow,
                     up_count, down_count, avg_price, lead_stock, lead_stock_price, lead_stock_pct)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(sector, date) DO UPDATE SET
                    pct_change=excluded.pct_change, total_volume=excluded.total_volume,
                    total_amount=excluded.total_amount, net_inflow=excluded.net_inflow,
                    up_count=excluded.up_count, down_count=excluded.down_count,
                    avg_price=excluded.avg_price, lead_stock=excluded.lead_stock,
                    lead_stock_price=excluded.lead_stock_price, lead_stock_pct=excluded.lead_stock_pct
                """,
                rows,
            )
        return len(rows)

    def upsert_sw_meta(self, df: pd.DataFrame, updated_date: str) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["code"]),
                str(r["name"]),
                _to_int(r.get("constituent_count")),
                _to_float(r.get("pe_static")),
                _to_float(r.get("pe_ttm")),
                _to_float(r.get("pb")),
                _to_float(r.get("dividend_yield")),
                updated_date,
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO sw_sectors_meta
                    (code, name, constituent_count, pe_static, pe_ttm, pb, dividend_yield, updated_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                    name=excluded.name, constituent_count=excluded.constituent_count,
                    pe_static=excluded.pe_static, pe_ttm=excluded.pe_ttm,
                    pb=excluded.pb, dividend_yield=excluded.dividend_yield,
                    updated_date=excluded.updated_date
                """,
                rows,
            )
        return len(rows)

    def upsert_sw_daily(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["code"]),
                str(r["sector"]),
                str(r["date"]),
                _to_float(r.get("open")),
                _to_float(r.get("high")),
                _to_float(r.get("low")),
                _to_float(r.get("close")),
                _to_float(r.get("volume")),
                _to_float(r.get("amount")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO sw_sectors_daily
                    (code, sector, date, open, high, low, close, volume, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code, date) DO UPDATE SET
                    sector=excluded.sector, open=excluded.open, high=excluded.high,
                    low=excluded.low, close=excluded.close, volume=excluded.volume,
                    amount=excluded.amount
                """,
                rows,
            )
        return len(rows)

    def upsert_margin_daily(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["date"]),
                _to_float(r.get("fin_balance")),
                _to_float(r.get("sec_balance")),
                _to_float(r.get("fin_buy")),
                _to_float(r.get("sec_sell")),
                _to_float(r.get("active_investors")),
                _to_float(r.get("collateral_value")),
                _to_float(r.get("avg_guarantee_ratio")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO margin_daily
                    (date, fin_balance, sec_balance, fin_buy, sec_sell,
                     active_investors, collateral_value, avg_guarantee_ratio)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    fin_balance=excluded.fin_balance, sec_balance=excluded.sec_balance,
                    fin_buy=excluded.fin_buy, sec_sell=excluded.sec_sell,
                    active_investors=excluded.active_investors,
                    collateral_value=excluded.collateral_value,
                    avg_guarantee_ratio=excluded.avg_guarantee_ratio
                """,
                rows,
            )
        return len(rows)

    def upsert_hsgt_daily(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["date"]),
                _to_float(r.get("south_net_buy")),
                _to_int(r.get("north_up_count")),
                _to_int(r.get("north_down_count")),
                _to_int(r.get("south_up_count")),
                _to_int(r.get("south_down_count")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO hsgt_daily
                    (date, south_net_buy, north_up_count, north_down_count, south_up_count, south_down_count)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    south_net_buy=COALESCE(excluded.south_net_buy, hsgt_daily.south_net_buy),
                    north_up_count=COALESCE(excluded.north_up_count, hsgt_daily.north_up_count),
                    north_down_count=COALESCE(excluded.north_down_count, hsgt_daily.north_down_count),
                    south_up_count=COALESCE(excluded.south_up_count, hsgt_daily.south_up_count),
                    south_down_count=COALESCE(excluded.south_down_count, hsgt_daily.south_down_count)
                """,
                rows,
            )
        return len(rows)

    def get_stock_code_cache(self) -> Dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT name, symbol FROM stock_code_cache").fetchall()
            return {r[0]: r[1] for r in rows}

    def upsert_stock_codes(self, mapping: Dict[str, str]) -> None:
        if not mapping:
            return
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO stock_code_cache (name, symbol) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET symbol=excluded.symbol",
                list(mapping.items()),
            )

    def upsert_leader_stocks_daily(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        rows = [
            (
                str(r["symbol"]),
                str(r["name"]),
                str(r["date"]),
                _to_float(r.get("open")),
                _to_float(r.get("high")),
                _to_float(r.get("low")),
                _to_float(r.get("close")),
                _to_float(r.get("volume")),
                _to_float(r.get("amount")),
            )
            for _, r in df.iterrows()
        ]
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO leader_stocks_daily
                    (symbol, name, date, open, high, low, close, volume, amount)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol, date) DO UPDATE SET
                    name=excluded.name, open=excluded.open, high=excluded.high,
                    low=excluded.low, close=excluded.close, volume=excluded.volume,
                    amount=excluded.amount
                """,
                rows,
            )
        return len(rows)

    # ---------- Loaders ----------
    def load_indices_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT symbol, name, date, open, high, low, close, volume, amount "
                "FROM indices_daily ORDER BY symbol, date",
                conn,
            )

    def load_sectors_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT sector, date, open, high, low, close, volume, amount, is_synthetic "
                "FROM sectors_daily ORDER BY sector, date",
                conn,
            )

    def load_latest_snapshot(self, trade_date: Optional[str] = None) -> pd.DataFrame:
        with self._connect() as conn:
            if trade_date is None:
                row = conn.execute("SELECT MAX(date) FROM sectors_snapshot").fetchone()
                if not row or not row[0]:
                    return pd.DataFrame()
                trade_date = row[0]
            return pd.read_sql_query(
                "SELECT * FROM sectors_snapshot WHERE date = ?",
                conn,
                params=(trade_date,),
            )

    def load_sw_meta(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM sw_sectors_meta ORDER BY code", conn)

    def load_sw_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT code, sector, date, open, high, low, close, volume, amount "
                "FROM sw_sectors_daily ORDER BY sector, date",
                conn,
            )

    def load_margin_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM margin_daily ORDER BY date", conn)

    def load_hsgt_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query("SELECT * FROM hsgt_daily ORDER BY date", conn)

    def load_leader_stocks_daily(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT symbol, name, date, open, high, low, close, volume, amount "
                "FROM leader_stocks_daily ORDER BY name, date",
                conn,
            )


def _to_float(val) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _to_int(val) -> Optional[int]:
    if val is None or pd.isna(val):
        return None
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return None
