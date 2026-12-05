#!/usr/bin/env bash
# 国内 VPS (Ubuntu / Debian) 一键部署脚本：
#   1. 创建 Python venv 并通过清华镜像安装依赖
#   2. 写入 systemd 常驻服务 (market-hub.service，端口 8765)
#   3. 注册工作日 15:35 自动增量同步定时任务 (cron)
#
# 用法：
#   HUB_API_KEY="你的密钥" bash deploy/setup_vps.sh

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HUB_API_KEY="${HUB_API_KEY:-$(openssl rand -hex 16)}"
HUB_PORT="${HUB_PORT:-8765}"
SERVICE_USER="${SUDO_USER:-$(whoami)}"

echo "==> [1/4] Project dir: ${PROJECT_DIR}"
cd "${PROJECT_DIR}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found. Please install python3 & python3-venv first."
  exit 1
fi

echo "==> [2/4] Setting up virtualenv & installing requirements (Tsinghua mirror)..."
python3 -m venv .venv
.venv/bin/pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv/bin/pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo "==> [3/4] Writing systemd service (/etc/systemd/system/market-hub.service)..."
SERVICE_FILE="/etc/systemd/system/market-hub.service"
sudo tee "${SERVICE_FILE}" >/dev/null <<EOF
[Unit]
Description=A-Share Market Data Hub (FastAPI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${SERVICE_USER}
WorkingDirectory=${PROJECT_DIR}
Environment="TZ=Asia/Shanghai"
Environment="HUB_API_KEY=${HUB_API_KEY}"
ExecStart=${PROJECT_DIR}/.venv/bin/uvicorn hub_server:app --host 0.0.0.0 --port ${HUB_PORT}
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now market-hub.service

echo "==> [4/4] Registering Mon-Fri 15:35 CST cronjob for hub_sync.py..."
CRON_LINE="35 15 * * 1-5 cd \"${PROJECT_DIR}\" && \"${PROJECT_DIR}/.venv/bin/python\" hub_sync.py >> \"${PROJECT_DIR}/data/sync.log\" 2>&1"
(crontab -l 2>/dev/null | grep -v "hub_sync.py" || true; echo "${CRON_LINE}") | crontab -

echo ""
echo "================================================================"
echo "✅ A-Share Market Data Hub 部署完成！"
echo "   服务地址 : http://<VPS_TAILSCALE_IP>:${HUB_PORT}"
echo "   API Key  : ${HUB_API_KEY}"
echo "   健康检查 : curl http://127.0.0.1:${HUB_PORT}/health"
echo "   首次全量 : cd \"${PROJECT_DIR}\" && .venv/bin/python hub_sync.py"
echo "   查看日志 : sudo journalctl -u market-hub -f"
echo "================================================================"
