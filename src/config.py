"""Configuration for A-Share Market Heatmap & Sector Rotation Dashboard."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
OUTPUT_DIR = ROOT_DIR / "output"
DB_PATH = DATA_DIR / "market_cache.sqlite"

# Initial history backfill in calendar days (~1.5 years -> ~360 trading days,
# enough for 252-day rolling percentiles + MA120 + RRG smoothing).
DEFAULT_LOOKBACK_CALENDAR_DAYS = 550

# Major A-share benchmark and style indices
INDICES = {
    "sh000985": {"name": "中证全指", "role": "benchmark"},
    "sh000001": {"name": "上证指数", "role": "broad"},
    "sz399001": {"name": "深证成指", "role": "broad"},
    "sh000300": {"name": "沪深300", "role": "large_cap"},
    "sh000852": {"name": "中证1000", "role": "small_cap"},
    "sz399006": {"name": "创业板指", "role": "growth"},
    "sh000922": {"name": "中证红利", "role": "dividend"},
}

BENCHMARK_SYMBOL = "sh000985"  # 中证全指 as all-A benchmark

# Concurrency & throttling for THS / SW / leader stock history requests
FETCH_MAX_WORKERS = 4
FETCH_SLEEP_SECONDS = 0.15
FETCH_RETRIES = 2

# Shenwan Level-1 top weighted leader stocks to track per industry
SW1_TOP_LEADERS = 2

# Backtest & history chart parameters
HISTORY_CHART_DAYS = 250
BACKTEST_WARMUP_DAYS = 70
BACKTEST_COOLDOWN_DAYS = 10
