"""Lightweight client SDK for overseas machines & multi-Agent workflows
to consume data from a China VPS A-Share Market Data Hub (`hub_server.py`).

Environment variables:
    MARKET_HUB_URL      e.g. http://100.x.y.z:8765  (Tailscale IP)
    MARKET_HUB_API_KEY  optional X-API-Key secret
"""

from __future__ import annotations

import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pandas as pd
import requests

from .config import DB_PATH


class MarketHubClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 30,
    ):
        url = (base_url or os.environ.get("MARKET_HUB_URL", "")).strip().rstrip("/")
        if not url:
            raise ValueError("Missing MARKET_HUB_URL (pass base_url or set env MARKET_HUB_URL)")
        self.base_url = url
        self.api_key = (api_key if api_key is not None else os.environ.get("MARKET_HUB_API_KEY", "")).strip()
        self.timeout = timeout

    def _headers(self) -> Dict[str, str]:
        return {"X-API-Key": self.api_key} if self.api_key else {}

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                resp = requests.get(
                    f"{self.base_url}{path}",
                    params={k: v for k, v in (params or {}).items() if v is not None},
                    headers=self._headers(),
                    timeout=max(self.timeout, 45),
                )
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                last_err = e
                if attempt < 2:
                    import time
                    time.sleep(1.5 * (attempt + 1))
        raise last_err  # type: ignore[misc]

    def health(self) -> Dict[str, Any]:
        return self._get_json("/health")

    def trigger_sync(self, lookback_days: int = 550) -> Dict[str, Any]:
        resp = requests.post(
            f"{self.base_url}/api/sync",
            params={"lookback_days": lookback_days},
            headers=self._headers(),
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def get_indices_daily(
        self,
        symbol: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        res = self._get_json("/api/indices/daily", {"symbol": symbol, "start_date": start_date, "end_date": end_date})
        return pd.DataFrame(res.get("data", []))

    def get_sectors_daily(
        self,
        sector: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        res = self._get_json("/api/sectors/daily", {"sector": sector, "start_date": start_date, "end_date": end_date})
        return pd.DataFrame(res.get("data", []))

    def get_sectors_snapshot(self, trade_date: Optional[str] = None) -> pd.DataFrame:
        res = self._get_json("/api/sectors/snapshot", {"date": trade_date})
        return pd.DataFrame(res.get("data", []))

    def get_sw_meta(self) -> pd.DataFrame:
        res = self._get_json("/api/sw/meta")
        return pd.DataFrame(res.get("data", []))

    def get_sw_daily(
        self,
        sector: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> pd.DataFrame:
        res = self._get_json("/api/sw/daily", {"sector": sector, "start_date": start_date, "end_date": end_date})
        return pd.DataFrame(res.get("data", []))

    def get_macro_margin(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> pd.DataFrame:
        res = self._get_json("/api/macro/margin", {"start_date": start_date, "end_date": end_date})
        return pd.DataFrame(res.get("data", []))

    def get_macro_hsgt(
        self, start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> pd.DataFrame:
        res = self._get_json("/api/macro/hsgt", {"start_date": start_date, "end_date": end_date})
        return pd.DataFrame(res.get("data", []))

    def get_stock(
        self,
        query: str,
        days: int = 250,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        refresh: bool = False,
    ) -> pd.DataFrame:
        """Fetch individual A-share daily OHLCV (qfq) by code (e.g. '002371'/'sz002371') or name ('北方华创')."""
        res = self._get_json(
            f"/api/stock/{query}",
            {
                "days": days,
                "start_date": start_date,
                "end_date": end_date,
                "refresh": str(refresh).lower(),
            },
        )
        return pd.DataFrame(res.get("data", []))

    def get_stocks_stats(self) -> Dict[str, Any]:
        """Return coverage, row count, date range, and DB size for the 10-year all-A-share store."""
        return self._get_json("/api/stocks/stats")

    def get_stocks_list(
        self, market: Optional[str] = None, query: Optional[str] = None
    ) -> pd.DataFrame:
        """List all A-share stocks in the 10-year store (optional market='sh'|'sz'|'bj' or substring q)."""
        res = self._get_json("/api/stocks/list", {"market": market, "q": query})
        return pd.DataFrame(res.get("data", []))

    def get_stocks_daily(
        self,
        symbol: Optional[str] = None,
        symbols: Optional[list[str]] = None,
        trade_date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> pd.DataFrame:
        """Query 10-year all-A-share qfq daily bars by symbol, symbol batch (<=50), or single date."""
        res = self._get_json(
            "/api/stocks/daily",
            {
                "symbol": symbol,
                "symbols": ",".join(symbols) if symbols else None,
                "date": trade_date,
                "start_date": start_date,
                "end_date": end_date,
                "limit": limit,
            },
        )
        return pd.DataFrame(res.get("data", []))

    def download_sqlite(self, dest_path: Path = DB_PATH) -> Path:
        """Atomically download the latest WAL-safe SQLite snapshot from the China VPS."""
        dest_path = Path(dest_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        resp = requests.get(
            f"{self.base_url}/api/db/download",
            headers=self._headers(),
            stream=True,
            timeout=max(self.timeout, 120),
        )
        resp.raise_for_status()

        tmp = tempfile.NamedTemporaryFile(dir=dest_path.parent, suffix=".sqlite.tmp", delete=False)
        tmp_path = Path(tmp.name)
        try:
            for chunk in resp.iter_content(chunk_size=1024 * 256):
                if chunk:
                    tmp.write(chunk)
            tmp.close()
            shutil.move(str(tmp_path), str(dest_path))
        except Exception:
            tmp.close()
            tmp_path.unlink(missing_ok=True)
            raise
        return dest_path


class RemoteHubDataSource:
    """Drop-in read-only adapter matching `MarketDatabase.load_*` methods,
    fetching ONLY the required date window via Aliyun Hub HTTP APIs (no local SQLite copy).
    """

    def __init__(self, client: MarketHubClient, lookback_days: int = 550):
        self.client = client
        self.start_date = (date.today() - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        self._cache: Dict[str, pd.DataFrame] = {}
        self._leaders_df: pd.DataFrame = pd.DataFrame()

    def load_indices_daily(self) -> pd.DataFrame:
        if "indices" not in self._cache:
            self._cache["indices"] = self.client.get_indices_daily(start_date=self.start_date)
        return self._cache["indices"]

    def load_sectors_daily(self) -> pd.DataFrame:
        if "sectors" not in self._cache:
            self._cache["sectors"] = self.client.get_sectors_daily(start_date=self.start_date)
        return self._cache["sectors"]

    def load_latest_snapshot(self, trade_date: Optional[str] = None) -> pd.DataFrame:
        key = f"snap_{trade_date or 'latest'}"
        if key not in self._cache:
            self._cache[key] = self.client.get_sectors_snapshot(trade_date=trade_date)
        return self._cache[key]

    def load_sw_meta(self) -> pd.DataFrame:
        if "sw_meta" not in self._cache:
            self._cache["sw_meta"] = self.client.get_sw_meta()
        return self._cache["sw_meta"]

    def load_sw_daily(self) -> pd.DataFrame:
        if "sw_daily" not in self._cache:
            self._cache["sw_daily"] = self.client.get_sw_daily(start_date=self.start_date)
        return self._cache["sw_daily"]

    def load_margin_daily(self) -> pd.DataFrame:
        if "margin" not in self._cache:
            self._cache["margin"] = self.client.get_macro_margin(start_date=self.start_date)
        return self._cache["margin"]

    def load_hsgt_daily(self) -> pd.DataFrame:
        if "hsgt" not in self._cache:
            self._cache["hsgt"] = self.client.get_macro_hsgt(start_date=self.start_date)
        return self._cache["hsgt"]

    def prefetch_leaders(self, names: Iterable[str], days: int = 120) -> int:
        unique_names = sorted({str(n).strip() for n in names if n and str(n).strip()})
        if not unique_names:
            return 0
        frames: List[pd.DataFrame] = []

        def _fetch_one(name: str) -> Optional[pd.DataFrame]:
            try:
                df = self.client.get_stock(name, days=days)
                if df is not None and not df.empty:
                    if "name" not in df.columns:
                        df["name"] = name
                    return df
            except Exception:
                return None
            return None

        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_fetch_one, n) for n in unique_names]
            for fut in as_completed(futs):
                df = fut.result()
                if df is not None and not df.empty:
                    frames.append(df)

        if frames:
            self._leaders_df = pd.concat(frames, ignore_index=True)
        return len(frames)

    def load_leader_stocks_daily(self) -> pd.DataFrame:
        return self._leaders_df
