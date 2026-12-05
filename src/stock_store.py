"""Dedicated SQLite store for full A-share 10-year daily bars (qfq).

Kept separate from `market_cache.sqlite` so the dashboard snapshot (`/api/db/download`)
stays compact (~30-50 MB) while full A-share daily history (~5,500+ stocks x 10y)
lives in `data/ashare_stocks_daily.sqlite` and is queried via indexed SQL endpoints.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import pandas as pd

from .config import DATA_DIR

STOCKS_DB_PATH = DATA_DIR / "ashare_stocks_daily.sqlite"

# GB2312 Level-1 pinyin initial boundaries (covers ~3,755 most common Hanzi)
_GBK_BOUNDARIES: List[Tuple[int, str]] = [
    (0xB0A1, "a"), (0xB0C5, "b"), (0xB2C1, "c"), (0xB4EE, "d"), (0xB6EA, "e"),
    (0xB7A2, "f"), (0xB8C1, "g"), (0xB9FE, "h"), (0xBBF7, "j"), (0xBFA6, "k"),
    (0xC0AC, "l"), (0xC2E8, "m"), (0xC4C3, "n"), (0xC5B6, "o"), (0xC5BE, "p"),
    (0xC6DA, "q"), (0xC8BB, "r"), (0xC8F6, "s"), (0xCBFA, "t"), (0xCDDA, "w"),
    (0xCEF4, "x"), (0xD1B9, "y"), (0xD4D1, "z"),
]

# Common A-share stock name characters outside GB2312 Level-1 or frequent polyphones
_EXTRA_PINYIN_INITIALS: Dict[str, str] = {
    "锂": "l", "钛": "t", "锆": "g", "镁": "m", "钴": "g", "镍": "n", "钨": "w", "钼": "m",
    "钒": "f", "铬": "g", "锰": "m", "锑": "t", "铋": "b", "锗": "z", "镓": "j", "铟": "y",
    "碲": "d", "硒": "x", "钪": "k", "钇": "y", "镧": "l", "铈": "s", "钕": "n", "铂": "b",
    "氟": "f", "溴": "x", "矽": "x", "晟": "s", "昊": "h", "烨": "y", "瀚": "h", "泓": "h",
    "铠": "k", "鑫": "x", "睿": "r", "宸": "c", "昇": "s", "恺": "k", "厦": "x", "藏": "z",
    "乐": "l", "莞": "g", "泸": "l", "涪": "f", "赣": "g", "皖": "w", "闽": "m", "粤": "y",
    "鄂": "e", "湘": "x", "桂": "g", "滇": "d", "黔": "q", "渝": "y", "沪": "h", "甬": "y",
    "衢": "q", "亳": "b", "濮": "p", "漯": "l", "麒": "q", "麟": "l", "鲲": "k", "鸿": "h",
    "鼎": "d", "铭": "m", "锐": "r", "锦": "j", "键": "j", "昱": "y", "晖": "h", "皓": "h",
    "喆": "z", "琪": "q", "琦": "q", "瑞": "r", "璟": "j", "玮": "w", "璞": "p", "盈": "y",
    "迈": "m", "迪": "d", "凯": "k", "汇": "h", "恒": "h", "创": "c", "芯": "x", "药": "y",
    "重": "z", "长": "c", "行": "h", "广": "g", "盛": "s", "达": "d", "通": "t", "科": "k",
}


def to_pinyin_initials(text: str) -> str:
    """Convert Chinese stock name to lowercase pinyin initials (e.g. '贵州茅台' -> 'gzmt')."""
    out: List[str] = []
    for ch in str(text).strip():
        if ch.isascii():
            if ch.isalnum():
                out.append(ch.lower())
            continue
        if ch in _EXTRA_PINYIN_INITIALS:
            out.append(_EXTRA_PINYIN_INITIALS[ch])
            continue
        try:
            gbk = ch.encode("gbk")
            if len(gbk) == 2:
                code = (gbk[0] << 8) + gbk[1]
                if 0xB0A1 <= code <= 0xD7F9:
                    initial = ""
                    for bound, letter in _GBK_BOUNDARIES:
                        if code >= bound:
                            initial = letter
                        else:
                            break
                    if initial:
                        out.append(initial)
        except UnicodeEncodeError:
            pass
    return "".join(out)


def code_to_symbol(code: str) -> str:
    """Convert a 6-digit A-share code to Tencent-style prefixed symbol (sh/sz/bj)."""
    c = str(code).strip()
    if len(c) == 8 and c[:2].lower() in ("sh", "sz", "bj"):
        return c.lower()
    c = c.zfill(6)
    if c.startswith(("92", "4", "8")):
        return f"bj{c}"
    if c.startswith(("6", "9")):
        return f"sh{c}"
    return f"sz{c}"


def _to_float(val: Any) -> Optional[float]:
    if val is None or pd.isna(val):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


class StockDailyStore:
    def __init__(self, db_path: Path = STOCKS_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._search_cache: Optional[List[Dict[str, str]]] = None
        self._search_cache_count: int = -1

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=60.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA cache_size=-32000;")  # 32 MB page cache
        conn.execute("PRAGMA temp_store=MEMORY;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS stock_list (
                    symbol TEXT PRIMARY KEY,
                    code TEXT NOT NULL,
                    name TEXT NOT NULL,
                    market TEXT NOT NULL,
                    updated_date TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_stock_list_code ON stock_list(code);

                CREATE TABLE IF NOT EXISTS stocks_daily (
                    symbol TEXT NOT NULL,
                    date TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    amount REAL,
                    turnover REAL,
                    PRIMARY KEY (symbol, date)
                );
                CREATE INDEX IF NOT EXISTS idx_stocks_daily_date ON stocks_daily(date);

                CREATE TABLE IF NOT EXISTS sync_meta (
                    symbol TEXT PRIMARY KEY,
                    earliest_date TEXT,
                    latest_date TEXT,
                    row_count INTEGER DEFAULT 0,
                    backfill_start TEXT,
                    status TEXT DEFAULT 'ok',
                    last_error TEXT,
                    updated_at TEXT
                );
                """
            )

    # ---------- Stock Universe ----------
    def upsert_stock_list(self, stocks: Iterable[Tuple[str, str, str, str]], updated_date: str) -> int:
        rows = [(sym, code, name, market, updated_date) for sym, code, name, market in stocks]
        if not rows:
            return 0
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO stock_list (symbol, code, name, market, updated_date)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    code=excluded.code,
                    name=excluded.name,
                    market=excluded.market,
                    updated_date=excluded.updated_date
                """,
                rows,
            )
        return len(rows)

    def list_stocks(self, market: Optional[str] = None, query: Optional[str] = None) -> pd.DataFrame:
        sql = "SELECT symbol, code, name, market, updated_date FROM stock_list"
        clauses: List[str] = []
        params: List[Any] = []
        if market:
            clauses.append("market = ?")
            params.append(market.lower())
        if query:
            q = f"%{query.strip()}%"
            clauses.append("(symbol LIKE ? OR code LIKE ? OR name LIKE ?)")
            params.extend([q, q, q])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY symbol"
        with self._connect() as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def resolve_symbol(self, query: str) -> Tuple[Optional[str], Optional[str]]:
        """Resolve symbol, 6-digit code, or exact Chinese name from stock_list."""
        q = query.strip()
        if not q:
            return None, None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT symbol, name FROM stock_list
                WHERE symbol = ? OR code = ? OR name = ?
                LIMIT 1
                """,
                (q.lower(), q, q),
            ).fetchone()
            if row:
                return str(row[0]), str(row[1])
        return None, None

    # ---------- Sync Metadata ----------
    def load_sync_meta(self) -> Dict[str, Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT symbol, earliest_date, latest_date, row_count, backfill_start, status, last_error, updated_at FROM sync_meta"
            ).fetchall()
        return {
            r[0]: {
                "earliest_date": r[1],
                "latest_date": r[2],
                "row_count": r[3],
                "backfill_start": r[4],
                "status": r[5],
                "last_error": r[6],
                "updated_at": r[7],
            }
            for r in rows
        }

    def get_close_on_date(self, symbol: str, trade_date: str) -> Optional[float]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT close FROM stocks_daily WHERE symbol = ? AND date = ?",
                (symbol, trade_date),
            ).fetchone()
            return float(row[0]) if row and row[0] is not None else None

    # ---------- Batch Upsert ----------
    def upsert_batch(
        self,
        items: List[Tuple[str, Optional[pd.DataFrame], str, str, Optional[str], bool]],
    ) -> int:
        """Persist a batch of fetched stocks in a single transaction.

        Each tuple: (symbol, df_or_none, backfill_start, status, error_msg, replace_symbol)
        """
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        total_rows = 0
        with self._connect() as conn:
            for symbol, df, backfill_start, status, err_msg, replace_symbol in items:
                if replace_symbol and df is not None and not df.empty:
                    conn.execute("DELETE FROM stocks_daily WHERE symbol = ?", (symbol,))

                if df is not None and not df.empty:
                    bar_rows = [
                        (
                            symbol,
                            str(r["date"]),
                            _to_float(r.get("open")),
                            _to_float(r.get("high")),
                            _to_float(r.get("low")),
                            _to_float(r.get("close")),
                            _to_float(r.get("volume")),
                            _to_float(r.get("amount")),
                            _to_float(r.get("turnover")),
                        )
                        for r in df.to_dict("records")
                    ]
                    conn.executemany(
                        """
                        INSERT INTO stocks_daily
                            (symbol, date, open, high, low, close, volume, amount, turnover)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(symbol, date) DO UPDATE SET
                            open=excluded.open,
                            high=excluded.high,
                            low=excluded.low,
                            close=excluded.close,
                            volume=excluded.volume,
                            amount=excluded.amount,
                            turnover=excluded.turnover
                        """,
                        bar_rows,
                    )
                    total_rows += len(bar_rows)

                stats = conn.execute(
                    "SELECT MIN(date), MAX(date), COUNT(*) FROM stocks_daily WHERE symbol = ?",
                    (symbol,),
                ).fetchone()
                earliest, latest, cnt = stats if stats else (None, None, 0)

                conn.execute(
                    """
                    INSERT INTO sync_meta
                        (symbol, earliest_date, latest_date, row_count, backfill_start, status, last_error, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        earliest_date=excluded.earliest_date,
                        latest_date=excluded.latest_date,
                        row_count=excluded.row_count,
                        backfill_start=CASE
                            WHEN sync_meta.backfill_start IS NULL THEN excluded.backfill_start
                            WHEN excluded.backfill_start < sync_meta.backfill_start THEN excluded.backfill_start
                            ELSE sync_meta.backfill_start
                        END,
                        status=excluded.status,
                        last_error=excluded.last_error,
                        updated_at=excluded.updated_at
                    """,
                    (symbol, earliest, latest, int(cnt or 0), backfill_start, status, err_msg, now_str),
                )
        return total_rows

    # ---------- Indexed Queries (Low Memory) ----------
    def query_daily(
        self,
        symbol: Optional[str] = None,
        symbols: Optional[List[str]] = None,
        trade_date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> pd.DataFrame:
        sql = (
            "SELECT d.symbol, COALESCE(s.name, d.symbol) AS name, d.date, "
            "d.open, d.high, d.low, d.close, d.volume, d.amount, d.turnover "
            "FROM stocks_daily d LEFT JOIN stock_list s ON d.symbol = s.symbol"
        )
        clauses: List[str] = []
        params: List[Any] = []

        if symbol:
            clauses.append("d.symbol = ?")
            params.append(symbol.lower())
        elif symbols:
            placeholders = ",".join("?" for _ in symbols)
            clauses.append(f"d.symbol IN ({placeholders})")
            params.extend([s.lower() for s in symbols])

        if trade_date:
            clauses.append("d.date = ?")
            params.append(trade_date)
        else:
            if start_date:
                clauses.append("d.date >= ?")
                params.append(start_date)
            if end_date:
                clauses.append("d.date <= ?")
                params.append(end_date)

        if clauses:
            sql += " WHERE " + " AND ".join(clauses)

        if trade_date and not symbol and not symbols:
            sql += " ORDER BY d.symbol"
        else:
            sql += " ORDER BY d.symbol, d.date"

        if limit and limit > 0:
            sql += " LIMIT ?"
            params.append(int(limit))

        with self._connect() as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def get_stats(self) -> Dict[str, Any]:
        size_mb = round(self.db_path.stat().st_size / (1024 * 1024), 2) if self.db_path.exists() else 0.0
        with self._connect() as conn:
            universe_cnt = conn.execute("SELECT COUNT(*) FROM stock_list").fetchone()[0]
            meta_row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END),
                    SUM(row_count),
                    MIN(earliest_date),
                    MAX(latest_date)
                FROM sync_meta
                """
            ).fetchone()
        synced_syms, ok_syms, err_syms, total_rows, earliest, latest = meta_row or (0, 0, 0, 0, None, None)
        return {
            "db_path": str(self.db_path),
            "db_size_mb": size_mb,
            "universe_count": int(universe_cnt or 0),
            "synced_symbols": int(synced_syms or 0),
            "ok_symbols": int(ok_syms or 0),
            "error_symbols": int(err_syms or 0),
            "total_rows": int(total_rows or 0),
            "earliest_date": earliest,
            "latest_date": latest,
        }

    # ---------- Pinyin Search & K-Line Resampling ----------
    def _ensure_search_cache(self) -> List[Dict[str, str]]:
        with self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM stock_list").fetchone()[0]
            if self._search_cache is not None and cnt == self._search_cache_count:
                return self._search_cache
            rows = conn.execute(
                "SELECT symbol, code, name, market FROM stock_list ORDER BY symbol"
            ).fetchall()
        cache: List[Dict[str, str]] = []
        for sym, code, name, market in rows:
            py = to_pinyin_initials(name)
            cache.append(
                {
                    "symbol": str(sym),
                    "code": str(code),
                    "name": str(name),
                    "market": str(market),
                    "pinyin": py,
                }
            )
        self._search_cache = cache
        self._search_cache_count = len(cache)
        return cache

    def search_stocks(self, query: str, limit: int = 15) -> List[Dict[str, str]]:
        """Fuzzy search A-share stocks by code, prefixed symbol, pinyin initials, or Chinese name."""
        q = query.strip().lower()
        cache = self._ensure_search_cache()
        if not q:
            return cache[:limit]

        scored: List[Tuple[int, str, Dict[str, str]]] = []
        for item in cache:
            code = item["code"]
            sym = item["symbol"]
            name_l = item["name"].lower()
            py = item["pinyin"]

            if q == code or q == sym:
                score = 0
            elif q == py or q == name_l:
                score = 1
            elif code.startswith(q) or sym.startswith(q):
                score = 2
            elif py.startswith(q):
                score = 3
            elif name_l.startswith(q):
                score = 4
            elif q in py or q in code or q in name_l:
                score = 5
            else:
                continue
            scored.append((score, code, item))

        scored.sort(key=lambda x: (x[0], x[1]))
        return [item for _, _, item in scored[:limit]]

    def get_kline(
        self,
        symbol: str,
        period: str = "daily",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        """Return OHLCV + MA20 + MA60 + pct_chg for daily, weekly, or monthly K-lines."""
        df = self.query_daily(symbol=symbol)
        if df.empty:
            return df

        df = df.sort_values("date").reset_index(drop=True)
        p = period.lower().strip()

        if p in ("weekly", "monthly"):
            dt = pd.to_datetime(df["date"])
            if p == "weekly":
                iso = dt.dt.isocalendar()
                grp_key = iso["year"].astype(str) + "-W" + iso["week"].astype(str).str.zfill(2)
            else:
                grp_key = dt.dt.strftime("%Y-%m")

            df = (
                df.assign(_grp=grp_key)
                .groupby("_grp", sort=True, as_index=False)
                .agg(
                    symbol=("symbol", "first"),
                    name=("name", "first"),
                    date=("date", "last"),
                    open=("open", "first"),
                    high=("high", "max"),
                    low=("low", "min"),
                    close=("close", "last"),
                    volume=("volume", "sum"),
                    amount=("amount", "sum"),
                    turnover=("turnover", "sum"),
                )
                .drop(columns=["_grp"])
                .sort_values("date")
                .reset_index(drop=True)
            )

        df["ma20"] = df["close"].rolling(20, min_periods=20).mean().round(2)
        df["ma60"] = df["close"].rolling(60, min_periods=60).mean().round(2)
        df["pct_chg"] = (df["close"].pct_change() * 100.0).round(2)

        if start_date:
            df = df[df["date"] >= start_date]
        if end_date:
            df = df[df["date"] <= end_date]
        return df.reset_index(drop=True)
