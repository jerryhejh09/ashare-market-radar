"""Self-contained interactive ECharts HTML Dashboard generator for A-Share Sector Rotation v2."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from .config import OUTPUT_DIR


def generate_dashboard(payload: Dict[str, Any], output_dir: Path = OUTPUT_DIR) -> tuple[Path, Path]:
    """Render analytics + backtest payload into a standalone interactive HTML dashboard."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    trade_date = payload["trade_date"]
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    data_json = json.dumps(payload, ensure_ascii=False)

    html = _HTML_TEMPLATE.replace("__DATA_JSON__", data_json).replace(
        "__GENERATED_AT__", generated_at
    )

    dated_path = output_dir / f"dashboard_{trade_date}.html"
    latest_path = output_dir / "latest.html"

    dated_path.write_text(html, encoding="utf-8")
    latest_path.write_text(html, encoding="utf-8")
    return dated_path, latest_path


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>A股中长线板块轮动与拐点雷达 v2</title>
  <script src="https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js"></script>
  <style>
    :root {
      --bg: #0b0f19;
      --panel: #131a2a;
      --panel-2: #182236;
      --border: #24314a;
      --text: #e6edf7;
      --muted: #8b9bb8;
      --up: #ef5350;
      --up-bg: rgba(239, 83, 80, 0.14);
      --down: #26a69a;
      --down-bg: rgba(38, 166, 154, 0.14);
      --amber: #f59e0b;
      --amber-bg: rgba(245, 158, 11, 0.15);
      --blue: #3b82f6;
      --blue-bg: rgba(59, 130, 246, 0.15);
      --purple: #a855f7;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
      padding: 18px 22px 56px;
    }
    .container { max-width: 1560px; margin: 0 auto; }

    /* Header */
    .header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
      margin-bottom: 16px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }
    .header-left h1 { font-size: 22px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
    .header-left .sub { color: var(--muted); font-size: 13px; margin-top: 3px; }
    .header-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .regime-pill {
      display: inline-flex;
      align-items: center;
      padding: 6px 14px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--panel-2);
    }
    .regime-bullish { color: var(--up); border-color: rgba(239,83,80,.45); background: var(--up-bg); }
    .regime-bearish { color: var(--down); border-color: rgba(38,166,154,.45); background: var(--down-bg); }
    .regime-warning { color: var(--amber); border-color: rgba(245,158,11,.5); background: var(--amber-bg); }
    .regime-cool { color: #60a5fa; border-color: rgba(96,165,250,.45); background: var(--blue-bg); }
    .regime-neutral { color: #cbd5e1; }

    /* Universe Switcher */
    .universe-bar {
      display: inline-flex;
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 3px;
      gap: 3px;
    }
    .u-btn {
      border: none;
      background: transparent;
      color: var(--muted);
      padding: 6px 13px;
      border-radius: 7px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    .u-btn.active { background: var(--blue); color: #fff; }

    /* KPI Strip */
    .grid-kpi {
      display: grid;
      grid-template-columns: 1.25fr 1fr 1fr 1fr 1fr 1fr;
      gap: 11px;
      margin-bottom: 16px;
    }
    @media (max-width: 1360px) { .grid-kpi { grid-template-columns: repeat(3, 1fr); } }
    @media (max-width: 780px) { .grid-kpi { grid-template-columns: repeat(2, 1fr); } }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 13px 15px;
    }
    .kpi-card {
      cursor: pointer;
      transition: border-color 0.15s, transform 0.15s, background 0.15s;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .kpi-card:hover { border-color: var(--blue); background: #162035; transform: translateY(-1px); }
    .kpi-qual-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      margin-top: 6px;
      flex-wrap: wrap;
    }
    .kpi-pill {
      font-size: 11px;
      font-weight: 600;
      padding: 1px 7px;
      border-radius: 99px;
      border: 1px solid var(--border);
      background: var(--panel-2);
    }
    .kpi-pill.bullish { color: var(--up); border-color: rgba(239,83,80,.4); background: var(--up-bg); }
    .kpi-pill.bearish { color: var(--down); border-color: rgba(38,166,154,.4); background: var(--down-bg); }
    .kpi-pill.warning { color: var(--amber); border-color: rgba(245,158,11,.45); background: var(--amber-bg); }
    .kpi-pill.cool { color: #60a5fa; border-color: rgba(96,165,250,.45); background: var(--blue-bg); }
    .kpi-pill.neutral { color: #cbd5e1; }
    .kpi-pos-txt { font-size: 11px; color: var(--muted); }
    .spark-wrap { margin-top: 7px; height: 28px; width: 100%; }
    .spark-wrap svg { width: 100%; height: 100%; display: block; overflow: visible; }

    /* KPI History Modal */
    #kpiHistoryChart { width: 100%; height: 310px; }
    .pos-range-box {
      margin-top: 12px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 14px;
    }
    .pos-bar-track {
      position: relative;
      height: 8px;
      border-radius: 99px;
      background: linear-gradient(90deg, #38bdf8, #26a69a, #94a3b8, #f59e0b, #ef5350);
      margin: 10px 0 8px;
    }
    .pos-bar-marker {
      position: absolute;
      top: -4px;
      width: 16px;
      height: 16px;
      border-radius: 50%;
      background: #fff;
      border: 3px solid #0b0f19;
      transform: translateX(-50%);
      box-shadow: 0 0 8px rgba(255,255,255,0.6);
    }
    .pos-stats-row {
      display: flex;
      justify-content: space-between;
      font-size: 12px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }
    .zone-box {
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px solid var(--border);
    }
    .zone-title { font-size: 12px; font-weight: 700; color: #93c5fd; margin-bottom: 6px; }
    .zone-table { width: 100%; border-collapse: collapse; font-size: 11.8px; }
    .zone-table th, .zone-table td { padding: 5px 8px; text-align: left; border-bottom: 1px solid #1c273d; white-space: normal; }
    .zone-table th { color: var(--muted); font-size: 11px; background: transparent; position: static; cursor: default; }
    .zone-row-cur { background: rgba(59, 130, 246, 0.16); }
    .zone-row-cur td:first-child { border-left: 3px solid #60a5fa; font-weight: 700; color: #fff; }
    .zone-cur-tag {
      display: inline-block;
      margin-left: 5px;
      padding: 0 5px;
      border-radius: 4px;
      background: #3b82f6;
      color: #fff;
      font-size: 10px;
      font-weight: 700;
    }
    .help-pill {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 9px;
      border-radius: 99px;
      font-size: 11.5px;
      font-weight: 600;
      color: #93c5fd;
      background: rgba(59, 130, 246, 0.12);
      border: 1px solid rgba(59, 130, 246, 0.35);
      cursor: pointer;
      transition: all 0.15s;
    }
    .help-pill:hover { background: rgba(59, 130, 246, 0.25); color: #fff; }

    /* Layer 1: Unified Market Decision Cockpit */
    .cockpit-card {
      background: linear-gradient(180deg, #131c30 0%, #101727 100%);
      border: 1px solid #2b3d60;
      border-radius: 14px;
      padding: 16px 18px;
      margin-bottom: 18px;
    }
    .cockpit-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      padding-bottom: 12px;
      margin-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }
    .cockpit-headline { font-size: 15px; font-weight: 700; color: #f1f5f9; flex: 1; min-width: 260px; }
    .cockpit-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 12px;
    }
    @media (max-width: 1280px) { .cockpit-grid { grid-template-columns: repeat(2, 1fr); } }
    @media (max-width: 720px) { .cockpit-grid { grid-template-columns: 1fr; } }
    .cockpit-cell {
      background: rgba(15, 23, 42, 0.72);
      border: 1px solid #22314e;
      border-radius: 10px;
      padding: 12px 13px;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .cockpit-cell-title {
      font-size: 11.5px;
      font-weight: 700;
      color: #93c5fd;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .cockpit-big { font-size: 20px; font-weight: 800; color: #fff; line-height: 1.25; }
    .cockpit-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      padding: 5px 8px;
      border-radius: 7px;
      background: rgba(24, 34, 54, 0.75);
    }
    .cockpit-row.clickable { cursor: pointer; border: 1px solid transparent; transition: border-color 0.15s, background 0.15s; }
    .cockpit-row.clickable:hover { border-color: var(--blue); background: #1c2a44; }
    .cockpit-note { font-size: 11px; color: var(--muted); line-height: 1.45; }

    /* Second Screen: 5-Tab Support Area */
    .support-bar {
      margin: 26px 0 14px;
      padding-top: 16px;
      border-top: 1px dashed #2d3e5e;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
    }
    .support-tabs {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 4px;
    }
    .stab-btn {
      border: none;
      background: transparent;
      color: var(--muted);
      padding: 7px 14px;
      border-radius: 7px;
      font-size: 12.8px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s;
    }
    .stab-btn:hover { color: var(--text); background: var(--panel-2); }
    .stab-btn.active { background: var(--blue); color: #fff; }
    .stab-pane { display: none; }
    .stab-pane.active { display: block; }
    .badge-row { display: flex; flex-wrap: wrap; gap: 4px; margin-bottom: 4px; }
    .mini-badge {
      font-size: 10.5px;
      font-weight: 600;
      padding: 1px 6px;
      border-radius: 4px;
      background: rgba(59, 130, 246, 0.16);
      color: #93c5fd;
    }
    .card-title {
      font-size: 11.5px;
      color: var(--muted);
      margin-bottom: 5px;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .kpi-val { font-size: 23px; font-weight: 700; font-variant-numeric: tabular-nums; }
    .kpi-sub { font-size: 11.5px; color: var(--muted); margin-top: 5px; }
    .up { color: var(--up); }
    .down { color: var(--down); }
    .amber { color: var(--amber); }

    .bar-track { height: 6px; border-radius: 99px; background: var(--panel-2); overflow: hidden; margin-top: 7px; display: flex; }
    .bar-up { background: var(--up); height: 100%; }
    .bar-down { background: var(--down); height: 100%; }

    /* Section Head */
    .sec-head {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin: 22px 0 10px;
    }
    .sec-head h2 { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
    .sec-head .hint { font-size: 12px; color: var(--muted); }

    /* Market Signals */
    .mkt-signals { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 12px; margin-bottom: 16px; }
    .sig-banner {
      background: var(--panel);
      border: 1px solid var(--border);
      border-left: 4px solid var(--blue);
      border-radius: 10px;
      padding: 12px 15px;
    }
    .sig-banner.up_inflection, .sig-banner.up_confirm { border-left-color: var(--up); }
    .sig-banner.down_warning { border-left-color: var(--amber); }
    .sig-banner.down_inflection { border-left-color: var(--down); }
    .sig-banner .badge { font-size: 12px; font-weight: 700; margin-bottom: 4px; }
    .sig-banner .title { font-size: 15px; font-weight: 700; margin-bottom: 4px; }
    .sig-banner .desc { font-size: 12.5px; color: #b8c6de; }

    .grid-2-uneven { display: grid; grid-template-columns: 1.65fr 1fr; gap: 14px; margin-bottom: 16px; }
    .grid-2-even { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-bottom: 16px; }
    @media (max-width: 1100px) { .grid-2-uneven, .grid-2-even { grid-template-columns: 1fr; } }

    /* Top-Tier Hotspot Cards */
    .toptier-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 11px;
      margin-bottom: 18px;
    }
    @media (max-width: 1280px) { .toptier-grid { grid-template-columns: repeat(2, 1fr); } }
    @media (max-width: 720px) { .toptier-grid { grid-template-columns: 1fr; } }
    .tt-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 14px;
      cursor: pointer;
      transition: border-color 0.15s, transform 0.15s, background 0.15s;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }
    .tt-card:hover { border-color: var(--blue); background: #162035; transform: translateY(-1px); }
    .tt-top { display: flex; justify-content: space-between; align-items: center; gap: 6px; }
    .tt-name { font-size: 16px; font-weight: 700; display: flex; align-items: center; gap: 6px; }
    .tt-rank { font-size: 11.5px; color: var(--muted); font-weight: 600; }
    .tt-heat-row { display: flex; align-items: center; gap: 8px; }
    .tt-heat-bar { flex: 1; height: 6px; border-radius: 99px; background: var(--panel-2); overflow: hidden; }
    .tt-heat-fill { height: 100%; border-radius: 99px; background: linear-gradient(90deg, #3b82f6, #f59e0b, #ef5350); }
    .tt-heat-num { font-size: 13px; font-weight: 700; color: #f87171; font-variant-numeric: tabular-nums; min-width: 48px; text-align: right; }
    .tt-dur-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 11.5px;
      color: #cbd5e1;
      background: var(--panel-2);
      padding: 5px 8px;
      border-radius: 7px;
    }
    .tt-metrics { display: flex; justify-content: space-between; font-size: 11.5px; color: var(--muted); font-variant-numeric: tabular-nums; }
    .tt-leader {
      font-size: 11.8px;
      padding-top: 6px;
      border-top: 1px dashed #22304a;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
    }

    /* 4-Column Sector Radar */
    .grid-radar { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }
    @media (max-width: 1280px) { .grid-radar { grid-template-columns: repeat(2, 1fr); } }
    @media (max-width: 720px) { .grid-radar { grid-template-columns: 1fr; } }
    .radar-col {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 13px;
      display: flex;
      flex-direction: column;
      max-height: 460px;
    }
    .radar-col-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-bottom: 8px;
      margin-bottom: 8px;
      border-bottom: 1px solid var(--border);
    }
    .radar-col-head h3 { font-size: 13.5px; font-weight: 700; }
    .radar-count { font-size: 11px; padding: 2px 8px; border-radius: 99px; background: var(--panel-2); color: var(--muted); }
    .radar-list { overflow-y: auto; display: flex; flex-direction: column; gap: 8px; padding-right: 2px; }
    .radar-item {
      background: var(--panel-2);
      border: 1px solid transparent;
      border-radius: 8px;
      padding: 9px 10px;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .radar-item:hover { border-color: var(--blue); background: #1d2a42; }
    .radar-item-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
    .radar-sec { font-size: 14px; font-weight: 700; }
    .radar-metrics { font-size: 11.5px; font-variant-numeric: tabular-nums; display: flex; gap: 7px; }
    .radar-reason { font-size: 11.5px; color: #a9b9d4; line-height: 1.45; }
    .empty-msg { font-size: 12px; color: var(--muted); padding: 18px 6px; text-align: center; }

    /* Buttons */
    .btn-group { display: flex; flex-wrap: wrap; gap: 6px; }
    .btn {
      background: var(--panel-2);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 5px 11px;
      border-radius: 7px;
      font-size: 12px;
      cursor: pointer;
      transition: all 0.15s;
    }
    .btn:hover { color: var(--text); border-color: #3d5278; }
    .btn.active { background: var(--blue); color: #fff; border-color: var(--blue); font-weight: 600; }

    /* Charts */
    .chart-box { background: var(--panel); border: 1px solid var(--border); border-radius: 12px; padding: 12px; margin-bottom: 16px; }
    #heatmapChart { width: 100%; height: 500px; }
    #rrgChart { width: 100%; height: 500px; }
    #historyChart { width: 100%; height: 340px; }
    #macroChart { width: 100%; height: 340px; }

    /* Tables */
    table { width: 100%; border-collapse: collapse; font-size: 12.2px; font-variant-numeric: tabular-nums; }
    th, td { padding: 7px 9px; text-align: right; border-bottom: 1px solid #1c273d; white-space: nowrap; }
    th:first-child, td:first-child { text-align: left; }
    th {
      color: var(--muted);
      font-weight: 600;
      font-size: 11.8px;
      cursor: pointer;
      user-select: none;
      position: sticky;
      top: 0;
      background: var(--panel);
    }
    th:hover { color: var(--text); }
    tbody tr:hover { background: rgba(59, 130, 246, 0.08); }
    .table-wrap { overflow-x: auto; max-height: 500px; overflow-y: auto; }
    .tag { display: inline-block; padding: 1px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; margin-right: 3px; }
    .tag-Leading { background: rgba(239,83,80,.18); color: #f87171; }
    .tag-Improving { background: rgba(59,130,246,.2); color: #60a5fa; }
    .tag-Weakening { background: rgba(245,158,11,.2); color: #fbbf24; }
    .tag-Lagging { background: rgba(38,166,154,.18); color: #2dd4bf; }
    .tag-sig { background: rgba(168,85,247,.2); color: #d8b4fe; }
    .tag-hit { background: rgba(239,83,80,.18); color: #f87171; }
    .tag-miss { background: rgba(148,163,184,.18); color: #94a3b8; }

    .search-input {
      background: var(--panel-2);
      border: 1px solid var(--border);
      color: var(--text);
      padding: 6px 11px;
      border-radius: 7px;
      font-size: 12.5px;
      width: 210px;
      outline: none;
    }
    .search-input:focus { border-color: var(--blue); }

    .style-card { background: var(--panel-2); border-radius: 9px; padding: 10px 13px; margin-bottom: 9px; }
    .style-card:last-child { margin-bottom: 0; }
    .style-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px; }
    .style-bias { font-size: 11.5px; font-weight: 600; padding: 2px 8px; border-radius: 99px; background: rgba(59,130,246,.18); color: #93c5fd; }
    .style-nums { display: flex; gap: 14px; font-size: 12px; color: var(--muted); margin-top: 5px; }

    /* Drilldown Modal */
    .modal-backdrop {
      display: none;
      position: fixed;
      inset: 0;
      background: rgba(5, 8, 15, 0.78);
      z-index: 999;
      align-items: center;
      justify-content: center;
      padding: 20px;
    }
    .modal-backdrop.open { display: flex; }
    .modal-card {
      background: var(--panel);
      border: 1px solid #334155;
      border-radius: 14px;
      width: min(980px, 96vw);
      max-height: 90vh;
      overflow-y: auto;
      padding: 18px 20px;
    }
    .modal-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
    .modal-close {
      background: var(--panel-2);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 7px;
      padding: 5px 12px;
      cursor: pointer;
      font-size: 12.5px;
    }
    #modalPriceChart { width: 100%; height: 240px; }
    #modalRsChart { width: 100%; height: 210px; margin-top: 10px; }
    .modal-ev {
      margin-top: 12px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 11px 14px;
      font-size: 12px;
    }
    .modal-ev-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 8px;
      margin-top: 8px;
    }
    .modal-ev-item { background: rgba(11,15,25,0.55); border-radius: 7px; padding: 7px 10px; }
    .modal-ev-item .k { color: var(--muted); font-size: 11px; }
    .modal-ev-item .v { font-weight: 700; font-size: 13px; margin: 2px 0; }
    .modal-ev-item .f { color: #94a3b8; font-size: 11px; line-height: 1.4; }

    /* Expandable Analysis Report Cards */
    .report-headline {
      background: linear-gradient(90deg, rgba(59,130,246,0.16), rgba(168,85,247,0.10));
      border: 1px solid rgba(59,130,246,0.35);
      border-radius: 11px;
      padding: 12px 16px;
      font-size: 14.5px;
      font-weight: 600;
      margin-bottom: 12px;
      color: #f1f5f9;
    }
    .report-grid {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 12px;
      margin-bottom: 18px;
    }
    @media (max-width: 1080px) { .report-grid { grid-template-columns: 1fr; } }
    .report-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      transition: border-color 0.15s;
    }
    .report-card:hover { border-color: #3b82f6; }
    .report-card.open { border-color: #3b82f6; }
    .report-head {
      padding: 14px 16px;
      cursor: pointer;
      user-select: none;
    }
    .report-meta {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
    }
    .report-cat { font-size: 11.5px; color: #60a5fa; font-weight: 700; letter-spacing: 0.3px; }
    .report-title { font-size: 15px; font-weight: 700; margin-bottom: 6px; line-height: 1.4; }
    .report-summary { font-size: 13px; color: #cbd5e1; line-height: 1.65; }
    .report-foot {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 10px;
      padding-top: 8px;
      border-top: 1px dashed #22304a;
    }
    .report-toggle {
      font-size: 12px;
      color: #60a5fa;
      font-weight: 600;
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .sec-chip {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 11.5px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      color: #e2e8f0;
      margin-right: 5px;
      cursor: pointer;
    }
    .sec-chip:hover { border-color: var(--blue); color: #93c5fd; }
    .report-drawer {
      display: none;
      background: #0f1625;
      border-top: 1px solid var(--border);
      padding: 14px 16px;
    }
    .report-card.open .report-drawer { display: block; }
    .drawer-sub { font-size: 12px; font-weight: 700; color: #93c5fd; margin: 10px 0 6px; }
    .drawer-sub:first-child { margin-top: 0; }
    .ev-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-bottom: 8px; }
    .ev-table td, .ev-table th {
      padding: 6px 8px;
      text-align: left;
      border-bottom: 1px solid #1c273d;
      white-space: normal;
    }
    .ev-table th { color: var(--muted); font-size: 11px; background: transparent; position: static; cursor: default; }
    .meth-item {
      background: rgba(24, 34, 54, 0.7);
      border-left: 3px solid var(--blue);
      border-radius: 6px;
      padding: 7px 10px;
      margin-bottom: 6px;
      font-size: 11.8px;
    }
    .meth-item .m-name { font-weight: 700; color: #e2e8f0; margin-bottom: 2px; }
    .meth-item .m-formula { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #93c5fd; font-size: 11.2px; }
    .meth-item .m-th { color: var(--muted); font-size: 11.2px; margin-top: 2px; }
    .bt-callout {
      margin-top: 8px;
      padding: 8px 11px;
      border-radius: 7px;
      background: rgba(245, 158, 11, 0.10);
      border: 1px solid rgba(245, 158, 11, 0.30);
      color: #fde68a;
      font-size: 11.8px;
      line-height: 1.5;
    }

    /* Top-Trader Behavioral ('盘感量化') Section */
    .feel-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .feel-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--border);
    }
    .feel-head h3 { font-size: 14.5px; font-weight: 700; display: flex; align-items: center; gap: 7px; }
    .feel-summary {
      font-size: 12.6px;
      color: #cbd5e1;
      line-height: 1.6;
      background: rgba(24, 34, 54, 0.6);
      border-left: 3px solid var(--blue);
      border-radius: 7px;
      padding: 8px 11px;
    }
    .dd-pill-row { display: flex; flex-wrap: wrap; gap: 6px; }
    .dd-pill {
      font-size: 11.2px;
      padding: 2px 8px;
      border-radius: 6px;
      background: var(--panel-2);
      border: 1px solid var(--border);
      color: #cbd5e1;
      font-variant-numeric: tabular-nums;
    }
    .dd-strip {
      display: grid;
      grid-auto-flow: column;
      grid-auto-columns: 1fr;
      gap: 3px;
      margin: 6px 0 4px;
    }
    .dd-cell {
      border-radius: 4px;
      padding: 2px 3px;
      font-size: 10.5px;
      text-align: center;
      font-variant-numeric: tabular-nums;
      border: 1px solid rgba(255,255,255,0.05);
    }
    .feel-list {
      max-height: 365px;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding-right: 2px;
    }
    .feel-item {
      background: var(--panel-2);
      border: 1px solid transparent;
      border-radius: 8px;
      padding: 9px 11px;
      cursor: pointer;
      transition: border-color 0.15s, background 0.15s;
    }
    .feel-item:hover { border-color: var(--blue); background: #1d2a42; }
    .thermo-hero {
      display: grid;
      grid-template-columns: 112px 1fr;
      gap: 12px;
      align-items: center;
      background: var(--panel-2);
      border-radius: 10px;
      padding: 10px 12px;
    }
    @media (max-width: 640px) { .thermo-hero { grid-template-columns: 1fr; } }
    .thermo-stats {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 7px;
    }
    @media (max-width: 680px) { .thermo-stats { grid-template-columns: repeat(2, 1fr); } }
    .thermo-stat-box {
      background: var(--panel-2);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 7px 9px;
      text-align: center;
    }
    .thermo-stat-box .k { font-size: 11px; color: var(--muted); }
    .thermo-stat-box .v { font-size: 15px; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
    #brkGauge { width: 110px; height: 88px; margin: 0 auto; }
    #brkHistChart { width: 100%; height: 225px; }
    #vpScatterChart { width: 100%; height: 410px; }
    .formula-toggle-btn {
      align-self: flex-start;
      background: rgba(59, 130, 246, 0.12);
      color: #93c5fd;
      border: 1px solid rgba(59, 130, 246, 0.35);
      border-radius: 7px;
      padding: 4px 10px;
      font-size: 11.8px;
      font-weight: 600;
      cursor: pointer;
    }
    .formula-toggle-btn:hover { background: rgba(59, 130, 246, 0.22); }
    .inline-drawer {
      display: none;
      background: #0f1625;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 11.8px;
    }
    .inline-drawer.open { display: block; }
    .vp-dual-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }
    @media (max-width: 780px) { .vp-dual-grid { grid-template-columns: 1fr; } }
    .wick-bar {
      height: 5px;
      border-radius: 99px;
      background: #0b0f19;
      overflow: hidden;
      margin-top: 4px;
    }
    .wick-bar-fill { height: 100%; background: linear-gradient(90deg, #f59e0b, #ef5350); }
    .footer-note { margin-top: 28px; font-size: 12px; color: var(--muted); text-align: center; }
  </style>
</head>
<body>
<div class="container">
  <!-- Header -->
  <div class="header">
    <div class="header-left">
      <h1>A股中长线板块轮动与拐点雷达 <span style="font-size:12px;padding:2px 8px;border-radius:6px;background:var(--blue-bg);color:#93c5fd;">v2 量化验证版</span></h1>
      <div class="sub" id="headerSub">--</div>
    </div>
    <div class="header-right">
      <div class="universe-bar" id="universeBar">
        <button class="u-btn active" data-u="ths">同花顺 90 细分行业</button>
        <button class="u-btn" data-u="sw">申万一级 31 行业（含估值）</button>
      </div>
      <div id="regimeBadge" class="regime-pill"></div>
    </div>
  </div>

  <!-- ==================== SCREEN 1: 3-MINUTE DECISION COCKPIT ==================== -->
  <!-- Layer 1: Unified Overall Market Decision Cockpit -->
  <div class="cockpit-card" id="marketCockpit"></div>

  <!-- Optional Expandable Deep Narrative & Market Signals Drawer (collapsed by default) -->
  <div style="margin-bottom:16px;">
    <button class="formula-toggle-btn" style="width:100%;text-align:left;padding:9px 14px;font-size:12.5px;" onclick="toggleInlineDrawer('deepNarrativeDrawer', this)">
      📖 展开完整 6 维文字研判、大盘拐点信号与公式溯源（平时看上方驾驶舱即可，需细读理由时点开） ▾
    </button>
    <div id="deepNarrativeDrawer" class="inline-drawer" style="padding-top:12px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;">
        <span style="font-size:13px;font-weight:700;color:#93c5fd;">🧠 6 维深度研判与大盘周期诊断</span>
        <button class="btn" id="toggleAllReportBtn" onclick="toggleAllReportCards()">全部展开溯源</button>
      </div>
      <div id="reportHeadline" class="report-headline"></div>
      <div id="reportGrid" class="report-grid"></div>
      <div class="mkt-signals" id="marketSignals"></div>
    </div>
  </div>

  <!-- Layer 2A: Top-Tier Hotspot Sectors -->
  <div class="sec-head" style="margin-top:8px;">
    <h2 id="topTierTitle">🏆 第二层①：Top-Tier 热点主线榜 <button class="help-pill" onclick="openGuideModal('toptier')">? 定义与算分标尺</button></h2>
    <span class="hint">热度 × 持续天数/生命周期 × 板块龙头（点击任意卡片看 90 日走势与公式）</span>
  </div>
  <div id="topTierGrid" class="toptier-grid"></div>

  <!-- Layer 2B: Unified 4-Column Sector Signal Board (Deduplicated: Inflection + Resilience + VP Divergence) -->
  <div class="sec-head">
    <h2 id="radarTitle">🎯 第二层②：统一四类板块异动板（启动 · 主升 · 见顶预警 · 破位规避）</h2>
    <span class="hint">已合并拐点雷达、大跌潜龙与量价背离，多信号共振自动置顶叠加徽章（点击看 90 日走势）</span>
  </div>
  <div class="grid-radar">
    <div class="radar-col">
      <div class="radar-col-head"><h3 style="color:#60a5fa;">🌱 启动 / 潜伏（底启·抗跌·锁仓）</h3><span class="radar-count" id="cntBottom">0</span></div>
      <div class="radar-list" id="listBottom"></div>
    </div>
    <div class="radar-col">
      <div class="radar-col-head"><h3 style="color:#f87171;">🚀 主升 / 领涨主线</h3><span class="radar-count" id="cntAccel">0</span></div>
      <div class="radar-list" id="listAccel"></div>
    </div>
    <div class="radar-col">
      <div class="radar-col-head"><h3 style="color:#fbbf24;">⚠️ 见顶 / 滞涨预警</h3><span class="radar-count" id="cntCrowd">0</span></div>
      <div class="radar-list" id="listCrowd"></div>
    </div>
    <div class="radar-col">
      <div class="radar-col-head"><h3 style="color:#2dd4bf;">📉 破位 / 补跌规避</h3><span class="radar-count" id="cntBreak">0</span></div>
      <div class="radar-list" id="listBreak"></div>
    </div>
  </div>

  <!-- ==================== SCREEN 2: 5-TAB DEEP SUPPORT AREA ==================== -->
  <div class="support-bar">
    <h2 style="font-size:16px;font-weight:700;">📊 深度数据与图表支撑区（按需切换）</h2>
    <div class="support-tabs" id="supportTabs">
      <button class="stab-btn active" data-tab="heatmap">🔥 多维热力图</button>
      <button class="stab-btn" data-tab="rrg">🔄 RRG 轮动图</button>
      <button class="stab-btn" data-tab="macro">📈 160日宏观 & 盘感雷达</button>
      <button class="stab-btn" data-tab="backtest">🔬 历史回测验证</button>
      <button class="stab-btn" data-tab="table">📋 行业 & 龙头明细表</button>
    </div>
  </div>

  <!-- TAB 1: Heatmap -->
  <div class="stab-pane active" id="pane-heatmap">
    <div class="sec-head" style="margin-top:4px;">
      <h2 id="heatmapTitle">🔥 细分行业多维热力图（面积 = 成交额）</h2>
      <div class="btn-group" id="heatmapMetricBtns">
        <button class="btn active" data-metric="ret_20d">20日涨跌</button>
        <button class="btn" data-metric="ret_1d">当日涨跌</button>
        <button class="btn" data-metric="ret_5d">5日涨跌</button>
        <button class="btn" data-metric="ret_60d">60日涨跌</button>
        <button class="btn" data-metric="excess_20d">20日超额(RS)</button>
        <button class="btn" data-metric="down_day_excess">大跌抗跌超额</button>
        <button class="btn" data-metric="crowding_pct">拥挤度分位</button>
        <button class="btn" data-metric="rvol_5_20">5日放量比</button>
      </div>
    </div>
    <div class="chart-box"><div id="heatmapChart"></div></div>
  </div>

  <!-- TAB 2: RRG -->
  <div class="stab-pane" id="pane-rrg">
    <div class="sec-head" style="margin-top:4px;">
      <h2>🔄 行业相对轮动图（RRG 四象限 × 4周轨迹） <button class="help-pill" onclick="openGuideModal('rrg')">? 怎么看懂四象限</button></h2>
      <div class="btn-group" id="rrgFilterBtns">
        <button class="btn active" data-filter="signals">仅看异动/拐点板块</button>
        <button class="btn" data-filter="all">全部行业</button>
        <button class="btn" data-filter="Improving">改善象限</button>
        <button class="btn" data-filter="Leading">领涨象限</button>
        <button class="btn" data-filter="Weakening">转弱象限</button>
        <button class="btn" data-filter="Lagging">落后象限</button>
      </div>
    </div>
    <div class="chart-box"><div id="rrgChart"></div></div>
  </div>

  <!-- TAB 3: 160D Macro, KPI Cards, Indices & Full Behavioral Radar -->
  <div class="stab-pane" id="pane-macro">
    <div class="grid-kpi">
      <div class="card kpi-card" onclick="openKpiModal('heat')">
        <div style="display:flex;align-items:center;gap:8px;">
          <div id="heatGauge" style="width:92px;height:74px;flex-shrink:0;"></div>
          <div style="min-width:0;flex:1;">
            <div class="card-title"><span>市场情绪温度</span><span style="color:#60a5fa;">走势 ↗</span></div>
            <div class="kpi-val" id="kpiHeat">--</div>
            <div class="kpi-sub" id="kpiHeatSub">--</div>
          </div>
        </div>
        <div class="kpi-qual-row" id="kpiQualHeat"></div>
        <div class="spark-wrap" id="sparkHeat"></div>
      </div>
      <div class="card kpi-card" onclick="openKpiModal('amount')">
        <div>
          <div class="card-title"><span>全市场成交额</span><span id="kpiRvol" style="color:#60a5fa;"></span></div>
          <div class="kpi-val" id="kpiAmt">--</div>
          <div class="kpi-sub" id="kpiAmtSub">--</div>
        </div>
        <div class="kpi-qual-row" id="kpiQualAmount"></div>
        <div class="spark-wrap" id="sparkAmount"></div>
      </div>
      <div class="card kpi-card" onclick="openKpiModal('margin')">
        <div>
          <div class="card-title"><span>两融杠杆余额</span><span id="kpiGuar" style="color:#60a5fa;"></span></div>
          <div class="kpi-val" id="kpiMargin">--</div>
          <div class="kpi-sub" id="kpiMarginSub">--</div>
        </div>
        <div class="kpi-qual-row" id="kpiQualMargin"></div>
        <div class="spark-wrap" id="sparkMargin"></div>
      </div>
      <div class="card kpi-card" onclick="openKpiModal('hsgt')">
        <div>
          <div class="card-title"><span>跨境资金 (北向/南向)</span><span id="kpiNorthDate" style="color:#60a5fa;"></span></div>
          <div class="kpi-val" id="kpiHsgt">--</div>
          <div class="kpi-sub" id="kpiHsgtSub">--</div>
        </div>
        <div class="kpi-qual-row" id="kpiQualHsgt"></div>
        <div class="spark-wrap" id="sparkHsgt"></div>
      </div>
      <div class="card kpi-card" onclick="openKpiModal('breadth')">
        <div>
          <div class="card-title"><span>行业趋势宽度 (90行业)</span><span style="color:#60a5fa;">走势 ↗</span></div>
          <div class="kpi-val" id="kpiMa60">--</div>
          <div class="kpi-sub" id="kpiBreadthSub">--</div>
        </div>
        <div class="kpi-qual-row" id="kpiQualBreadth"></div>
        <div class="spark-wrap" id="sparkBreadth"></div>
      </div>
      <div class="card kpi-card" onclick="openKpiModal('adv')">
        <div>
          <div class="card-title"><span>今日个股涨跌家数</span><span style="color:#60a5fa;">走势 ↗</span></div>
          <div class="kpi-val" id="kpiAdv">--</div>
          <div class="bar-track"><div id="barUp" class="bar-up"></div><div id="barDown" class="bar-down"></div></div>
          <div class="kpi-sub" id="kpiAdvSub">--</div>
        </div>
        <div class="kpi-qual-row" id="kpiQualAdv"></div>
        <div class="spark-wrap" id="sparkAdv"></div>
      </div>
    </div>

    <div class="grid-2-even" style="margin-bottom:16px;">
      <div class="chart-box" style="margin-bottom:0;"><div id="historyChart"></div></div>
      <div class="chart-box" style="margin-bottom:0;"><div id="macroChart"></div></div>
    </div>

    <div class="grid-2-uneven">
      <div class="card">
        <div class="card-title"><span>主要宽基指数趋势</span><span>中长线核心锚点：MA60（季度线）</span></div>
        <div style="overflow-x:auto;">
          <table id="indicesTable">
            <thead>
              <tr><th>指数</th><th>收盘</th><th>当日</th><th>5日</th><th>20日</th><th>60日</th><th>距MA60</th><th>状态</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-title"><span>市场风格切换监控 & RRG象限分布</span><span id="quadSummaryTitle"></span></div>
        <div id="styleContainer"></div>
        <div id="quadBar" style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:10px;padding-top:10px;border-top:1px solid var(--border);font-size:12.5px;text-align:center;"></div>
      </div>
    </div>

    <div class="sec-head">
      <h2 id="feelSectionTitle">🦅 顶级交易员「盘感量化」行为雷达</h2>
      <span class="hint">大跌抗跌、真假突破温度计与量价异常背离的完整原始明细</span>
    </div>
    <div class="grid-2-even">
      <div class="feel-card">
        <div class="feel-head">
          <h3>🛡️ 大跌日逆势抗跌榜 <span id="ddrVerdictPill" class="kpi-pill neutral">--</span></h3>
          <div class="btn-group" id="ddrFilterBtns">
            <button class="btn active" data-mode="offensive">🌟 低位潜龙池</button>
            <button class="btn" data-mode="shields">🛡️ 高位/拥挤避险盾</button>
            <button class="btn" data-mode="all">全部抗跌榜</button>
          </div>
        </div>
        <div id="ddrDaysBar" class="dd-pill-row"></div>
        <div id="ddrSummary" class="feel-summary">--</div>
        <div id="ddrList" class="feel-list"></div>
        <button class="formula-toggle-btn" onclick="toggleInlineDrawer('ddrFormulaDrawer', this)">📐 展开分层公式、补跌预警与历史回测实证 ▾</button>
        <div id="ddrFormulaDrawer" class="inline-drawer"></div>
      </div>

      <div class="feel-card">
        <div class="feel-head">
          <h3>🌡️ 突破赚钱效应温度计（假突破率） <span id="brkZonePill" class="kpi-pill neutral">--</span> <button class="help-pill" onclick="openGuideModal('breakout')">? 含义与标尺</button></h3>
          <span id="brkWindowHint" style="font-size:11.5px;color:var(--muted);">--</span>
        </div>
        <div class="thermo-hero">
          <div id="brkGauge"></div>
          <div>
            <div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap;">
              <div style="font-size:22px;font-weight:700;" id="brkScoreVal">--</div>
              <div style="font-size:11.8px;color:var(--muted);" id="brkPosTxt">--</div>
            </div>
            <div class="pos-bar-track" style="margin:7px 0 6px;"><div id="brkPosMarker" class="pos-bar-marker" style="left:50%;"></div></div>
            <div class="pos-stats-row" id="brk1yRow"></div>
          </div>
        </div>
        <div class="thermo-stats" id="brkStatsGrid"></div>
        <div id="brkSummary" class="feel-summary">--</div>
        <div style="background:var(--panel-2);border-radius:9px;padding:8px 8px 4px;">
          <div style="font-size:11.5px;color:var(--muted);padding:0 6px 2px;">近 160 交易日「突破赚钱温度 vs 假突破率」历史演变</div>
          <div id="brkHistChart"></div>
        </div>
        <button class="formula-toggle-btn" onclick="toggleInlineDrawer('brkCasesDrawer', this)">📋 展开近期放量突破逐笔验证明细 & 零未来函数公式 ▾</button>
        <div id="brkCasesDrawer" class="inline-drawer"></div>
      </div>
    </div>

    <div class="grid-2-even" style="margin-bottom:16px;">
      <div class="feel-card">
        <div class="feel-head">
          <h3>⚖️ 量价异常背离雷达（放量滞涨 & 缩量抗跌） <span id="vpVerdictPill" class="kpi-pill neutral">--</span> <button class="help-pill" onclick="openGuideModal('vp')">? 怎么看懂</button></h3>
          <span style="font-size:11.5px;color:var(--muted);">威科夫努力与结果法则</span>
        </div>
        <div id="vpSummary" class="feel-summary">--</div>
        <div class="vp-dual-grid">
          <div>
            <div style="font-size:12.5px;font-weight:700;color:#f87171;margin-bottom:6px;display:flex;justify-content:space-between;">
              <span>🔴 高位/脉冲「放量滞涨」预警</span>
              <span class="radar-count" id="cntVpStall">0</span>
            </div>
            <div id="vpStallList" class="feel-list" style="max-height:290px;"></div>
          </div>
          <div>
            <div style="font-size:12.5px;font-weight:700;color:#2dd4bf;margin-bottom:6px;display:flex;justify-content:space-between;">
              <span>🟢 低位「缩量抗跌」惜售观察</span>
              <span class="radar-count" id="cntVpStab">0</span>
            </div>
            <div id="vpStabList" class="feel-list" style="max-height:290px;"></div>
          </div>
        </div>
        <button class="formula-toggle-btn" onclick="toggleInlineDrawer('vpFormulaDrawer', this)">📐 展开威科夫量价背离量化公式与历史回测 ▾</button>
        <div id="vpFormulaDrawer" class="inline-drawer"></div>
      </div>

      <div class="feel-card">
        <div class="feel-head">
          <h3>🧭 全行业量价「努力 × 结果」四象限图</h3>
          <span style="font-size:11.5px;color:var(--muted);">横轴：量能强度 RVOL · 纵轴：5日涨跌%（点击气泡看90日量价曲线）</span>
        </div>
        <div id="vpScatterChart"></div>
      </div>
    </div>
  </div>

  <!-- TAB 4: Backtest -->
  <div class="stab-pane" id="pane-backtest">
    <div class="sec-head" style="margin-top:4px;">
      <h2>🔬 拐点规则历史回测与优化验证（无未来函数滚动回放） <button class="help-pill" onclick="openGuideModal('backtest')">? 超额与胜率含义</button></h2>
      <span class="hint" id="btWindowHint">--</span>
    </div>
    <div class="grid-2-even">
      <div class="card">
        <div class="card-title"><span>板块级 4 类拐点：原始规则 v1 vs 优化规则 v2 回测对比</span><span>超额收益 = 板块收益 - 中证全指</span></div>
        <div style="overflow-x:auto;">
          <table id="btSectorTable">
            <thead>
              <tr>
                <th>信号类别</th><th>版本</th><th>样本数</th>
                <th>5D超额</th><th>20D绝对</th><th>20D超额</th><th>20D方向胜率</th><th>60D超额</th><th>60D胜率</th>
              </tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
      <div class="card">
        <div class="card-title"><span>市场级拐点历史回测统计 & 近期已验证 v2 板块案例</span><span>20日真实结果</span></div>
        <div id="btMarketSummary" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;"></div>
        <div class="table-wrap" style="max-height:240px;">
          <table id="btCasesTable">
            <thead>
              <tr><th>触发日期</th><th>行业</th><th>信号</th><th>20D绝对</th><th>20D超额</th><th>验证</th></tr>
            </thead>
            <tbody></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <!-- TAB 5: Full Sector & Leader Tables -->
  <div class="stab-pane" id="pane-table">
    <div class="sec-head" style="margin-top:4px;">
      <h2>⚡ 重点板块 × 个股龙头趋势共振</h2>
      <span class="hint">校验拐点/强势板块的领涨股是否同步突破 MA20/MA60，区分“板股共振”与“龙头独舞”</span>
    </div>
    <div class="card" style="margin-bottom:16px;">
      <div class="table-wrap" style="max-height:330px;">
        <table id="leaderTable">
          <thead>
            <tr>
              <th>所属板块</th><th>来源标签</th><th>板块20日</th><th>内部涨比</th><th>领涨龙头</th>
              <th>龙头当日</th><th>龙头5日</th><th>龙头20日</th><th>龙头距MA20</th><th>龙头距MA60</th><th>相对板块超额</th><th>共振判定</th>
            </tr>
          </thead>
          <tbody></tbody>
        </table>
      </div>
    </div>

    <div class="sec-head">
      <h2 id="tableTitle">📋 全部行业量化明细表</h2>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <input type="text" id="secSearch" class="search-input" placeholder="搜索行业或领涨股..." />
        <div class="btn-group" id="tableQuadBtns">
          <button class="btn active" data-q="ALL">全部</button>
          <button class="btn" data-q="Improving">改善</button>
          <button class="btn" data-q="Leading">领涨</button>
          <button class="btn" data-q="Weakening">转弱</button>
          <button class="btn" data-q="Lagging">落后</button>
        </div>
      </div>
    </div>
    <div class="card">
      <div class="table-wrap">
        <table id="sectorTable">
          <thead><tr id="sectorTableHead"></tr></thead>
          <tbody></tbody>
        </table>
      </div>
    </div>
  </div>

  <div class="footer-note">
    生成时间：__GENERATED_AT__ · 数据仅供量化复盘与周期观察参考，不构成投资建议
  </div>
</div>

<!-- Metric Guide / Explainer Modal -->
<div class="modal-backdrop" id="guideModal" onclick="if(event.target===this) closeGuideModal()">
  <div class="modal-card" style="width:min(760px, 95vw);">
    <div class="modal-head">
      <div>
        <h3 id="guideModalTitle" style="font-size:17px;">--</h3>
        <div id="guideModalSub" style="font-size:12px;color:var(--muted);margin-top:2px;">--</div>
      </div>
      <button class="modal-close" onclick="closeGuideModal()">关闭 ✕</button>
    </div>
    <div id="guideModalBody"></div>
  </div>
</div>

<!-- KPI 160D History Drilldown Modal -->
<div class="modal-backdrop" id="kpiModal" onclick="if(event.target===this) closeKpiModal()">
  <div class="modal-card">
    <div class="modal-head">
      <div>
        <h3 id="kpiModalTitle" style="font-size:17px;">--</h3>
        <div id="kpiModalSub" style="font-size:12px;color:var(--muted);margin-top:3px;">--</div>
      </div>
      <button class="modal-close" onclick="closeKpiModal()">关闭 ✕</button>
    </div>
    <div id="kpiHistoryChart"></div>
    <div id="kpiModalMeta" class="pos-range-box"></div>
  </div>
</div>

<!-- Sector 90D History Drilldown Modal -->
<div class="modal-backdrop" id="sectorModal" onclick="if(event.target===this) closeModal()">
  <div class="modal-card">
    <div class="modal-head">
      <div>
        <h3 id="modalTitle" style="font-size:17px;">--</h3>
        <div id="modalSub" style="font-size:12px;color:var(--muted);margin-top:2px;">--</div>
      </div>
      <button class="modal-close" onclick="closeModal()">关闭 ✕</button>
    </div>
    <div id="modalPriceChart"></div>
    <div id="modalRsChart"></div>
    <div id="modalEvidence" class="modal-ev"></div>
  </div>
</div>

<script>
const DATA = __DATA_JSON__;
let UNIVERSE = "ths"; // "ths" | "sw"

const fmtPct = (v, plus = true) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "--";
  const sign = plus && v > 0 ? "+" : "";
  return `${sign}${v.toFixed(2)}%`;
};
const clsNum = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");

const SIG_CN_MAP = {
  bottom_breakout: "🌱 底部启动",
  trend_acceleration: "🚀 趋势加速",
  crowding_warning: "⚠️ 拥挤预警",
  trend_breakdown: "📉 破位转弱",
};

function getUniverseData() {
  if (UNIVERSE === "sw" && DATA.sw_sectors && DATA.sw_sectors.length) {
    return {
      label: `申万一级 ${DATA.sw_sector_count} 行业（最新日线 ${DATA.sw_latest_date || "--"}）`,
      sectors: DATA.sw_sectors,
      signals: DATA.sw_signals,
      unifiedBoard: DATA.sw_unified_sector_board || {},
      histories: DATA.sw_histories,
      quads: DATA.sw_quadrant_counts,
      feel: DATA.sw_trader_feel || { available: false },
      topTier: DATA.sw_top_tier_hotspots || [],
      isSw: true,
    };
  }
  return {
    label: `同花顺 ${DATA.sector_count} 细分行业`,
    sectors: DATA.sectors,
    signals: DATA.sector_signals,
    unifiedBoard: DATA.unified_sector_board || {},
    histories: DATA.sector_histories,
    quads: DATA.quadrant_counts,
    feel: DATA.trader_feel || { available: false },
    topTier: DATA.top_tier_hotspots || [],
    isSw: false,
  };
}

// 1. Header & Static Market KPIs
const m = DATA.market;
const mac = m.macro || {};
document.getElementById("headerSub").textContent =
  `交易日：${DATA.trade_date} · 同花顺 ${DATA.sector_count} 细分行业 + 申万 ${DATA.sw_sector_count} 一级行业 · 基准：中证全指`;

const regEl = document.getElementById("regimeBadge");
regEl.textContent = `市场状态：${m.regime_tag}`;
regEl.classList.add(`regime-${m.regime_level}`);

document.getElementById("kpiHeat").textContent = `${m.heat_score} 分`;
document.getElementById("kpiHeatSub").innerHTML =
  `<b>${m.heat_zone}</b> · 5日 <span class="${clsNum(m.heat_delta_5d)}">${m.heat_delta_5d >= 0 ? "+" : ""}${m.heat_delta_5d}</span>`;

document.getElementById("kpiAmt").textContent = `${(m.amount_yi / 10000).toFixed(2)} 万亿`;
document.getElementById("kpiRvol").textContent = `RVOL ${m.rvol_20}x`;
document.getElementById("kpiAmtSub").textContent = `近1年 ${m.amount_pct_252}% 分位`;

// Margin KPI
if (mac.fin_balance !== undefined && mac.fin_balance !== null) {
  document.getElementById("kpiMargin").textContent = `${(mac.fin_balance / 10000).toFixed(2)} 万亿`;
  document.getElementById("kpiGuar").textContent = `担保 ${mac.avg_guarantee_ratio}%`;
  const chg5 = mac.fin_balance_chg_5d;
  document.getElementById("kpiMarginSub").innerHTML =
    `5日 <span class="${clsNum(chg5)}">${chg5 >= 0 ? "+" : ""}${chg5}亿</span> · 买占比 ${mac.fin_buy_ratio ?? "--"}%`;
} else {
  document.getElementById("kpiMargin").textContent = "--";
  document.getElementById("kpiMarginSub").textContent = "暂无两融数据";
}

// HSGT KPI
if (mac.north_adv_ratio !== undefined && mac.north_adv_ratio !== null) {
  document.getElementById("kpiHsgt").innerHTML =
    `北向涨比 <span class="${mac.north_adv_ratio >= 50 ? 'up' : 'down'}">${mac.north_adv_ratio}%</span>`;
  document.getElementById("kpiNorthDate").textContent = mac.north_date || "";
  document.getElementById("kpiHsgtSub").innerHTML =
    `南向今日 <span class="${clsNum(mac.south_net_1d)}">${mac.south_net_1d >= 0 ? "+" : ""}${mac.south_net_1d ?? "--"}亿</span> · 20日 ${mac.south_net_20d >= 0 ? "+" : ""}${mac.south_net_20d ?? "--"}亿`;
} else {
  document.getElementById("kpiHsgt").textContent = "--";
  document.getElementById("kpiHsgtSub").textContent = "暂无跨境数据";
}

document.getElementById("kpiMa60").textContent = `${m.above_ma60_pct}%`;
document.getElementById("kpiBreadthSub").textContent =
  `>MA20: ${m.above_ma20_pct}% · >MA120: ${m.above_ma120_pct}%`;

document.getElementById("kpiAdv").innerHTML =
  `<span class="up">${m.up_stocks}</span> / <span class="down">${m.down_stocks}</span>`;
document.getElementById("barUp").style.width = `${m.adv_ratio}%`;
document.getElementById("barDown").style.width = `${100 - m.adv_ratio}%`;
document.getElementById("kpiAdvSub").textContent = `上涨家数占比 ${m.adv_ratio}%`;

// Render Qualitative Pills + 60D Inline Sparklines on all 6 KPI cards
const kpiIns = m.kpi_insights || {};
function drawSparkline(elId, values, color = "#60a5fa", isBar = false) {
  const el = document.getElementById(elId);
  if (!el || !values || !values.length) return;
  const pts = values.slice(-60).map(v => (v === null || v === undefined ? null : Number(v)));
  const valid = pts.filter(v => v !== null && !Number.isNaN(v));
  if (valid.length < 3) return;
  const w = 220, h = 26, pad = 2;
  const minV = Math.min(...valid), maxV = Math.max(...valid);
  const span = (maxV - minV) || 1;
  if (isBar) {
    const zeroY = h - pad - ((0 - minV) / span) * (h - pad * 2);
    const bw = Math.max(1.5, (w / pts.length) - 1);
    const rects = pts.map((v, i) => {
      if (v === null) return "";
      const x = (i / pts.length) * w;
      const y = h - pad - ((v - minV) / span) * (h - pad * 2);
      const top = Math.min(y, zeroY);
      const bh = Math.max(1, Math.abs(y - zeroY));
      const fill = v >= 0 ? "rgba(239,83,80,0.75)" : "rgba(38,166,154,0.75)";
      return `<rect x="${x.toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="${fill}" />`;
    }).join("");
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><line x1="0" y1="${zeroY.toFixed(1)}" x2="${w}" y2="${zeroY.toFixed(1)}" stroke="#334155" stroke-width="0.8"/>${rects}</svg>`;
    return;
  }
  const coords = [];
  pts.forEach((v, i) => {
    if (v === null) return;
    const x = (i / (pts.length - 1)) * w;
    const y = h - pad - ((v - minV) / span) * (h - pad * 2);
    coords.push([x, y]);
  });
  const poly = coords.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const [lx, ly] = coords[coords.length - 1];
  const area = `${coords[0][0].toFixed(1)},${h} ${poly} ${lx.toFixed(1)},${h}`;
  el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
    <polygon points="${area}" fill="${color}" fill-opacity="0.13" />
    <polyline points="${poly}" fill="none" stroke="${color}" stroke-width="1.6" />
    <circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="2.6" fill="#fff" stroke="${color}" stroke-width="1.5" />
  </svg>`;
}

const KPI_CARD_MAP = [
  ["heat", "kpiQualHeat", "sparkHeat", "#ef5350", false],
  ["amount", "kpiQualAmount", "sparkAmount", "#60a5fa", false],
  ["margin", "kpiQualMargin", "sparkMargin", "#a855f7", false],
  ["hsgt", "kpiQualHsgt", "sparkHsgt", "#f59e0b", true],
  ["breadth", "kpiQualBreadth", "sparkBreadth", "#38bdf8", false],
  ["adv", "kpiQualAdv", "sparkAdv", "#26a69a", false],
];
KPI_CARD_MAP.forEach(([key, qualId, sparkId, color, isBar]) => {
  const info = kpiIns[key];
  if (!info) return;
  const pctTxt = info.stats && info.stats.pct !== null ? ` · ${info.stats.pct}%分位` : "";
  document.getElementById(qualId).innerHTML = `
    <span class="kpi-pill ${info.tag_cls}">${info.tag}</span>
    <span class="kpi-pos-txt">${info.pos_label}${pctTxt}</span>
  `;
  drawSparkline(sparkId, (m.history || {})[info.series_key], color, isBar);
});

let kpiHistoryChart = null;
window.openKpiModal = (key) => {
  const info = kpiIns[key];
  if (!info) return;
  const hh = m.history || {};
  const vals = hh[info.series_key] || [];
  const st = info.stats || {};

  document.getElementById("kpiModalTitle").innerHTML =
    `${info.title} <span class="kpi-pill ${info.tag_cls}" style="margin-left:8px;">${info.tag}</span>`;
  document.getElementById("kpiModalSub").textContent =
    `近 160 交易日历史走势（叠加中证全指对照） · 当前位置：${info.pos_label}` +
    (st.pct !== null && st.pct !== undefined ? `（近1年 ${st.pct}% 分位）` : "");

  document.getElementById("kpiModal").classList.add("open");
  if (!kpiHistoryChart) kpiHistoryChart = echarts.init(document.getElementById("kpiHistoryChart"));

  const markLines = (info.ref_lines || []).map(r => ({
    yAxis: r.y,
    label: { formatter: r.label, color: r.color, fontSize: 11 },
    lineStyle: { color: r.color, type: "dashed", width: 1.2 }
  }));

  const mainSeries = info.chart_type === "bar"
    ? {
        name: info.title, type: "bar", data: vals, yAxisIndex: 0,
        itemStyle: { color: (p) => ((p.value ?? 0) >= 0 ? "rgba(239,83,80,0.75)" : "rgba(38,166,154,0.75)") },
        markLine: { silent: true, symbol: "none", data: markLines }
      }
    : {
        name: info.title, type: "line", data: vals, yAxisIndex: 0, symbol: "none",
        lineStyle: { color: "#60a5fa", width: 2.2 },
        areaStyle: { color: "rgba(59,130,246,0.12)" },
        markLine: { silent: true, symbol: "none", data: markLines }
      };

  kpiHistoryChart.setOption({
    tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 } },
    legend: { data: [info.title, "中证全指 (右轴)"], textStyle: { color: "#94a3b8", fontSize: 11 }, top: 0 },
    grid: { left: 58, right: 54, top: 34, bottom: 26 },
    xAxis: { type: "category", data: hh.dates || [], axisLabel: { color: "#8b9bb8", fontSize: 10.5 } },
    yAxis: [
      { type: "value", scale: info.unit !== "分" && info.unit !== "%", axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } } },
      { type: "value", scale: true, axisLabel: { color: "#64748b" }, splitLine: { show: false } }
    ],
    series: [
      mainSeries,
      { name: "中证全指 (右轴)", type: "line", data: hh.bench_close || [], yAxisIndex: 1, symbol: "none", lineStyle: { color: "rgba(226,232,240,0.45)", width: 1.4, type: "dashed" } }
    ]
  }, true);

  const markerPct = Math.max(2, Math.min(98, st.pct ?? 50));
  const zonesHtml = renderZonesTable(info.zones);
  document.getElementById("kpiModalMeta").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;">
      <span><b>📍 近 1 年历史区间位置</b>（${info.pos_label}）</span>
      <span>当前：<b>${st.cur ?? "--"} ${info.unit}</b>（<b>${st.pct ?? "--"}%</b> 分位）</span>
    </div>
    <div class="pos-bar-track"><div class="pos-bar-marker" style="left:${markerPct}%;"></div></div>
    <div class="pos-stats-row">
      <span>1年最低：${st.min ?? "--"} ${info.unit}</span>
      <span>1年中位数：${st.med ?? "--"} ${info.unit}</span>
      <span>1年最高：${st.max ?? "--"} ${info.unit}</span>
    </div>
    <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border);font-size:13px;color:#e2e8f0;line-height:1.6;">
      <b>💡 定性解读：</b>${info.desc}
    </div>
    <div style="margin-top:6px;font-size:11.5px;color:#93c5fd;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;">
      📐 计算方式：${info.formula}
    </div>
    ${zonesHtml}
  `;
  setTimeout(() => kpiHistoryChart.resize(), 50);
};
window.closeKpiModal = () => document.getElementById("kpiModal").classList.remove("open");

function renderZonesTable(zones) {
  if (!zones || !zones.length) return "";
  const rows = zones.map(z => `
    <tr class="${z.is_current ? 'zone-row-cur' : ''}">
      <td style="white-space:nowrap;">${z.range}${z.is_current ? '<span class="zone-cur-tag">当前</span>' : ''}</td>
      <td style="white-space:nowrap;font-weight:600;color:#e2e8f0;">${z.label}</td>
      <td style="color:#cbd5e1;">${z.meaning}</td>
    </tr>
  `).join("");
  return `
    <div class="zone-box">
      <div class="zone-title">📏 数值标尺对照（多少算好、多少算差，蓝色高亮为今日所处档位）</div>
      <table class="zone-table">
        <thead><tr><th>数值区间</th><th>市场定性</th><th>实战含义与操作指引</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
}

window.openGuideModal = (topic) => {
  const u = getUniverseData();
  const tf = u.feel || {};
  const brk = tf.breakout_thermometer || {};
  const guides = {
    breakout: {
      title: "🌡️ 突破赚钱效应温度计 & 假突破率 — 怎么算、多少分好？",
      sub: "回答核心问题：现在市场是在奖励“右侧追突破”，还是“谁追高谁挨打”？",
      body: `
        <div class="meth-item">
          <div class="m-name">1. 什么算一次「放量突破」？</div>
          <div class="m-formula">收盘创过去20日新高（或放量上穿MA20且创10日新高） + 当日涨幅 >= +1.8% 且收阳 + 当日成交额 >= 前20日均额 1.25倍（同行业5日冷却去重）</div>
        </div>
        <div class="meth-item">
          <div class="m-name">2. 「假突破率」怎么算？（今日 ${brk.false_breakout_rate ?? "--"}%，样本 ${brk.sample_5d ?? 0} 笔）</div>
          <div class="m-formula">假突破判定：突破后第5日跌破突破收盘价超 -1.0%，或第3日与第5日均处于亏损状态（追进去吃面被套）。<br/>假突破率 = 假突破样本数 ÷ 近期已走完5日的全部放量突破样本数 × 100%</div>
        </div>
        <div class="meth-item">
          <div class="m-name">3. 「突破温度（0–100分）」怎么算？（今日 ${brk.score ?? "--"} 分）</div>
          <div class="m-formula">温度 = 0.45 × 5日胜率 + 0.25 × (100 - 假突破率) + 0.30 × 5日平均收益映射分（-4%→0分，0%→50分，+4%→100分）</div>
        </div>
        ${renderZonesTable(brk.zones)}
      `
    },
    rrg: {
      title: "🔄 行业相对轮动图（RRG 四象限 × 4周轨迹）— 30秒看懂",
      sub: "十字中心 (100, 100) 代表中证全指（大盘平均水平）；正常行业沿顺时针方向轮动",
      body: `
        <div class="meth-item">
          <div class="m-name">坐标轴与图形元素</div>
          <div class="m-formula">横轴 RS-Ratio = 100 × EMA10(行业/大盘) / EMA40(行业/大盘)（>100 比大盘强，<100 比大盘弱）<br/>纵轴 RS-Mom = 100 × RS-Ratio(t) / RS-Ratio(t-10)（>100 正在加速变强，<100 正在失速转弱）<br/>大圆点 = 今日位置（越大成交额越重）；身后细线 = 过去 3 周一步步走过来的轨迹</div>
        </div>
        ${renderZonesTable([
          { range: "左下（绿色）", label: "落后 Lagging", meaning: "既跑输大盘、动量又在继续走弱 → 观望/回避，不浪费精力", is_current: false },
          { range: "左上（蓝色）", label: "改善 Improving（底部启动）", meaning: "前期弱但动量已冲破100抬头向上 → 左侧潜伏与新主线摇篮（赔率最高）", is_current: false },
          { range: "右上（红色）", label: "领涨 Leading（主升浪）", meaning: "既跑赢大盘又在加速 → 最强现役主线，适合顺势持有", is_current: false },
          { range: "右下（黄色）", label: "转弱 Weakening（警惕见顶）", meaning: "前期涨得多但加速度掉到100以下 → 资金开始退潮，提示高切低或分批止盈", is_current: false },
        ])}
      `
    },
    vp: {
      title: "⚖️ 量价异常背离雷达 — 威科夫「努力与结果」法则",
      sub: "专门捕捉“花了很多钱却推不动价格（派发）”和“没人卖也跌不动（锁仓）”两类异动",
      body: `
        ${renderZonesTable([
          { range: "🔴 高位放量滞涨", label: "努力大、结果差（派发预警）", meaning: "处于60日高位或高拥挤区，成交额显著放大(RVOL>=1.25x)，但价格涨幅微弱甚至收阴/长上影 → 接盘耗尽、主力借流动性派发", is_current: false },
          { range: "🟢 低位缩量抗跌", label: "努力小、跌不动（惜售锁仓）", meaning: "处于60日低中位且拥挤度低，成交缩量(RVOL<=0.90x)且波动收敛，但拒绝创新低 → 浮筹洗净，稍微放量即易向上变盘", is_current: false },
        ])}
      `
    },
    backtest: {
      title: "🔬 历史回测指标怎么看？",
      sub: "严格零未来函数逐日滚动回放，同板块15日冷却去重，检验规则真实有效性",
      body: `
        ${renderZonesTable([
          { range: "20D / 60D 超额收益", label: "相对中证全指的 Alpha", meaning: "行业未来20/60日涨幅 − 同期中证全指涨幅。做多信号（底部启动/趋势加速）超额越正越好；做空/规避信号（破位转弱）超额越负说明规避越准", is_current: false },
          { range: "方向胜率 (%)", label: "方向判断准确度", meaning: "做多信号：未来跑赢大盘的比例（>55% 为显著有效）；破位/预警信号：未来跑输大盘的比例（>60% 说明规避价值极高）", is_current: false },
          { range: "v1 vs v2 对比", label: "规则迭代前后效果", meaning: "v2 在 v1 基础上叠加了均线斜率、防追高乖离限制与动量拐头确认，可直观对比去噪后的胜率提升", is_current: false },
        ])}
      `
    },
    toptier: {
      title: "🏆 Top-Tier 热点板块 — 如何定义、热度怎么算、持续时间怎么看？",
      sub: "拒绝单日涨幅榜噪音，从「动量 × 资金 × 趋势 × 持续性」四维量化筛选真正的主线热点",
      body: `
        <div class="meth-item">
          <div class="m-name">1. 综合热度分 (0–100) 四维加权公式</div>
          <div class="m-formula">热度分 = 35% × 动量超额(5日涨幅 + 20日超额收益横截面分位) + 25% × 资金吸金(5日放量比 + 成交额体量分位) + 25% × 轮动趋势(RS动量分位 + RRG象限分) + 15% × 持续性得分</div>
        </div>
        <div class="meth-item">
          <div class="m-name">2. 持续时间怎么算？</div>
          <div class="m-formula">持续天数 = max(连续收盘站稳MA20天数, 连续RS动量>=100天数)；同时展示近20个交易日跑赢中证全指的天数</div>
        </div>
        ${renderZonesTable([
          { range: "🏆 T0 核心主线", label: "热度 >= 76 且 持续 >= 4天", meaning: "位于领涨/改善象限且拥挤度<88%，具备资金体量与趋势合力，是当前最核心的主线方向", is_current: false },
          { range: "🔥 T1 强势热点", label: "热度 >= 65", meaning: "位于领涨/改善象限的强突围热点，关注回踩均线或扩容为主线的机会", is_current: false },
          { range: "⚡ T2 拥挤老热点", label: "转弱象限或拥挤度 >= 88%", meaning: "前期持续走强但当前交易拥挤或动量开始衰减，重点防分歧兑现而非追高", is_current: false },
          { range: "生命周期：1~5天 / 6~15天 / 16~35天", label: "萌芽 → 主升 → 成熟", meaning: "1~5天为萌芽启动（赔率高但需防假突破）；6~15天为主升发酵最肥段；>16天需盯紧拥挤度与放量滞涨", is_current: false },
        ])}
      `
    }
  };
  const g = guides[topic];
  if (!g) return;
  document.getElementById("guideModalTitle").textContent = g.title;
  document.getElementById("guideModalSub").textContent = g.sub;
  document.getElementById("guideModalBody").innerHTML = g.body;
  document.getElementById("guideModal").classList.add("open");
};
window.closeGuideModal = () => document.getElementById("guideModal").classList.remove("open");

// Heat Gauge
const gaugeChart = echarts.init(document.getElementById("heatGauge"));
gaugeChart.setOption({
  series: [{
    type: "gauge", startAngle: 200, endAngle: -20, min: 0, max: 100, radius: "98%", center: ["50%", "66%"],
    axisLine: { lineStyle: { width: 8, color: [[0.2, "#38bdf8"], [0.4, "#26a69a"], [0.6, "#94a3b8"], [0.8, "#f59e0b"], [1, "#ef5350"]] } },
    pointer: { width: 3, length: "58%", itemStyle: { color: "#e6edf7" } },
    axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, detail: { show: false },
    data: [{ value: m.heat_score }]
  }]
});

// Layer 1: Render Unified Market Decision Cockpit
const ck = DATA.market_cockpit || {};
if (ck.key_levels) {
  const kl = ck.key_levels;
  const cp = ck.capital || {};
  const qm = ck.quick_metrics || {};
  const styleRows = (ck.styles || []).map(st => `
    <div class="cockpit-row">
      <span><b>${st.title}</b> <span style="color:var(--muted);font-size:11px;">(5D ${fmtPct(st.chg_5d)} / 20D ${fmtPct(st.chg_20d)})</span></span>
      <span class="style-bias" style="font-size:11px;">${st.bias}</span>
    </div>
  `).join("");
  document.getElementById("marketCockpit").innerHTML = `
    <div class="cockpit-top">
      <div class="cockpit-headline">🧭 第一层 · 整体市场决策驾驶舱：${ck.headline || "--"}</div>
      <span class="kpi-pill ${ck.stance_cls}" style="font-size:12.5px;padding:4px 12px;">${ck.stance}</span>
    </div>
    <div class="cockpit-grid">
      <div class="cockpit-cell">
        <div class="cockpit-cell-title"><span>1. 仓位与操作红绿灯</span><span class="help-pill" onclick="openGuideModal('breakout')">? 标尺</span></div>
        <div class="cockpit-big">${ck.position_range}</div>
        <div class="cockpit-row clickable" onclick="openGuideModal('breakout')">
          <span style="font-weight:700;">${ck.chase_light}</span>
        </div>
        <div class="cockpit-note">中证全指 ${kl.bench_close}（今日 <b class="${clsNum(kl.bench_ret_1d)}">${fmtPct(kl.bench_ret_1d)}</b> · 5日 <b class="${clsNum(kl.bench_ret_5d)}">${fmtPct(kl.bench_ret_5d)}</b>）</div>
      </div>

      <div class="cockpit-cell">
        <div class="cockpit-cell-title"><span>2. 关键变盘具体点位</span><span style="color:var(--muted);">中证全指</span></div>
        <div class="cockpit-row">
          <span>📈 向上加仓位 (MA60)</span>
          <b class="up">${kl.add_level} 点 (${fmtPct(kl.add_dist_pct)})</b>
        </div>
        <div class="cockpit-note">${kl.add_cond}</div>
        <div class="cockpit-row">
          <span>🛡️ 向下撤退线 (${kl.cut_date})</span>
          <b class="down">${kl.cut_level} 点 (${fmtPct(kl.cut_dist_pct)})</b>
        </div>
        <div class="cockpit-note">${kl.cut_cond}</div>
      </div>

      <div class="cockpit-cell">
        <div class="cockpit-cell-title"><span>3. 资金量与流向</span><span class="kpi-pill ${cp.verdict_cls}">${cp.verdict}</span></div>
        <div class="cockpit-row clickable" onclick="openKpiModal('amount')">
          <span>两市成交</span>
          <span><b>${cp.amount_yi ? (cp.amount_yi / 10000).toFixed(2) + "万亿" : "--"}</b> · ${cp.rvol_20}x (${cp.amount_pct}%分位) ↗</span>
        </div>
        <div class="cockpit-row clickable" onclick="openKpiModal('margin')">
          <span>两融杠杆</span>
          <span><b>${cp.fin_balance ? (cp.fin_balance / 10000).toFixed(2) + "万亿" : "--"}</b> · 5D <b class="${clsNum(cp.fin_chg_5d)}">${cp.fin_chg_5d >= 0 ? "+" : ""}${cp.fin_chg_5d ?? "--"}亿</b> ↗</span>
        </div>
        <div class="cockpit-row clickable" onclick="openKpiModal('hsgt')">
          <span>跨境资金</span>
          <span>北向涨比 <b>${cp.north_adv ?? "--"}%</b> · 南向 <b class="${clsNum(cp.south_1d)}">${cp.south_1d >= 0 ? "+" : ""}${cp.south_1d ?? "--"}亿</b> ↗</span>
        </div>
      </div>

      <div class="cockpit-cell">
        <div class="cockpit-cell-title"><span>4. 市场风格 & 核心温度</span><span style="color:var(--muted);">点击看历史</span></div>
        ${styleRows}
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:2px;">
          <div class="cockpit-row clickable" onclick="openKpiModal('heat')" style="padding:5px 7px;">
            <span>温度</span><b>${qm.heat_score}分 (${qm.heat_pct}%) ↗</b>
          </div>
          <div class="cockpit-row clickable" onclick="openKpiModal('breadth')" style="padding:5px 7px;">
            <span>&gt;MA60</span><b>${qm.above_ma60_pct}% (${qm.breadth_pct}%) ↗</b>
          </div>
        </div>
      </div>
    </div>
  `;
}

// Executive Expandable Analysis Report
const report = DATA.analysis_report || { headline: "", cards: [] };
document.getElementById("reportHeadline").textContent = `📌 核心总纲：${report.headline || "--"}`;

document.getElementById("reportGrid").innerHTML = (report.cards || []).map(c => {
  const chipsHtml = (c.related_sectors || []).map(sec =>
    `<span class="sec-chip" onclick="event.stopPropagation(); openSectorModal('${sec}')">${sec} ↗</span>`
  ).join("");
  const evRows = (c.evidence || []).map(e => `
    <tr>
      <td style="font-weight:600;color:#e2e8f0;">${e.metric}</td>
      <td style="font-weight:700;color:#93c5fd;">${e.value}</td>
      <td style="color:#cbd5e1;">${e.context}</td>
      <td style="color:var(--muted);">${e.meaning}</td>
    </tr>
  `).join("");
  const methHtml = (c.methodology || []).map(mt => `
    <div class="meth-item">
      <div class="m-name">${mt.name}</div>
      <div class="m-formula">公式：${mt.formula}</div>
      <div class="m-th">阈值/判定：${mt.threshold}</div>
    </div>
  `).join("");
  const btHtml = c.backtest_note ? `<div class="bt-callout">🔬 <b>历史回测验证：</b>${c.backtest_note}</div>` : "";
  return `
    <div class="report-card" id="rcard-${c.id}">
      <div class="report-head" onclick="toggleReportCard('${c.id}')">
        <div class="report-meta">
          <span class="report-cat">${c.category}</span>
          <span class="regime-pill regime-${c.verdict_cls}" style="padding:2px 10px;font-size:11.5px;">${c.verdict}</span>
        </div>
        <div class="report-title">${c.title}</div>
        <div class="report-summary">${c.summary}</div>
        <div class="report-foot">
          <div>${chipsHtml}</div>
          <span class="report-toggle" id="rtog-${c.id}">展开数据支撑 & 计算方式 ▾</span>
        </div>
      </div>
      <div class="report-drawer">
        <div class="drawer-sub">📊 支撑该结论的基础数据</div>
        <table class="ev-table">
          <thead><tr><th>核心指标</th><th>最新数值</th><th>对比/上下文</th><th>含义</th></tr></thead>
          <tbody>${evRows}</tbody>
        </table>
        <div class="drawer-sub">📐 计算方式与量化判定规则</div>
        ${methHtml}
        ${btHtml}
      </div>
    </div>
  `;
}).join("");

window.toggleReportCard = (id) => {
  const el = document.getElementById(`rcard-${id}`);
  const tog = document.getElementById(`rtog-${id}`);
  if (!el) return;
  const isOpen = el.classList.toggle("open");
  if (tog) tog.textContent = isOpen ? "收起数据支撑 ▲" : "展开数据支撑 & 计算方式 ▾";
};

let allReportExpanded = false;
window.toggleAllReportCards = () => {
  allReportExpanded = !allReportExpanded;
  (report.cards || []).forEach(c => {
    const el = document.getElementById(`rcard-${c.id}`);
    const tog = document.getElementById(`rtog-${c.id}`);
    if (el) el.classList.toggle("open", allReportExpanded);
    if (tog) tog.textContent = allReportExpanded ? "收起数据支撑 ▲" : "展开数据支撑 & 计算方式 ▾";
  });
  document.getElementById("toggleAllReportBtn").textContent = allReportExpanded ? "全部收起" : "全部展开溯源";
};

// Market Signals
document.getElementById("marketSignals").innerHTML = m.signals.map(s => `
  <div class="sig-banner ${s.type}">
    <div class="badge">${s.badge}</div>
    <div class="title">${s.title}</div>
    <div class="desc">${s.detail}</div>
  </div>
`).join("");

// Indices & Styles
document.querySelector("#indicesTable tbody").innerHTML = m.indices.map(idx => `
  <tr>
    <td><b>${idx.name}</b> <span style="color:var(--muted);font-size:11px;">${idx.symbol}</span></td>
    <td>${idx.close ?? "--"}</td>
    <td class="${clsNum(idx.ret_1d)}">${fmtPct(idx.ret_1d)}</td>
    <td class="${clsNum(idx.ret_5d)}">${fmtPct(idx.ret_5d)}</td>
    <td class="${clsNum(idx.ret_20d)}">${fmtPct(idx.ret_20d)}</td>
    <td class="${clsNum(idx.ret_60d)}">${fmtPct(idx.ret_60d)}</td>
    <td class="${clsNum(idx.dist_ma60)}">${fmtPct(idx.dist_ma60)}</td>
    <td><span class="tag ${idx.above_ma60 ? 'tag-Leading' : 'tag-Lagging'}">${idx.trend_tag}</span></td>
  </tr>
`).join("");

document.getElementById("styleContainer").innerHTML = m.styles.map(st => `
  <div class="style-card">
    <div class="style-top">
      <div><b>${st.title}</b> <span style="color:var(--muted);font-size:11.5px;">(${st.subtitle})</span></div>
      <span class="style-bias">${st.bias}</span>
    </div>
    <div class="style-nums">
      <span>5日: <b class="${clsNum(st.chg_5d)}">${fmtPct(st.chg_5d)}</b></span>
      <span>20日: <b class="${clsNum(st.chg_20d)}">${fmtPct(st.chg_20d)}</b></span>
      <span>60日: <b class="${clsNum(st.chg_60d)}">${fmtPct(st.chg_60d)}</b></span>
    </div>
  </div>
`).join("");

// Leader-Stock Linkage Table
document.querySelector("#leaderTable tbody").innerHTML = (DATA.leader_linkage || []).map(l => `
  <tr style="cursor:pointer;" onclick="openSectorModal('${l.sector}')">
    <td><b>${l.sector}</b></td>
    <td><span class="tag tag-sig">${l.source_tag}</span></td>
    <td class="${clsNum(l.sector_ret_20d)}">${fmtPct(l.sector_ret_20d)}</td>
    <td>${l.intra_breadth}%</td>
    <td><b>${l.lead_stock}</b> <span style="color:var(--muted);font-size:11px;">${l.symbol || ""}</span></td>
    <td class="${clsNum(l.lead_ret_1d)}">${fmtPct(l.lead_ret_1d)}</td>
    <td class="${clsNum(l.lead_ret_5d)}">${fmtPct(l.lead_ret_5d)}</td>
    <td class="${clsNum(l.lead_ret_20d)}"><b>${fmtPct(l.lead_ret_20d)}</b></td>
    <td class="${clsNum(l.lead_dist_ma20)}">${fmtPct(l.lead_dist_ma20)}</td>
    <td class="${clsNum(l.lead_dist_ma60)}">${fmtPct(l.lead_dist_ma60)}</td>
    <td class="${clsNum(l.excess_vs_sector)}">${fmtPct(l.excess_vs_sector)}</td>
    <td><b>${l.resonance}</b></td>
  </tr>
`).join("");

// Charts Init
const heatmapChart = echarts.init(document.getElementById("heatmapChart"));
const rrgChart = echarts.init(document.getElementById("rrgChart"));
const histChart = echarts.init(document.getElementById("historyChart"));
const macroChart = echarts.init(document.getElementById("macroChart"));
const brkGaugeChart = echarts.init(document.getElementById("brkGauge"));
const brkHistChart = echarts.init(document.getElementById("brkHistChart"));
const vpScatterChart = echarts.init(document.getElementById("vpScatterChart"));

let currentMetric = "ret_20d";
let currentRrgFilter = "signals";
let currentDdrMode = "offensive";
let tableSort = { col: "ret_20d", asc: false };
let tableQuad = "ALL";
let tableQuery = "";

window.toggleInlineDrawer = (drawerId, btnEl) => {
  const el = document.getElementById(drawerId);
  if (!el) return;
  const open = el.classList.toggle("open");
  if (btnEl) {
    btnEl.textContent = btnEl.textContent.replace(open ? "▾" : "▴", open ? "▴" : "▾");
  }
};

const METRIC_META = {
  ret_20d: { label: "20日涨跌(%)", min: -12, max: 12, unit: "%", mode: "diverging" },
  ret_1d: { label: "当日涨跌(%)", min: -4, max: 4, unit: "%", mode: "diverging" },
  ret_5d: { label: "5日涨跌(%)", min: -7, max: 7, unit: "%", mode: "diverging" },
  ret_60d: { label: "60日涨跌(%)", min: -25, max: 25, unit: "%", mode: "diverging" },
  excess_20d: { label: "20日超额收益(%)", min: -10, max: 10, unit: "%", mode: "diverging" },
  down_day_excess: { label: "大跌日平均超额(%)", min: -2.5, max: 2.5, unit: "%", mode: "diverging" },
  crowding_pct: { label: "拥挤度历史分位(%)", min: 0, max: 100, unit: "%", mode: "heat" },
  rvol_5_20: { label: "5日放量比(x)", min: 0.6, max: 1.8, unit: "x", mode: "heat" },
};
const QUAD_COLOR = { Leading: "#ef5350", Improving: "#3b82f6", Weakening: "#f59e0b", Lagging: "#26a69a" };

function colorForMetric(val, meta) {
  if (val === null || val === undefined) return "#334155";
  if (meta.mode === "diverging") {
    const ratio = Math.max(-1, Math.min(1, val / meta.max));
    if (ratio >= 0) {
      return `rgb(${Math.round(46 + ratio * 174)},${Math.round(52 - ratio * 4)},${Math.round(64 - ratio * 12)})`;
    }
    const t = -ratio;
    return `rgb(${Math.round(46 - t * 26)},${Math.round(52 + t * 96)},${Math.round(64 + t * 58)})`;
  }
  const t = Math.max(0, Math.min(1, (val - meta.min) / (meta.max - meta.min)));
  if (t < 0.5) {
    const k = t * 2;
    return `rgb(${Math.round(30 + k * 150)},${Math.round(64 + k * 66)},${Math.round(125 - k * 85)})`;
  }
  const k = (t - 0.5) * 2;
  return `rgb(${Math.round(180 + k * 50)},${Math.round(130 - k * 82)},${Math.round(40 + k * 8)})`;
}

function renderRadarCol(listId, cntId, items) {
  document.getElementById(cntId).textContent = items.length;
  const el = document.getElementById(listId);
  if (!items.length) {
    el.innerHTML = `<div class="empty-msg">当前口径下暂无触发该类异动的行业</div>`;
    return;
  }
  el.innerHTML = items.map(it => {
    const badgesHtml = (it.badges || []).length
      ? `<div class="badge-row">${it.badges.map(b => `<span class="mini-badge">${b}</span>`).join("")}</div>`
      : "";
    const leadTxt = it.lead_stock ? ` · 龙头: ${it.lead_stock}${it.lead_resonance ? " (" + it.lead_resonance + ")" : ""}` : "";
    return `
      <div class="radar-item" onclick="openSectorModal('${it.sector}')">
        <div class="radar-item-top">
          <span class="radar-sec">${it.sector}</span>
          <div class="radar-metrics">
            <span class="${clsNum(it.ret_5d)}">5D ${fmtPct(it.ret_5d)}</span>
            <span class="${clsNum(it.ret_20d)}">20D ${fmtPct(it.ret_20d)}</span>
          </div>
        </div>
        ${badgesHtml}
        <div class="radar-reason">${it.reason}${leadTxt}</div>
      </div>
    `;
  }).join("");
}

function renderHeatmap(metricKey) {
  currentMetric = metricKey;
  const u = getUniverseData();
  const meta = METRIC_META[metricKey];
  const nodes = u.sectors.map(s => ({
    name: s.sector,
    value: [Math.max(s.amount_yi || 5, 5), s[metricKey]],
    sectorData: s,
    itemStyle: { color: colorForMetric(s[metricKey], meta), borderColor: "#0b0f19", borderWidth: 1.5 }
  }));

  heatmapChart.setOption({
    tooltip: {
      backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 },
      formatter: (p) => {
        const s = p.data.sectorData;
        if (!s) return "";
        const valLine = s.pe_ttm !== null && s.pe_ttm !== undefined
          ? `<br/>估值: PE <b>${s.pe_ttm}x</b> · PB <b>${s.pb}</b> · 股息 <b>${s.div_yield}%</b>` : "";
        const leadLine = s.lead_stock ? `<br/>领涨股: ${s.lead_stock} (${fmtPct(s.lead_stock_pct)})` : "";
        return `
          <div style="min-width:205px;">
            <div style="font-size:14px;font-weight:700;margin-bottom:4px;">${s.sector} <span style="font-size:11px;color:#94a3b8;">[${s.quadrant_cn}]</span></div>
            当日: <b>${fmtPct(s.ret_1d)}</b> · 5日: <b>${fmtPct(s.ret_5d)}</b><br/>
            20日: <b>${fmtPct(s.ret_20d)}</b> · 60日: <b>${fmtPct(s.ret_60d)}</b><br/>
            20日超额: <b>${fmtPct(s.excess_20d)}</b> · 距MA60: <b>${fmtPct(s.dist_ma60)}</b><br/>
            成交额: <b>${s.amount_yi} 亿</b> · 5日放量: <b>${s.rvol_5_20}x</b><br/>
            拥挤度分位: <b>${s.crowding_pct}%</b>${valLine}${leadLine}
            <div style="color:#60a5fa;font-size:11px;margin-top:4px;">点击查看 90 日历史曲线</div>
          </div>`;
      }
    },
    series: [{
      type: "treemap", width: "100%", height: "100%", roam: false, nodeClick: false, breadcrumb: { show: false },
      label: {
        show: true,
        formatter: (p) => {
          const s = p.data.sectorData;
          const v = s[metricKey];
          const vStr = v === null || v === undefined ? "--" :
            (meta.unit === "%" ? (meta.mode === "diverging" && v > 0 ? `+${v.toFixed(1)}%` : `${v.toFixed(1)}%`) : `${v.toFixed(2)}x`);
          return `{name|${s.sector}}\n{val|${vStr}}`;
        },
        rich: {
          name: { fontSize: 12, fontWeight: 700, color: "#fff", lineHeight: 17 },
          val: { fontSize: 11, color: "rgba(255,255,255,0.88)", lineHeight: 15 }
        }
      },
      data: nodes
    }]
  });
}
heatmapChart.on("click", (params) => {
  if (params.data && params.data.sectorData) openSectorModal(params.data.sectorData.sector);
});

function renderRRG(filterKey) {
  currentRrgFilter = filterKey;
  const u = getUniverseData();
  let list = u.sectors;
  if (filterKey === "signals") {
    list = u.sectors.filter(s => s.signal_tags.length > 0);
    if (list.length < 6) list = u.sectors.slice(0, Math.min(24, u.sectors.length));
  } else if (filterKey !== "all") {
    list = u.sectors.filter(s => s.quadrant === filterKey);
  }

  let maxDx = 3.5, maxDy = 3.5;
  list.forEach(s => (s.trail || []).forEach(([x, y]) => {
    maxDx = Math.max(maxDx, Math.abs(x - 100) + 0.8);
    maxDy = Math.max(maxDy, Math.abs(y - 100) + 0.8);
  }));
  maxDx = Math.min(18, Math.ceil(maxDx));
  maxDy = Math.min(18, Math.ceil(maxDy));

  const series = [];
  if (list.length <= 36) {
    list.forEach(s => {
      if (!s.trail || s.trail.length < 2) return;
      series.push({
        type: "line", name: s.sector, data: s.trail, smooth: 0.25, showSymbol: true,
        symbolSize: (val, p) => (p.dataIndex === s.trail.length - 1 ? 0 : 4),
        lineStyle: { color: QUAD_COLOR[s.quadrant], width: 1.4, opacity: 0.55 },
        itemStyle: { color: QUAD_COLOR[s.quadrant], opacity: 0.6 },
        silent: true, z: 2
      });
    });
  }

  series.push({
    type: "scatter",
    data: list.map(s => ({
      name: s.sector,
      value: [s.rs_ratio, s.rs_mom, s.amount_yi, s.crowding_pct],
      sectorData: s,
      symbolSize: Math.max(8, Math.min(20, Math.sqrt(s.amount_yi || 10) * 1.1)),
      itemStyle: { color: QUAD_COLOR[s.quadrant], borderColor: "#0b0f19", borderWidth: 1, opacity: 0.9 },
      label: { show: list.length <= 36, position: "top", formatter: s.sector, color: "#cbd5e1", fontSize: 11 }
    })),
    markLine: { silent: true, symbol: "none", lineStyle: { color: "#475569", type: "dashed", width: 1.2 }, data: [{ xAxis: 100 }, { yAxis: 100 }] },
    markArea: {
      silent: true,
      data: [
        [{ xAxis: 100, yAxis: 100, itemStyle: { color: "rgba(239,83,80,0.05)" }, label: { show: true, position: "insideTopRight", formatter: "领涨 Leading", color: "#f87171", fontSize: 12 } }, { xAxis: 100 + maxDx, yAxis: 100 + maxDy }],
        [{ xAxis: 100 - maxDx, yAxis: 100, itemStyle: { color: "rgba(59,130,246,0.05)" }, label: { show: true, position: "insideTopLeft", formatter: "改善 Improving（底部启动）", color: "#60a5fa", fontSize: 12 } }, { xAxis: 100, yAxis: 100 + maxDy }],
        [{ xAxis: 100, yAxis: 100 - maxDy, itemStyle: { color: "rgba(245,158,11,0.05)" }, label: { show: true, position: "insideBottomRight", formatter: "转弱 Weakening（警惕见顶）", color: "#fbbf24", fontSize: 12 } }, { xAxis: 100 + maxDx, yAxis: 100 }],
        [{ xAxis: 100 - maxDx, yAxis: 100 - maxDy, itemStyle: { color: "rgba(38,166,154,0.05)" }, label: { show: true, position: "insideBottomLeft", formatter: "落后 Lagging", color: "#2dd4bf", fontSize: 12 } }, { xAxis: 100, yAxis: 100 }],
      ]
    },
    z: 6
  });

  rrgChart.setOption({
    grid: { left: 52, right: 24, top: 22, bottom: 40 },
    xAxis: { name: "RS-Ratio", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: "#8b9bb8" }, min: 100 - maxDx, max: 100 + maxDx, axisLine: { lineStyle: { color: "#334155" } }, splitLine: { lineStyle: { color: "#1c273d" } }, axisLabel: { color: "#8b9bb8" } },
    yAxis: { name: "RS-Mom", nameTextStyle: { color: "#8b9bb8" }, min: 100 - maxDy, max: 100 + maxDy, axisLine: { lineStyle: { color: "#334155" } }, splitLine: { lineStyle: { color: "#1c273d" } }, axisLabel: { color: "#8b9bb8" } },
    tooltip: {
      backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 },
      formatter: (p) => {
        const s = p.data.sectorData;
        if (!s) return "";
        return `<b>${s.sector}</b> [${s.quadrant_cn}]<br/>RS-Ratio: <b>${s.rs_ratio}</b> · RS-Mom: <b>${s.rs_mom}</b><br/>20日: <b>${fmtPct(s.ret_20d)}</b> · 拥挤度: <b>${s.crowding_pct}%</b>`;
      }
    },
    series
  }, true);
}
rrgChart.on("click", (params) => {
  if (params.data && params.data.sectorData) openSectorModal(params.data.sectorData.sector);
});

function renderTraderFeel() {
  const u = getUniverseData();
  const tf = u.feel || {};
  document.getElementById("feelSectionTitle").textContent =
    `🦅 顶级交易员「盘感量化」行为雷达 — ${u.label}`;

  // 1) Down-Day Resilience Leaderboard
  const ddr = tf.down_day_resilience || {};
  const ddrPill = document.getElementById("ddrVerdictPill");
  ddrPill.className = `kpi-pill ${ddr.verdict_cls || "neutral"}`;
  ddrPill.textContent = ddr.verdict || "暂无样本";

  if (!ddr.available) {
    document.getElementById("ddrDaysBar").innerHTML = "";
    document.getElementById("ddrSummary").textContent = ddr.summary || "近期无有效大跌日样本";
    document.getElementById("ddrList").innerHTML = `<div class="empty-msg">暂无大盘大跌日抗跌排行样本</div>`;
    document.getElementById("ddrFormulaDrawer").innerHTML = `<div class="meth-item"><div class="m-formula">${ddr.formula || "--"}</div></div>`;
  } else {
    document.getElementById("ddrDaysBar").innerHTML =
      `<span style="font-size:11.2px;color:var(--muted);align-self:center;">抽样大跌日(${ddr.down_day_count}次)：</span>` +
      (ddr.down_days || []).map(d =>
        `<span class="dd-pill" title="跑赢大盘行业占比 ${d.beat_pct}% · 逆势收红占比 ${d.buck_pct}%">${d.date.slice(5)} <b class="down">${fmtPct(d.bench_ret)}</b> <span style="color:var(--muted);">(${d.buck_pct}%红)</span></span>`
      ).join("");
    document.getElementById("ddrSummary").textContent = ddr.summary || "";

    const listSrc = currentDdrMode === "offensive"
      ? (ddr.leaders_offensive || [])
      : currentDdrMode === "shields"
        ? (ddr.defensive_shields || [])
        : (ddr.leaders_all || []);

    if (!listSrc.length) {
      document.getElementById("ddrList").innerHTML = `<div class="empty-msg">当前过滤口径下暂无符合条件的板块</div>`;
    } else {
      document.getElementById("ddrList").innerHTML = listSrc.map((it, idx) => {
        const stripHtml = (it.day_details || []).map(dd => {
          const bg = dd.sec_ret > 0
            ? "rgba(239,83,80,0.22)"
            : dd.excess > 0
              ? "rgba(59,130,246,0.18)"
              : "rgba(38,166,154,0.16)";
          const col = dd.sec_ret > 0 ? "#f87171" : dd.excess > 0 ? "#93c5fd" : "#2dd4bf";
          return `<div class="dd-cell" style="background:${bg};color:${col};" title="${dd.date}：板块 ${fmtPct(dd.sec_ret)} vs 大盘 ${fmtPct(dd.bench_ret)}（超额 ${fmtPct(dd.excess)}）">${dd.date.slice(8)}日 ${fmtPct(dd.sec_ret)}</div>`;
        }).join("");
        const inflowSpan = it.net_inflow !== null && it.net_inflow !== undefined
          ? ` · 最新净流 <b class="${clsNum(it.net_inflow)}">${it.net_inflow >= 0 ? "+" : ""}${it.net_inflow}亿</b>`
          : "";
        return `
          <div class="feel-item" onclick="openSectorModal('${it.sector}')">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
              <div>
                <span style="color:var(--muted);font-size:11.5px;margin-right:4px;">#${idx + 1}</span>
                <b style="font-size:13.8px;">${it.sector}</b>
                <span class="kpi-pill ${it.role_cls}" style="margin-left:5px;">${it.role_tag}</span>
              </div>
              <div style="font-size:11.8px;font-variant-numeric:tabular-nums;">
                大跌均超额 <b class="up">${fmtPct(it.avg_excess)}</b> · <span style="color:#93c5fd;">${it.buck_str}</span>
              </div>
            </div>
            <div class="dd-strip">${stripHtml}</div>
            <div style="font-size:11.4px;color:#a9b9d4;line-height:1.45;">
              60日位置 ${it.pos_60d}% · 拥挤度 ${it.crowding_pct}%${inflowSpan} — ${it.role_note}
            </div>
          </div>
        `;
      }).join("");
    }

    const btD = ddr.backtest || {};
    const btDHtml = btD.available
      ? `<div class="bt-callout">🔬 <b>历史零未来函数回测对比：</b>在大盘连跌期，「低位非拥挤抗跌池(位置≤55%且拥挤≤75%)」共触发 <b>${btD.low_clean_count}</b> 次，未来20日平均超额 <b class="up">${fmtPct(btD.low_clean_excess_20d)}</b>（胜率 <b>${btD.low_clean_win_20d}%</b>）；而「高位/高拥挤避险盾」(${btD.high_shield_count}次)未来20日超额仅 <b>${fmtPct(btD.high_shield_excess_20d)}</b>（胜率 ${btD.high_shield_win_20d}%）。</div>`
      : "";
    const cdList = ddr.catchdown_warnings || [];
    const cdHtml = cdList.length
      ? `<div style="margin-top:7px;font-size:11.5px;color:#fbbf24;">⚠️ <b>强势补跌规避名单（前期抗跌但近期均线已破位）：</b>${cdList.map(x => `<span class="sec-chip" onclick="openSectorModal('${x.sector}')">${x.sector} (前抗跌+${x.avg_excess}%) ↗</span>`).join("")}</div>`
      : "";
    document.getElementById("ddrFormulaDrawer").innerHTML = `
      <div class="meth-item">
        <div class="m-name">抽样口径：${ddr.window_mode || "--"}</div>
        <div class="m-formula">${ddr.formula || "--"}</div>
      </div>
      ${btDHtml}
      ${cdHtml}
    `;
  }

  // 2) Breakout Profit-Effect Thermometer (False-Breakout Rate)
  const brk = tf.breakout_thermometer || {};
  const brkPill = document.getElementById("brkZonePill");
  brkPill.className = `kpi-pill ${brk.zone_cls || "neutral"}`;
  brkPill.textContent = brk.zone || "暂无样本";
  document.getElementById("brkWindowHint").textContent =
    brk.sample_5d ? `近 ${brk.eval_window_days} 日已交割样本 ${brk.sample_5d} 笔` : "近期突破样本稀少";

  const st1y = brk.stats_1y || {};
  const scoreVal = brk.score ?? 0;
  document.getElementById("brkScoreVal").innerHTML =
    brk.score !== null && brk.score !== undefined ? `${brk.score} <span style="font-size:13px;font-weight:500;color:var(--muted);">/ 100分</span>` : "--";
  document.getElementById("brkPosTxt").textContent =
    st1y.pct !== null && st1y.pct !== undefined ? `${brk.pos_label}（近1年 ${st1y.pct}% 分位）` : brk.pos_label || "";
  document.getElementById("brkPosMarker").style.left = `${Math.max(2, Math.min(98, st1y.pct ?? 50))}%`;
  document.getElementById("brk1yRow").innerHTML = `
    <span>1年最低：${st1y.min ?? "--"}分</span>
    <span>1年中位：${st1y.med ?? "--"}分</span>
    <span>1年最高：${st1y.max ?? "--"}分</span>
  `;

  brkGaugeChart.setOption({
    series: [{
      type: "gauge", startAngle: 205, endAngle: -25, min: 0, max: 100, radius: "98%", center: ["50%", "66%"],
      axisLine: { lineStyle: { width: 8, color: [[0.38, "#26a69a"], [0.60, "#f59e0b"], [1, "#ef5350"]] } },
      pointer: { width: 3, length: "58%", itemStyle: { color: "#e6edf7" } },
      axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, detail: { show: false },
      data: [{ value: scoreVal }]
    }]
  });

  document.getElementById("brkStatsGrid").innerHTML = `
    <div class="thermo-stat-box">
      <div class="k">假突破吃面率</div>
      <div class="v ${(brk.false_breakout_rate ?? 0) >= 58 ? 'down' : 'up'}">${brk.false_breakout_rate !== null && brk.false_breakout_rate !== undefined ? brk.false_breakout_rate + "%" : "--"}</div>
    </div>
    <div class="thermo-stat-box">
      <div class="k">突破后5日胜率</div>
      <div class="v ${(brk.win_rate_5d ?? 0) >= 50 ? 'up' : 'down'}">${brk.win_rate_5d !== null && brk.win_rate_5d !== undefined ? brk.win_rate_5d + "%" : "--"}</div>
    </div>
    <div class="thermo-stat-box">
      <div class="k">突破后5日均值</div>
      <div class="v ${clsNum(brk.avg_ret_5d)}">${fmtPct(brk.avg_ret_5d)}</div>
    </div>
    <div class="thermo-stat-box">
      <div class="k">近4日待验证新突破</div>
      <div class="v" style="color:#93c5fd;">${brk.pending_count ?? 0} 笔</div>
    </div>
  `;
  document.getElementById("brkSummary").textContent = brk.summary || "";

  const bh = brk.history || { dates: [], temp_score: [], false_rate: [], bench_close: [] };
  brkHistChart.setOption({
    tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 11.5 } },
    legend: { data: ["突破赚钱温度(0-100)", "假突破率(%)", "中证全指(右轴)"], textStyle: { color: "#94a3b8", fontSize: 10.5 }, top: 0 },
    grid: { left: 40, right: 46, top: 28, bottom: 22 },
    xAxis: { type: "category", data: bh.dates, axisLabel: { color: "#8b9bb8", fontSize: 10 } },
    yAxis: [
      { type: "value", min: 0, max: 100, axisLabel: { color: "#8b9bb8", fontSize: 10 }, splitLine: { lineStyle: { color: "#1c273d" } } },
      { type: "value", scale: true, axisLabel: { color: "#64748b", fontSize: 10 }, splitLine: { show: false } }
    ],
    series: [
      {
        name: "突破赚钱温度(0-100)", type: "line", data: bh.temp_score, yAxisIndex: 0, symbol: "none",
        lineStyle: { color: "#ef5350", width: 2 }, areaStyle: { color: "rgba(239,83,80,0.10)" },
        markLine: {
          silent: true, symbol: "none",
          data: [
            { yAxis: 60, lineStyle: { color: "#ef5350", type: "dashed", width: 1 }, label: { formatter: "60 奖励区", color: "#f87171", fontSize: 10 } },
            { yAxis: 38, lineStyle: { color: "#26a69a", type: "dashed", width: 1 }, label: { formatter: "38 绞肉线", color: "#2dd4bf", fontSize: 10 } }
          ]
        }
      },
      { name: "假突破率(%)", type: "line", data: bh.false_rate, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#38bdf8", width: 1.4, type: "dotted" } },
      { name: "中证全指(右轴)", type: "line", data: bh.bench_close, yAxisIndex: 1, symbol: "none", lineStyle: { color: "rgba(226,232,240,0.35)", width: 1.2 } }
    ]
  }, true);

  const caseRows = (brk.recent_cases || []).map(c => `
    <tr style="cursor:pointer;" onclick="openSectorModal('${c.sector}')">
      <td>${c.date}</td>
      <td><b>${c.sector}</b></td>
      <td class="up">+${c.brk_ret_1d.toFixed(2)}% (${c.brk_rvol}x)</td>
      <td class="${clsNum(c.ret_3d)}">${fmtPct(c.ret_3d)}</td>
      <td class="${clsNum(c.ret_5d)}"><b>${fmtPct(c.ret_5d)}</b></td>
      <td><span class="kpi-pill ${c.outcome_cls}" style="font-size:10.5px;">${c.outcome}</span></td>
    </tr>
  `).join("");
  document.getElementById("brkCasesDrawer").innerHTML = `
    <div class="meth-item">
      <div class="m-name">突破赚钱效应温度计 & 假突破率计算法则</div>
      <div class="m-formula">${brk.formula || "--"}</div>
    </div>
    ${renderZonesTable(brk.zones)}
    <div class="table-wrap" style="max-height:230px;margin-top:8px;">
      <table>
        <thead><tr><th>突破日</th><th>行业</th><th>突破涨幅(量比)</th><th>T+3收益</th><th>T+5收益</th><th>交割判定</th></tr></thead>
        <tbody>${caseRows || '<tr><td colspan="6" style="text-align:center;color:var(--muted);">近期无放量突破记录</td></tr>'}</tbody>
      </table>
    </div>
  `;

  // 3) Volume-Price Anomaly Divergence Radar + Wyckoff Scatter
  const vp = tf.volume_price_divergence || {};
  const vpPill = document.getElementById("vpVerdictPill");
  vpPill.className = `kpi-pill ${vp.verdict_cls || "neutral"}`;
  vpPill.textContent = vp.verdict || "量价常态";
  document.getElementById("vpSummary").textContent = vp.summary || "";

  const stList = vp.high_vol_stalling || [];
  const sbList = vp.low_vol_stabilizing || [];
  document.getElementById("cntVpStall").textContent = stList.length;
  document.getElementById("cntVpStab").textContent = sbList.length;

  document.getElementById("vpStallList").innerHTML = stList.length
    ? stList.map(x => `
        <div class="feel-item" onclick="openSectorModal('${x.sector}')">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
            <b>${x.sector}</b>
            <span class="kpi-pill warning" style="font-size:10.5px;">${x.sub_tag}</span>
          </div>
          <div style="font-size:11.5px;margin-top:3px;font-variant-numeric:tabular-nums;">
            量比 <b class="up">${x.rvol_1_20}x</b> · 当日 <b class="${clsNum(x.ret_1d)}">${fmtPct(x.ret_1d)}</b> · 上影线 <b>${x.upper_wick_pct}%</b>
          </div>
          <div class="wick-bar" title="上影线占全天振幅 ${x.upper_wick_pct}%"><div class="wick-bar-fill" style="width:${x.upper_wick_pct}%;"></div></div>
          <div style="font-size:11.2px;color:#a9b9d4;margin-top:4px;line-height:1.4;">${x.reason}</div>
        </div>
      `).join("")
    : `<div class="empty-msg">今日无严格触发的高位放量滞涨/长上影派发行业</div>`;

  document.getElementById("vpStabList").innerHTML = sbList.length
    ? sbList.map(x => `
        <div class="feel-item" onclick="openSectorModal('${x.sector}')">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
            <b>${x.sector}</b>
            <span class="kpi-pill cool" style="font-size:10.5px;">${x.sub_tag}</span>
          </div>
          <div style="font-size:11.5px;margin-top:3px;font-variant-numeric:tabular-nums;">
            量比 <b style="color:#60a5fa;">${x.rvol_1_20}x</b> (5D ${x.rvol_5_20}x) · 超额 <b class="up">${fmtPct(x.excess_1d)}</b>
          </div>
          <div style="font-size:11.2px;color:#a9b9d4;margin-top:4px;line-height:1.4;">${x.reason}</div>
        </div>
      `).join("")
    : `<div class="empty-msg">今日无严格触发的低位缩量抗跌/地量惜售行业</div>`;

  const btVp = vp.backtest || {};
  const btVpHtml = btVp.available
    ? `<div class="bt-callout">🔬 <b>历史零未来函数回测：</b>「放量滞涨/受阻」触发 ${(btVp.stalling || {}).count || 0} 次，后5日均超额 <b>${fmtPct((btVp.stalling || {}).avg_excess_5d)}</b>（跑输基准率 <b>${(btVp.stalling || {}).underperform_rate_5d ?? "--"}%</b>）；「低位缩量抗跌」触发 ${(btVp.stabilizing || {}).count || 0} 次，后20日均超额 <b class="up">${fmtPct((btVp.stabilizing || {}).avg_excess_20d)}</b>。</div>`
    : "";
  document.getElementById("vpFormulaDrawer").innerHTML = `
    <div class="meth-item">
      <div class="m-name">🔴 高位/脉冲「放量滞涨 & 长上影派发」判定公式</div>
      <div class="m-formula">${vp.formula_stalling || "--"}</div>
    </div>
    <div class="meth-item">
      <div class="m-name">🟢 低位「缩量抗跌 & 抛压枯竭」判定公式</div>
      <div class="m-formula">${vp.formula_stabilizing || "--"}</div>
    </div>
    ${btVpHtml}
  `;

  // Wyckoff Effort-vs-Result Scatter
  const pts = vp.scatter || [];
  const VP_COLORS = {
    stalling: "#f59e0b",
    stabilizing: "#38bdf8",
    thrust: "#ef5350",
    churn_weak: "#fb923c",
    quiet_firm: "#2dd4bf",
    quiet_bleed: "#64748b",
  };
  vpScatterChart.setOption({
    grid: { left: 48, right: 24, top: 26, bottom: 38 },
    xAxis: {
      name: "量能强度 RVOL (倍)", nameLocation: "middle", nameGap: 24, nameTextStyle: { color: "#8b9bb8", fontSize: 11.5 },
      scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } }
    },
    yAxis: {
      name: "5日涨跌幅 (%)", nameTextStyle: { color: "#8b9bb8", fontSize: 11.5 },
      scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } }
    },
    tooltip: {
      backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 },
      formatter: (p) => {
        const d = p.data.raw;
        if (!d) return "";
        return `<b>${d.sector}</b> [${d.zone_cn}]<br/>当日量比: <b>${d.rvol_1d}x</b> · 5日量比: <b>${d.rvol_5d}x</b><br/>当日: <b>${fmtPct(d.ret_1d)}</b> (超额 ${fmtPct(d.excess_1d)}) · 5日: <b>${fmtPct(d.ret_5d)}</b><br/>60日位置: <b>${d.pos_60d}%</b> · 拥挤度: <b>${d.crowding_pct}%</b> · 上影线: <b>${d.upper_wick_pct}%</b>`;
      }
    },
    series: [{
      type: "scatter",
      data: pts.map(d => {
        const isAlert = d.zone === "stalling" || d.zone === "stabilizing";
        return {
          name: d.sector,
          value: [d.rvol, d.ret_5d],
          raw: d,
          symbolSize: isAlert ? 16 : 9,
          itemStyle: {
            color: VP_COLORS[d.zone] || "#94a3b8",
            borderColor: isAlert ? "#fff" : "#0b0f19",
            borderWidth: isAlert ? 2 : 1,
            opacity: isAlert ? 1.0 : 0.72,
          },
          label: {
            show: isAlert || pts.length <= 32,
            position: "top",
            formatter: d.sector,
            color: isAlert ? "#f8fafc" : "#94a3b8",
            fontWeight: isAlert ? 700 : 400,
            fontSize: isAlert ? 11.5 : 10,
          }
        };
      }),
      markLine: {
        silent: true, symbol: "none",
        lineStyle: { color: "#475569", type: "dashed", width: 1.1 },
        data: [
          { xAxis: 1.0, label: { formatter: "1.0x 均量线", color: "#94a3b8", fontSize: 10 } },
          { yAxis: 0.0, label: { formatter: "0% 涨跌线", color: "#94a3b8", fontSize: 10 } }
        ]
      }
    }]
  }, true);
}
vpScatterChart.on("click", (params) => {
  if (params.data && params.data.raw) openSectorModal(params.data.raw.sector);
});

function renderTable() {
  const u = getUniverseData();
  const cols = u.isSw
    ? [
        ["sector", "申万行业"], ["quadrant", "RRG象限"], ["ret_1d", "当日%"], ["ret_5d", "5日%"], ["ret_20d", "20日%"],
        ["ret_60d", "60日%"], ["excess_20d", "20日超额"], ["down_day_excess", "大跌均超额"], ["rs_ratio", "RS强弱"], ["rs_mom", "RS动量"],
        ["crowding_pct", "拥挤度"], ["rvol_5_20", "5日放量"], ["dist_ma60", "距MA60"], ["pe_ttm", "PE(TTM)"], ["pb", "PB"], ["div_yield", "股息率%"]
      ]
    : [
        ["sector", "同花顺行业"], ["quadrant", "RRG象限"], ["ret_1d", "当日%"], ["ret_5d", "5日%"], ["ret_20d", "20日%"],
        ["ret_60d", "60日%"], ["excess_20d", "20日超额"], ["down_day_excess", "大跌均超额"], ["rs_ratio", "RS强弱"], ["rs_mom", "RS动量"],
        ["crowding_pct", "拥挤度"], ["rvol_5_20", "5日放量"], ["dist_ma60", "距MA60"], ["amount_yi", "成交额(亿)"], ["intra_breadth", "内部涨比"], ["lead_stock", "领涨股"]
      ];

  document.getElementById("sectorTableHead").innerHTML = cols.map(([c, label]) => {
    const arrow = tableSort.col === c ? (tableSort.asc ? " ↑" : " ↓") : "";
    return `<th data-col="${c}">${label}${arrow}</th>`;
  }).join("");

  document.querySelectorAll("#sectorTableHead th").forEach(th => {
    th.onclick = () => {
      const col = th.dataset.col;
      if (tableSort.col === col) tableSort.asc = !tableSort.asc;
      else { tableSort.col = col; tableSort.asc = false; }
      renderTable();
    };
  });

  let rows = u.sectors.filter(s => {
    if (tableQuad !== "ALL" && s.quadrant !== tableQuad) return false;
    if (tableQuery) {
      const q = tableQuery.toLowerCase();
      if (!s.sector.toLowerCase().includes(q) && !(s.lead_stock || "").toLowerCase().includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    const va = a[tableSort.col], vb = b[tableSort.col];
    if (typeof va === "string") return tableSort.asc ? va.localeCompare(vb) : vb.localeCompare(va);
    const na = va ?? -99999, nb = vb ?? -99999;
    return tableSort.asc ? na - nb : nb - na;
  });

  document.querySelector("#sectorTable tbody").innerHTML = rows.map(s => {
    const sigHtml = s.signal_tags.map(t => `<span class="tag tag-sig">${t}</span>`).join("");
    const feelBadges = [];
    if (s.down_day_role === "🌟 低位逆势潜龙") feelBadges.push(`<span class="tag tag-Leading">🌟潜龙</span>`);
    if (s.vp_tag) feelBadges.push(`<span class="tag ${s.vp_cls === 'warning' ? 'tag-Weakening' : 'tag-Improving'}">${s.vp_tag}</span>`);
    const tailCols = u.isSw
      ? `<td>${s.pe_ttm ?? "--"}</td><td>${s.pb ?? "--"}</td><td>${s.div_yield !== null ? s.div_yield + "%" : "--"}</td>`
      : `<td>${s.amount_yi}</td><td>${s.intra_breadth}%</td><td>${s.lead_stock || "--"} <span class="${clsNum(s.lead_stock_pct)}">${fmtPct(s.lead_stock_pct)}</span></td>`;
    return `
      <tr style="cursor:pointer;" onclick="openSectorModal('${s.sector}')">
        <td><b>${s.sector}</b> ${sigHtml}${feelBadges.join("")}</td>
        <td><span class="tag tag-${s.quadrant}">${s.quadrant_cn}</span></td>
        <td class="${clsNum(s.ret_1d)}">${fmtPct(s.ret_1d)}</td>
        <td class="${clsNum(s.ret_5d)}">${fmtPct(s.ret_5d)}</td>
        <td class="${clsNum(s.ret_20d)}"><b>${fmtPct(s.ret_20d)}</b></td>
        <td class="${clsNum(s.ret_60d)}">${fmtPct(s.ret_60d)}</td>
        <td class="${clsNum(s.excess_20d)}">${fmtPct(s.excess_20d)}</td>
        <td class="${clsNum(s.down_day_excess)}">${fmtPct(s.down_day_excess)}</td>
        <td>${s.rs_ratio}</td>
        <td class="${s.rs_mom >= 100 ? 'up' : 'down'}">${s.rs_mom}</td>
        <td class="${s.crowding_pct >= 85 ? 'amber' : ''}">${s.crowding_pct}%</td>
        <td class="${s.rvol_5_20 >= 1.2 ? 'up' : ''}">${s.rvol_5_20}x</td>
        <td class="${clsNum(s.dist_ma60)}">${fmtPct(s.dist_ma60)}</td>
        ${tailCols}
      </tr>`;
  }).join("");
}

function renderUniverseAll() {
  const u = getUniverseData();
  document.getElementById("quadSummaryTitle").textContent = u.isSw ? "申万31行业" : "同花顺90行业";
  document.getElementById("quadBar").innerHTML = `
    <div><span class="tag tag-Leading">领涨</span> <b>${u.quads.Leading}</b></div>
    <div><span class="tag tag-Improving">改善</span> <b>${u.quads.Improving}</b></div>
    <div><span class="tag tag-Weakening">转弱</span> <b>${u.quads.Weakening}</b></div>
    <div><span class="tag tag-Lagging">落后</span> <b>${u.quads.Lagging}</b></div>
  `;
  document.getElementById("radarTitle").textContent = `🎯 板块级别拐点雷达 — ${u.label}`;
  document.getElementById("heatmapTitle").textContent = `🔥 ${u.label}多维热力图（面积 = 成交额）`;
  document.getElementById("tableTitle").textContent = `📋 ${u.label}量化明细表`;

  // Render Top-Tier Hotspot Sectors
  const ttList = u.topTier || [];
  document.getElementById("topTierGrid").innerHTML = ttList.map(t => {
    const leaderHtml = u.isSw
      ? `<span>估值: PE <b>${t.pe_ttm ?? "--"}x</b> · 股息 <b>${t.div_yield ?? "--"}%</b></span><span class="tag tag-${t.quadrant}">${t.quadrant_cn}</span>`
      : `<span>龙头: <b>${t.lead_stock || "--"}</b> <span class="${clsNum(t.lead_ret_20d ?? t.lead_ret_1d)}">${t.lead_ret_20d !== null && t.lead_ret_20d !== undefined ? '20D ' + fmtPct(t.lead_ret_20d) : fmtPct(t.lead_ret_1d)}</span></span><span style="font-size:11px;font-weight:600;">${t.lead_resonance || t.quadrant_cn}</span>`;
    return `
      <div class="tt-card" onclick="openSectorModal('${t.sector}')">
        <div class="tt-top">
          <div class="tt-name"><span class="tt-rank">#${t.rank}</span>${t.sector}</div>
          <span class="kpi-pill ${t.tier_cls}">${t.tier}</span>
        </div>
        <div class="tt-heat-row">
          <span style="font-size:11px;color:var(--muted);">热度</span>
          <div class="tt-heat-bar"><div class="tt-heat-fill" style="width:${Math.min(100, t.heat_score)}%;"></div></div>
          <span class="tt-heat-num">${t.heat_score}分</span>
        </div>
        <div class="tt-dur-row">
          <span>⏱ 持续 <b>${t.duration_days}</b> 天 · 近20日跑赢 <b>${t.beat_days_20d}</b> 天</span>
          <span class="kpi-pill ${t.stage_cls}" style="font-size:10.5px;">${t.stage}</span>
        </div>
        <div class="tt-metrics">
          <span>5D <b class="${clsNum(t.ret_5d)}">${fmtPct(t.ret_5d)}</b></span>
          <span>20D <b class="${clsNum(t.ret_20d)}">${fmtPct(t.ret_20d)}</b></span>
          <span>拥挤 <b class="${t.crowding_pct >= 85 ? 'amber' : ''}">${t.crowding_pct}%</b></span>
          <span>额 <b>${t.amount_yi}亿</b></span>
        </div>
        <div class="tt-leader">${leaderHtml}</div>
      </div>
    `;
  }).join("");

  const ub = u.unifiedBoard || {};
  renderRadarCol("listBottom", "cntBottom", ub.launch || u.signals.bottom_breakout || []);
  renderRadarCol("listAccel", "cntAccel", ub.leading || u.signals.trend_acceleration || []);
  renderRadarCol("listCrowd", "cntCrowd", ub.warning || u.signals.crowding_warning || []);
  renderRadarCol("listBreak", "cntBreak", ub.avoid || u.signals.trend_breakdown || []);

  renderTraderFeel();
  renderHeatmap(currentMetric);
  renderRRG(currentRrgFilter);
  renderTable();
}

// Historical Charts (Market + Macro)
const h = m.history;
const bt = DATA.backtest || {};
const mktPoints = (bt.market_events || [])
  .filter(e => h.dates.includes(e.date))
  .map(e => ({
    name: e.label,
    coord: [e.date, e.bench_close],
    value: e.kind === "mkt_up" ? "▲" : "▼",
    itemStyle: { color: e.kind === "mkt_up" ? "#ef5350" : "#26a69a" },
    symbolSize: 32,
  }));

histChart.setOption({
  title: { text: "中证全指 × 行业宽度(>MA60) × 市场温度 + 历史拐点", textStyle: { color: "#cbd5e1", fontSize: 13 }, left: 8, top: 4 },
  tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 } },
  legend: { data: ["中证全指", "MA60", ">MA60行业%", "市场温度"], textStyle: { color: "#94a3b8", fontSize: 11 }, top: 28 },
  grid: { left: 52, right: 48, top: 62, bottom: 26 },
  xAxis: { type: "category", data: h.dates, axisLabel: { color: "#8b9bb8", fontSize: 10.5 }, axisLine: { lineStyle: { color: "#334155" } } },
  yAxis: [
    { type: "value", scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } } },
    { type: "value", min: 0, max: 100, axisLabel: { color: "#8b9bb8" }, splitLine: { show: false } }
  ],
  series: [
    { name: "中证全指", type: "line", data: h.bench_close, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#e2e8f0", width: 2 }, markPoint: { data: mktPoints } },
    { name: "MA60", type: "line", data: h.bench_ma60, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#f59e0b", width: 1.4, type: "dashed" } },
    { name: ">MA60行业%", type: "line", data: h.above_ma60_pct, yAxisIndex: 1, symbol: "none", lineStyle: { color: "#3b82f6", width: 1.6 }, areaStyle: { color: "rgba(59,130,246,0.10)" } },
    { name: "市场温度", type: "line", data: h.heat_score, yAxisIndex: 1, symbol: "none", lineStyle: { color: "#ef5350", width: 1.4 } }
  ]
});

macroChart.setOption({
  title: { text: "两融融资余额(亿) × 融资买入占成交比(%) × 南向净买额(亿)", textStyle: { color: "#cbd5e1", fontSize: 13 }, left: 8, top: 4 },
  tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 } },
  legend: { data: ["融资余额(亿)", "融资买入占比(%)", "南向净买(亿)"], textStyle: { color: "#94a3b8", fontSize: 11 }, top: 28 },
  grid: { left: 58, right: 48, top: 62, bottom: 26 },
  xAxis: { type: "category", data: h.dates, axisLabel: { color: "#8b9bb8", fontSize: 10.5 }, axisLine: { lineStyle: { color: "#334155" } } },
  yAxis: [
    { type: "value", scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } } },
    { type: "value", axisLabel: { color: "#8b9bb8" }, splitLine: { show: false } }
  ],
  series: [
    { name: "融资余额(亿)", type: "line", data: h.fin_balance, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#a855f7", width: 2 } },
    { name: "融资买入占比(%)", type: "line", data: h.fin_buy_ratio, yAxisIndex: 1, symbol: "none", lineStyle: { color: "#f59e0b", width: 1.5 } },
    {
      name: "南向净买(亿)", type: "bar", data: h.south_net_buy, yAxisIndex: 1,
      itemStyle: { color: (p) => ((p.value ?? 0) >= 0 ? "rgba(239,83,80,0.55)" : "rgba(38,166,154,0.55)") }
    }
  ]
});

// Backtest Panel
if (bt.available) {
  document.getElementById("btWindowHint").textContent =
    `回测区间：${bt.window_start} ~ ${bt.window_end}（共 ${bt.trading_days} 个交易日，同板块 15 日冷却去重）`;

  const sc = bt.sector_comparison || {};
  const btRows = [];
  ["bottom_breakout", "trend_acceleration", "crowding_warning", "trend_breakdown"].forEach(k => {
    const pair = sc[k] || {};
    ["v1", "v2"].forEach(ver => {
      const st = pair[ver] || {};
      const highlight = ver === "v2" ? 'style="background:rgba(59,130,246,0.06);"' : "";
      btRows.push(`
        <tr ${highlight}>
          <td>${ver === "v1" ? `<b>${SIG_CN_MAP[k]}</b>` : ""}</td>
          <td><span class="tag ${ver === 'v2' ? 'tag-Improving' : 'tag-miss'}">${ver.toUpperCase()}</span></td>
          <td>${st.count ?? 0}</td>
          <td class="${clsNum(st.avg_excess_5d)}">${fmtPct(st.avg_excess_5d)}</td>
          <td class="${clsNum(st.avg_ret_20d)}">${fmtPct(st.avg_ret_20d)}</td>
          <td class="${clsNum(st.avg_excess_20d)}"><b>${fmtPct(st.avg_excess_20d)}</b></td>
          <td><b>${st.win_excess_20d !== null && st.win_excess_20d !== undefined ? st.win_excess_20d + "%" : "--"}</b></td>
          <td class="${clsNum(st.avg_excess_60d)}">${fmtPct(st.avg_excess_60d)}</td>
          <td>${st.win_excess_60d !== null && st.win_excess_60d !== undefined ? st.win_excess_60d + "%" : "--"}</td>
        </tr>
      `);
    });
  });
  document.querySelector("#btSectorTable tbody").innerHTML = btRows.join("");

  const ms = bt.market_stats || {};
  const mu = ms.mkt_up || {};
  const md = ms.mkt_down || {};
  document.getElementById("btMarketSummary").innerHTML = `
    <div class="style-card">
      <div class="style-top"><b>🟢 大盘向上拐点</b><span class="radar-count">${mu.count ?? 0} 次</span></div>
      <div class="style-nums">
        <span>20D均值: <b class="${clsNum(mu.avg_20d)}">${fmtPct(mu.avg_20d)}</b></span>
        <span>20D胜率: <b>${mu.win_20d ?? "--"}%</b></span>
        <span>60D均值: <b class="${clsNum(mu.avg_60d)}">${fmtPct(mu.avg_60d)}</b></span>
      </div>
    </div>
    <div class="style-card">
      <div class="style-top"><b>🔴 大盘向下预警/破位</b><span class="radar-count">${md.count ?? 0} 次</span></div>
      <div class="style-nums">
        <span>20D均值: <b class="${clsNum(md.avg_20d)}">${fmtPct(md.avg_20d)}</b></span>
        <span>回撤命中: <b>${md.win_20d ?? "--"}%</b></span>
        <span>60D均值: <b class="${clsNum(md.avg_60d)}">${fmtPct(md.avg_60d)}</b></span>
      </div>
    </div>
  `;

  document.querySelector("#btCasesTable tbody").innerHTML = (bt.recent_v2_cases || []).map(c => `
    <tr>
      <td>${c.date}</td>
      <td><b>${c.sector}</b></td>
      <td>${SIG_CN_MAP[c.signal] || c.signal}</td>
      <td class="${clsNum(c.ret_20d)}">${fmtPct(c.ret_20d)}</td>
      <td class="${clsNum(c.excess_20d)}"><b>${fmtPct(c.excess_20d)}</b></td>
      <td><span class="tag ${c.hit_20d ? 'tag-hit' : 'tag-miss'}">${c.hit_20d ? "命中" : "未中"}</span></td>
    </tr>
  `).join("");
}

// Sector 90D Drilldown Modal
let modalPriceChart = null;
let modalRsChart = null;

window.openSectorModal = (secName) => {
  const u = getUniverseData();
  const s = u.sectors.find(x => x.sector === secName) || DATA.sectors.find(x => x.sector === secName);
  const hist = (u.histories && u.histories[secName]) || (DATA.sector_histories && DATA.sector_histories[secName]);
  if (!s || !hist) return;

  document.getElementById("modalTitle").textContent = `${s.sector} — 近 90 交易日趋势、相对强弱与拥挤度历史`;
  document.getElementById("modalSub").textContent =
    `RRG: ${s.quadrant_cn} (RS ${s.rs_ratio} / 动量 ${s.rs_mom}) · 20日 ${fmtPct(s.ret_20d)} · 60日 ${fmtPct(s.ret_60d)} · 当前拥挤度 ${s.crowding_pct}% 分位`;

  document.getElementById("sectorModal").classList.add("open");

  if (!modalPriceChart) modalPriceChart = echarts.init(document.getElementById("modalPriceChart"));
  if (!modalRsChart) modalRsChart = echarts.init(document.getElementById("modalRsChart"));

  const volData = (hist.amount_yi || []).map((v, idx) => ({
    value: v,
    itemStyle: {
      color: ((hist.ret_1d || [])[idx] ?? 0) >= 0 ? "rgba(239,83,80,0.38)" : "rgba(38,166,154,0.38)"
    }
  }));

  modalPriceChart.setOption({
    tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 } },
    legend: { data: ["收盘价", "MA20", "MA60", "成交额(亿)"], textStyle: { color: "#94a3b8", fontSize: 11 }, top: 0 },
    grid: { left: 54, right: 48, top: 30, bottom: 24 },
    xAxis: { type: "category", data: hist.dates, axisLabel: { color: "#8b9bb8", fontSize: 10.5 } },
    yAxis: [
      { type: "value", scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } } },
      { type: "value", min: 0, max: (ext) => Math.max(1, (ext.max || 1) * 3.2), axisLabel: { show: false }, splitLine: { show: false } }
    ],
    series: [
      { name: "收盘价", type: "line", data: hist.close, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#e2e8f0", width: 2 }, z: 4 },
      { name: "MA20", type: "line", data: hist.ma20, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#3b82f6", width: 1.4 }, z: 3 },
      { name: "MA60", type: "line", data: hist.ma60, yAxisIndex: 0, symbol: "none", lineStyle: { color: "#f59e0b", width: 1.5, type: "dashed" }, z: 3 },
      { name: "成交额(亿)", type: "bar", data: volData, yAxisIndex: 1, z: 1 }
    ]
  }, true);

  modalRsChart.setOption({
    tooltip: { trigger: "axis", backgroundColor: "#0f172a", borderColor: "#334155", textStyle: { color: "#e2e8f0", fontSize: 12 } },
    legend: { data: ["RS-Ratio (相对中证全指)", "拥挤度历史分位(%)"], textStyle: { color: "#94a3b8", fontSize: 11 }, top: 0 },
    grid: { left: 54, right: 48, top: 30, bottom: 24 },
    xAxis: { type: "category", data: hist.dates, axisLabel: { color: "#8b9bb8", fontSize: 10.5 } },
    yAxis: [
      { type: "value", scale: true, axisLabel: { color: "#8b9bb8" }, splitLine: { lineStyle: { color: "#1c273d" } } },
      { type: "value", min: 0, max: 100, axisLabel: { color: "#8b9bb8" }, splitLine: { show: false } }
    ],
    series: [
      {
        name: "RS-Ratio (相对中证全指)", type: "line", data: hist.rs_ratio, yAxisIndex: 0, symbol: "none",
        lineStyle: { color: "#ef5350", width: 1.8 },
        markLine: { silent: true, symbol: "none", lineStyle: { color: "#64748b", type: "dashed" }, data: [{ yAxis: 100 }] }
      },
      {
        name: "拥挤度历史分位(%)", type: "line", data: hist.crowding_pct, yAxisIndex: 1, symbol: "none",
        lineStyle: { color: "#f59e0b", width: 1.5 }, areaStyle: { color: "rgba(245,158,11,0.12)" }
      }
    ]
  }, true);
  setTimeout(() => { modalPriceChart.resize(); modalRsChart.resize(); }, 50);

  const valExtra = s.pe_ttm !== null && s.pe_ttm !== undefined
    ? `<div class="modal-ev-item"><div class="k">申万官方估值</div><div class="v">PE ${s.pe_ttm}x · PB ${s.pb} · 股息 ${s.div_yield}%</div><div class="f">来源：申万一级行业 TTM 滚动估值口径</div></div>`
    : `<div class="modal-ev-item"><div class="k">行业内部一致性 & 龙头</div><div class="v">上涨占比 ${s.intra_breadth}% (${s.up_count}↑/${s.down_count}↓)</div><div class="f">领涨股：${s.lead_stock || "--"} (${fmtPct(s.lead_stock_pct)})；当日资金净流入 ${s.net_inflow} 亿</div></div>`;

  const lb = s.latest_breakout;
  const brkTxt = lb
    ? `最近放量突破：${lb.date} (+${lb.brk_ret_1d}%, ${lb.brk_rvol}x) → ${lb.outcome}`
    : "近25日未触发严格放量突破";
  const vpTxt = s.vp_tag ? `${s.vp_tag}（当日量比 ${s.rvol_1_20}x · 上影线 ${s.upper_wick_pct ?? 0}%）` : `量价常态（当日量比 ${s.rvol_1_20}x · 上影线 ${s.upper_wick_pct ?? 0}%）`;

  document.getElementById("modalEvidence").innerHTML = `
    <div style="font-weight:700;color:#93c5fd;">📐 「${s.sector}」基础数据、盘感行为与计算方式溯源</div>
    <div class="modal-ev-grid">
      <div class="modal-ev-item">
        <div class="k">RRG 相对强弱 & 动量</div>
        <div class="v">${s.quadrant_cn} · RS ${s.rs_ratio} / 动量 ${s.rs_mom}</div>
        <div class="f">RS_raw=100×行业/中证全指；RS-Ratio=100×EMA10/EMA40；RS-Mom=100×RS-Ratio(t)/RS-Ratio(t-10)</div>
      </div>
      <div class="modal-ev-item">
        <div class="k">交易拥挤度历史分位</div>
        <div class="v">${s.crowding_pct}% 分位 (成交占比 ${s.turnover_share}%)</div>
        <div class="f">行业5日均成交额 / 全市场行业5日总成交额，在过去252交易日中的百分位</div>
      </div>
      <div class="modal-ev-item">
        <div class="k">中期趋势与量能结构</div>
        <div class="v">距MA20 ${fmtPct(s.dist_ma20)} · 距MA60 ${fmtPct(s.dist_ma60)}</div>
        <div class="f">60日价格区间位置 ${s.pos_60d}%；5日放量比 RVOL = 5日均额/20日均额 = ${s.rvol_5_20}x</div>
      </div>
      ${valExtra}
      <div class="modal-ev-item">
        <div class="k">🛡️ 大跌日逆势抗跌表现</div>
        <div class="v">${fmtPct(s.down_day_excess)} (${s.down_day_buck_str || "--"})</div>
        <div class="f">定性：${s.down_day_role || "--"}；公式：近期大盘跌幅≤-0.8%交易日中 Mean(板块当日% - 基准当日%)</div>
      </div>
      <div class="modal-ev-item">
        <div class="k">⚖️ 量价努力结果 & 近期突破</div>
        <div class="v">${vpTxt}</div>
        <div class="f">${s.vp_detail ? s.vp_detail + "；" : ""}${brkTxt}</div>
      </div>
    </div>
  `;
};

window.closeModal = () => document.getElementById("sectorModal").classList.remove("open");

// Controls
document.querySelectorAll("#universeBar .u-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#universeBar .u-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    UNIVERSE = btn.dataset.u;
    renderUniverseAll();
  });
});
document.querySelectorAll("#ddrFilterBtns .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#ddrFilterBtns .btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentDdrMode = btn.dataset.mode;
    renderTraderFeel();
  });
});
document.querySelectorAll("#heatmapMetricBtns .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#heatmapMetricBtns .btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderHeatmap(btn.dataset.metric);
  });
});
document.querySelectorAll("#rrgFilterBtns .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#rrgFilterBtns .btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    renderRRG(btn.dataset.filter);
  });
});
document.querySelectorAll("#tableQuadBtns .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#tableQuadBtns .btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    tableQuad = btn.dataset.q;
    renderTable();
  });
});
document.getElementById("secSearch").addEventListener("input", (e) => {
  tableQuery = e.target.value.trim();
  renderTable();
});

document.querySelectorAll("#supportTabs .stab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#supportTabs .stab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".stab-pane").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    const pane = document.getElementById(`pane-${btn.dataset.tab}`);
    if (pane) pane.classList.add("active");
    setTimeout(() => {
      heatmapChart.resize(); rrgChart.resize(); histChart.resize(); macroChart.resize();
      gaugeChart.resize(); brkGaugeChart.resize(); brkHistChart.resize(); vpScatterChart.resize();
    }, 35);
  });
});

renderUniverseAll();

window.addEventListener("resize", () => {
  gaugeChart.resize(); heatmapChart.resize(); rrgChart.resize(); histChart.resize(); macroChart.resize();
  brkGaugeChart.resize(); brkHistChart.resize(); vpScatterChart.resize();
  if (modalPriceChart) modalPriceChart.resize();
  if (modalRsChart) modalRsChart.resize();
  if (kpiHistoryChart) kpiHistoryChart.resize();
});
</script>
</body>
</html>
"""
