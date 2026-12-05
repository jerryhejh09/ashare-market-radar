#!/usr/bin/env python3
"""Lightweight local web server for the A-Share K-Line Terminal UI.

Serves `web/index.html` on http://127.0.0.1:8788 and transparently proxies `/api/*`
to the China VPS Data Hub with `X-API-Key` injected server-side (no manual login needed).

Usage:
    MARKET_HUB_URL=http://127.0.0.1:8765 MARKET_HUB_API_KEY=... .venv/bin/python chart_app.py
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Optional

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

ROOT_DIR = Path(__file__).resolve().parent
HTML_PATH = ROOT_DIR / "web" / "index.html"

HUB_URL = os.environ.get("MARKET_HUB_URL", "http://127.0.0.1:8765").strip().rstrip("/")
HUB_API_KEY = os.environ.get("MARKET_HUB_API_KEY", "").strip()
SSH_TARGET = os.environ.get("MARKET_HUB_SSH", "").strip()
LOCAL_TUNNEL_PORT = int(os.environ.get("MARKET_HUB_LOCAL_PORT", "8765"))

_tunnel_lock = threading.Lock()

app = FastAPI(title="A-Share K-Line Local Proxy")


def _ensure_ssh_tunnel() -> bool:
    """Auto-establish SSH tunnel to the China VPS when HUB_URL points to 127.0.0.1."""
    if not SSH_TARGET or "127.0.0.1" not in HUB_URL:
        return False
    with _tunnel_lock:
        # Double-check if another request already restored the tunnel
        try:
            r = requests.get(f"{HUB_URL}/health", timeout=2)
            if r.status_code == 200:
                return True
        except requests.RequestException:
            pass

        print(f"[ChartApp] Reconnecting SSH tunnel to {SSH_TARGET} (port {LOCAL_TUNNEL_PORT})...", flush=True)
        cmd = [
            "ssh",
            "-o", "ConnectTimeout=15",
            "-o", "ServerAliveInterval=30",
            "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes",
            "-o", "BatchMode=yes",
            "-fNL", f"{LOCAL_TUNNEL_PORT}:127.0.0.1:8765",
            SSH_TARGET,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        return res.returncode == 0


@app.get("/", response_class=HTMLResponse)
@app.get("/chart", response_class=HTMLResponse)
def index() -> HTMLResponse:
    if not HTML_PATH.exists():
        raise HTTPException(status_code=404, detail="web/index.html not found")
    return HTMLResponse(content=HTML_PATH.read_text(encoding="utf-8"))


@app.get("/api/{path:path}")
def proxy_api(path: str, request: Request) -> Response:
    url = f"{HUB_URL}/api/{path}"
    headers = {}
    key: Optional[str] = HUB_API_KEY or request.headers.get("x-api-key")
    if key:
        headers["X-API-Key"] = key

    def _call() -> requests.Response:
        return requests.get(
            url,
            params=dict(request.query_params),
            headers=headers,
            timeout=20,
        )

    try:
        resp = _call()
    except requests.ConnectionError:
        if _ensure_ssh_tunnel():
            try:
                resp = _call()
            except requests.RequestException as exc:
                raise HTTPException(
                    status_code=502,
                    detail=f"Cannot reach Market Hub at {HUB_URL} after tunnel reconnect: {exc}",
                )
        else:
            raise HTTPException(
                status_code=502,
                detail=f"Cannot reach Market Hub at {HUB_URL} (SSH tunnel reconnect failed)",
            )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Cannot reach Market Hub at {HUB_URL}: {exc}",
        )

    return Response(
        content=resp.content,
        status_code=resp.status_code,
        media_type=resp.headers.get("content-type", "application/json"),
    )


if __name__ == "__main__":
    port = int(os.environ.get("CHART_PORT", "8788"))
    print(f"[ChartApp] Serving A-Share K-Line Terminal at http://127.0.0.1:{port} -> Hub {HUB_URL}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
