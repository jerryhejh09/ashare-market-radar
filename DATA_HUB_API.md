# A-Share Market Data Hub — Agent 调用规范与接口手册

本文档面向 **AI Agents 与开发者**，定义如何调用部署在国内 VPS 上的统一 A 股行情数据中心（`hub_server.py`）。  
**原则**：凡涉及 A 股指数、行业板块、两融/跨境宏观、个股日线查询，**一律优先调用本 Data Hub**，不要在海外直接高频请求 AkShare / 东方财富 / 同花顺源站。

---

## 1. 连接与鉴权

- **环境变量**（推荐配置在 `~/.zshrc` 或 Agent 运行环境中，勿将密钥硬编码进代码）：
  ```bash
  export MARKET_HUB_URL="http://<VPS_IP_OR_TAILSCALE_IP>:8765"   # SSH隧道时为 http://127.0.0.1:8765
  export MARKET_HUB_API_KEY="<your-api-key>"
  ```
- **鉴权方式**：所有 `/api/*` 接口均需携带 HTTP Header：
  ```http
  X-API-Key: <MARKET_HUB_API_KEY>
  ```
- **机器可读规范**：`GET {MARKET_HUB_URL}/openapi.json`（Swagger 交互调试页：`{MARKET_HUB_URL}/docs`）。
- **数据更新周期**：VPS 已配置工作日 **15:35（北京时间）** 自动增量同步；如需立即更新可调用 `POST /api/sync`。

---

## 2. 接口总览

| 接口路径 | 方法 | 鉴权 | 主要参数 | 用途 |
| :--- | :---: | :---: | :--- | :--- |
| `/health` | `GET` | 否 | 无 | 健康检查、服务器时间、各表行数与最新日期 |
| `/api/indices/daily` | `GET` | 是 | `symbol`, `start_date`, `end_date` | 7 个主要宽基与风格指数日线 |
| `/api/sectors/daily` | `GET` | 是 | `sector`, `start_date`, `end_date` | 同花顺 90 个细分行业历史日线 |
| `/api/sectors/snapshot` | `GET` | 是 | `date` | 同花顺 90 行业当日收盘快照（净流入/涨跌家数/领涨股） |
| `/api/sw/meta` | `GET` | 是 | 无 | 申万一级 31 行业最新估值（PE/PB/股息率/成份数） |
| `/api/sw/daily` | `GET` | 是 | `sector`, `start_date`, `end_date` | 申万一级 31 行业历史日线 |
| `/api/macro/margin` | `GET` | 是 | `start_date`, `end_date` | 全市场两融余额、融资买入额、平均维持担保比例 |
| `/api/macro/hsgt` | `GET` | 是 | `start_date`, `end_date` | 沪深港通（南向每日净买额历史 + 北向标的池涨跌家数） |
| `/api/stock/{query}` | `GET` | 是 | `days`(1~3000), `start_date`, `end_date`, `refresh` | **任意 A 股前复权 10 年日线**（优先直查全市场个股库） |
| `/api/stocks/list` | `GET` | 是 | `market`(`sh`/`sz`/`bj`), `q` | 全市场 A 股股票列表（沪深北全量约 5,500+ 只） |
| `/api/stocks/search` | `GET` | 是 | `q`, `limit`(1~50) | 按拼音缩写（如 `gzmt`）、代码或中文名模糊联想搜索 |
| `/api/stocks/kline/{query}` | `GET` | 是 | `period`(`daily`/`weekly`/`monthly`), `start_date`, `end_date` | 单股 10 年日/周/月 K 线（前复权 + MA20 + MA60 + 涨跌幅） |
| `/api/stocks/daily` | `GET` | 是 | `symbol`, `symbols`(<=50), `date`, `start_date`, `end_date`, `limit` | **全市场 A 股 10 年前复权日线**（支持单股、批量或单日全市场截面） |
| `/api/stocks/stats` | `GET` | 是 | 无 | 全市场个股库覆盖率、总行数、日期范围与磁盘占用 |
| `/api/db/download` | `GET` | 是 | 无 | 下载 WAL 事务一致的核心仪表盘库（`market_cache.sqlite`，不含全量个股） |
| `/api/sync` | `POST` | 是 | `lookback_days`(30~4000), `force_backfill`(bool) | 触发 VPS 后台同步（带并发锁，防重入） |
| `/api/sync/status` | `GET` | 是 | 无 | 查询后台同步状态 |

> **日期参数格式**：所有 `start_date`、`end_date`、`date` 均统一为 `YYYY-MM-DD`（例如 `2026-11-01`）。

---

## 3. 核心接口入参、返回结构与单位说明

### 3.1 任意 A 股个股日线 — `GET /api/stock/{query}` & `/api/stocks/*`
- **双库解耦存储**：
  - `data/market_cache.sqlite`：存放 10 年宽基指数、同花顺 90 行业、申万 31 一级、两融与沪深港通（约数十 MB，供 `/api/db/download` 快速同步到本地 Dashboard）。
  - `data/ashare_stocks_daily.sqlite`：独立存放**全市场 5,500+ 只 A 股（沪/深/北）过去 10 年前复权（`qfq`）日线**；工作日 15:35 由 `hub_sync.py` 自动每日增量追加，并自动检测除权除息导致的 `qfq` 漂移并自愈重拉。
- `query` 支持三种写法：
  - 带交易所前缀：`sz002371`、`sh600519`、`bj920002`
  - 6 位纯数字代码：`002371`、`600519`、`920002`（服务端自动补前缀）
  - 中文股票简称：`北方华创`、`贵州茅台`
- `GET /api/stock/{query}` 参数：`days`（默认 `250`，范围 `1 ~ 3000`，可直接拉满 10 年）、`start_date`、`end_date`、`refresh`（默认 `false`）。
- `GET /api/stocks/daily` 支持三种高频研究场景：
  - 单股 10 年：`?symbol=600519&start_date=2016-12-01`
  - 多股批量（最多 50 只）：`?symbols=600519,000858,300750&start_date=2024-01-01`
  - 单日全市场截面：`?date=2026-12-02`（返回当日全部 A 股日线，含 `turnover` 换手率）
- **返回示例**：
  ```json
  {
    "symbol": "sh600519",
    "name": "贵州茅台",
    "source": "stocks_db",
    "fetched_from_upstream": false,
    "count": 2429,
    "data": [
      {
        "symbol": "sh600519",
        "name": "贵州茅台",
        "date": "2026-12-02",
        "open": 1470.58,
        "high": 1494.74,
        "low": 1462.0,
        "close": 1481.78,
        "volume": 3982800.0,
        "amount": 5897556400.0,
        "turnover": 0.0032
      }
    ]
  }
  ```
- **单位**：价格为前复权元，`volume` 为股，`amount` 为**元**，`turnover` 为小数形式换手率（`0.0032` 即 `0.32%`）。

### 3.2 宽基与风格指数日线 — `GET /api/indices/daily`
- 已内置的 7 个 `symbol`：
  - `sh000985`（中证全指，全市场基准）
  - `sh000001`（上证指数）、`sz399001`（深证成指）
  - `sh000300`（沪深300）、`sh000852`（中证1000）
  - `sz399006`（创业板指）、`sh000922`（中证红利）
- **返回结构**：`{"count": N, "data": [{"symbol", "name", "date", "open", "high", "low", "close", "volume", "amount"}]}`
- **单位**：`amount` 为**元**（除以 `1e8` 得亿元）。

### 3.3 同花顺 90 细分行业 — `GET /api/sectors/daily` & `/api/sectors/snapshot`
- `/api/sectors/daily` 返回字段：`sector`, `date`, `open`, `high`, `low`, `close`, `volume`, `amount`（**元**）, `is_synthetic`（`0` 官方历史，`1` 当日快照合成）。
- `/api/sectors/snapshot` 返回字段：
  ```json
  {
    "trade_date": "2026-12-02",
    "count": 90,
    "data": [
      {
        "sector": "半导体",
        "date": "2026-12-02",
        "pct_change": 2.35,
        "total_volume": 1520.4,
        "total_amount": 890.5,
        "net_inflow": 18.6,
        "up_count": 120,
        "down_count": 32,
        "avg_price": 45.2,
        "lead_stock": "北方华创",
        "lead_stock_price": 570.1,
        "lead_stock_pct": 10.0
      }
    ]
  }
  ```
- **单位注意**：快照中 `total_amount` 与 `net_inflow` 的单位为**亿元**，`pct_change` / `lead_stock_pct` 为百分比数值（`2.35` 即 `+2.35%`）。

### 3.4 申万一级 31 行业 — `GET /api/sw/meta` & `/api/sw/daily`
- `/api/sw/meta` 字段：`code`, `name`, `constituent_count`, `pe_static`, `pe_ttm`, `pb`, `dividend_yield`（%）, `updated_date`。
- `/api/sw/daily` 字段：`code`, `sector`, `date`, `open`, `high`, `low`, `close`, `volume`, `amount`（**元**）。

### 3.5 两融与沪深港通 — `GET /api/macro/margin` & `/api/macro/hsgt`
- `/api/macro/margin` 字段：
  - `date`, `fin_balance`（融资余额，**亿元**）, `sec_balance`（融券余额，**亿元**）, `fin_buy`（当日融资买入额，**亿元**）, `sec_sell`（融券卖出额，**亿元**）, `active_investors`（参与交易投资者数，人）, `avg_guarantee_ratio`（平均维持担保比例，%）。
- `/api/macro/hsgt` 字段：
  - `date`, `south_net_buy`（南向资金当日净买额，**亿元**）, `north_up_count`（北向标的上涨数）, `north_down_count`（北向标的下跌数）, `south_up_count`, `south_down_count`。
  - *(注：北向资金自 2024 年 8 月起交易所停更每日净买额，故采用北向标的池涨跌家数宽度替代。)*

---

## 4. 快速调用代码模板

### 4.1 Python（仅依赖 `requests`，任意独立 Agent 可直接复用）
```python
import os
import requests

HUB_URL = os.environ["MARKET_HUB_URL"].rstrip("/")
HEADERS = {"X-API-Key": os.environ["MARKET_HUB_API_KEY"]}

def fetch_hub(path: str, params: dict | None = None) -> dict:
    resp = requests.get(f"{HUB_URL}{path}", params=params, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.json()

# 示例 1：查个股近 120 天前复权日线
stock = fetch_hub("/api/stock/北方华创", {"days": 120})["data"]

# 示例 2：查今日 90 细分行业快照
snapshot = fetch_hub("/api/sectors/snapshot")["data"]

# 示例 3：查半导体近 3 个月日线
semi = fetch_hub("/api/sectors/daily", {"sector": "半导体", "start_date": "2026-09-01"})["data"]
```

### 4.2 Python SDK（复用本项目 `src/hub_client.py`）
```python
from src.hub_client import MarketHubClient

hub = MarketHubClient()  # 自动读取 MARKET_HUB_URL & MARKET_HUB_API_KEY
df_stock  = hub.get_stock("600519", start_date="2016-12-01")           # 单股 10 年前复权日线
df_batch  = hub.get_stocks_daily(symbols=["600519", "300750"], start_date="2020-01-01")
df_xsec   = hub.get_stocks_daily(trade_date="2026-12-02")              # 单日全市场截面
df_list   = hub.get_stocks_list(market="sh")                           # 沪市股票列表
stats     = hub.get_stocks_stats()                                     # 10 年个股库统计
df_snap   = hub.get_sectors_snapshot()
df_sw     = hub.get_sw_meta()
df_margin = hub.get_macro_margin(start_date="2016-12-01")
```

### 4.3 `curl` 命令行
```bash
# 健康检查
curl "$MARKET_HUB_URL/health"

# 查个股
curl -H "X-API-Key: $MARKET_HUB_API_KEY" "$MARKET_HUB_URL/api/stock/600519?days=60"

# 下载完整 SQLite 快照到本地
curl -H "X-API-Key: $MARKET_HUB_API_KEY" "$MARKET_HUB_URL/api/db/download" -o market_cache.sqlite
```

---

## 5. 常见错误码
- `401 Unauthorized`：缺少或错误的 `X-API-Key` 请求头。
- `404 Not Found`：`/api/stock/{query}` 无法识别该 A 股代码或中文简称。
- `422 Unprocessable Entity`：查询参数超出范围（例如 `/api/stock` 的 `days` 必须满足 `1 <= days <= 3000`）。
- `502 Bad Gateway`：个股首次按需拉取时上游数据源临时失败，稍后重试即可。
