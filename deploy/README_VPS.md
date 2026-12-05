# 国内 VPS 行情数据中心（Market Data Hub）部署与多 Agent 共享指南

将本项目的抓取与 SQLite 底座部署在**国内轻量 VPS**（阿里云/腾讯云 2C2G 即可），每天收盘自动同步一次，供你海外的 MacBook 及多个 A 股 Agent 统一读取，彻底解决海外 IP 限流与多 Agent 重复抓取问题。

---

## 一、 5 分钟快速部署（国内 VPS）

### 1. 上传代码到国内 VPS
在本地打包或 `rsync` 上传（排除 `.venv` 和 `output`）：
```bash
rsync -avz --exclude '.venv' --exclude 'output' --exclude '__pycache__' \
  "/Users/kevinhe/Development/Antigravity/Stock market/" \
  root@你的国内VPS公网IP:/opt/stock-hub/
```

### 2. 一键安装服务 + 定时同步（Ubuntu/Debian 推荐）
登录 VPS 后执行：
```bash
cd /opt/stock-hub
HUB_API_KEY="设置一个你自己的强密钥" bash deploy/setup_vps.sh
```
脚本会自动完成：
- 创建 `.venv` 并通过清华源安装依赖；
- 启动常驻服务 `market-hub.service`（监听 `8765` 端口）；
- 配置工作日 **15:35（北京时间）** 自动运行 `hub_sync.py` 增量同步指数、90 细分行业、31 申万一级、两融、沪深港通与重点龙头股。

随后手动跑一次首次全量同步（约 1 分钟）：
```bash
.venv/bin/python hub_sync.py
```

> **或者使用 Docker 部署**：
> ```bash
> HUB_API_KEY="你的强密钥" docker compose -f deploy/docker-compose.yml up -d --build
> ```

---

## 二、 免备案安全组网（推荐 Tailscale）

国内服务器公网绑定域名走 80/443 需要 ICP 备案，**最省心、最安全的方式是用 Tailscale 组私有内网**：
1. 在国内 VPS 和你的海外电脑/Agent 宿主机分别安装并登录同一个 Tailscale 账号：
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up
   ```
2. 拿到国内 VPS 的 Tailscale 内网 IP（形如 `100.x.y.z`），阿里云/腾讯云防火墙**无需对外开放 `8765` 公网端口**。
3. 海外测试连通性：
   ```bash
   curl http://100.x.y.z:8765/health
   ```

---

## 三、 海外电脑与多个 Agent 如何使用？

先在海外电脑/Agent 环境中配置两个环境变量（写入 `~/.zshrc`）：
```bash
export MARKET_HUB_URL="http://100.x.y.z:8765"
export MARKET_HUB_API_KEY="你的强密钥"
```

### 用法 1：大盘/板块轮动 Dashboard（1 秒拉库生成网页）
海外不再直连 AkShare，直接从国内 VPS 拉取 WAL 安全的最新 SQLite 快照并本地生成网页：
```bash
cd "/Users/kevinhe/Development/Antigravity/Stock market"
.venv/bin/python run_daily.py --from-hub --open
```

### 用法 2：其他 Agent（如个股模块 / 持仓体检 / 备选股票池）直接调用 Python SDK
```python
from src.hub_client import MarketHubClient

hub = MarketHubClient()  # 自动读取 MARKET_HUB_URL 和 MARKET_HUB_API_KEY

# 1. 按代码或中文名查任意 A 股前复权日线（VPS 未缓存时自动从腾讯抓取并落库）
df_stock = hub.get_stock("北方华创", days=120)
df_moutai = hub.get_stock("600519", days=250)

# 2. 获取行业与宽基数据
df_idx = hub.get_indices_daily(symbol="sh000985", start_date="2026-01-01")
df_sec = hub.get_sectors_daily(sector="半导体", start_date="2026-06-01")
df_snap = hub.get_sectors_snapshot()
df_sw = hub.get_sw_meta()
df_margin = hub.get_macro_margin(start_date="2026-01-01")
```

### 用法 3：HTTP API 速查（非 Python Agent 也可直接调）
所有 `/api/*` 请求需带 Header：`X-API-Key: 你的强密钥`

| 接口 | 方法 | 说明 |
| :--- | :---: | :--- |
| `/health` | `GET` | 健康检查 + 各数据表最新日期与行数（无需鉴权） |
| `/api/indices/daily` | `GET` | 宽基指数日线（支持 `symbol`, `start_date`, `end_date`） |
| `/api/sectors/daily` | `GET` | 同花顺 90 行业日线（支持 `sector`, `start_date`, `end_date`） |
| `/api/sectors/snapshot` | `GET` | 同花顺行业当日快照（支持 `date`） |
| `/api/sw/meta` & `/api/sw/daily` | `GET` | 申万一级 31 行业估值与日线 |
| `/api/macro/margin` & `/api/macro/hsgt` | `GET` | 两融余额/担保比例与沪深港通历史 |
| `/api/stock/{query}` | `GET` | 任意 A 股前复权日线（支持代码或中文名，自动缓存） |
| `/api/db/download` | `GET` | 下载 WAL 一致性完整 SQLite 快照 |
| `/api/sync` & `/api/sync/status` | `POST`/`GET` | 手动触发 VPS 后台增量同步 / 查询进度 |
