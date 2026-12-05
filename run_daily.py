#!/usr/bin/env python3
"""Daily A-Share Market Heatmap, Dual-Lens Sector Rotation & Backtest Dashboard runner.

Usage:
    .venv/bin/python run_daily.py                # Update all data incrementally & generate dashboard
    .venv/bin/python run_daily.py --skip-fetch   # Regenerate dashboard & backtest from SQLite cache
    .venv/bin/python run_daily.py --open         # Open latest.html in browser after generation
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path

from src.analytics import extract_priority_leader_names, run_full_analysis
from src.config import DB_PATH, DEFAULT_LOOKBACK_CALENDAR_DAYS, OUTPUT_DIR
from src.dashboard import generate_dashboard
from src.database import MarketDatabase
from src.fetcher import fetch_leader_stocks_history, update_all_data
from src.hub_client import MarketHubClient, RemoteHubDataSource


def main() -> int:
    parser = argparse.ArgumentParser(
        description="A股中长线板块轮动与拐点雷达 v2 — 每日收盘更新、历史回测与网页生成"
    )
    parser.add_argument(
        "--skip-fetch",
        action="store_true",
        help="跳过网络抓取，直接从本地 SQLite 缓存重新计算并生成 Dashboard",
    )
    parser.add_argument(
        "--from-hub",
        action="store_true",
        help="强制从国内 VPS 行情数据中心按需 API 取数（当环境变量已配置 MARKET_HUB_URL 时默认开启）",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="强制使用本地抓取/本地 SQLite，忽略环境变量 MARKET_HUB_URL",
    )
    parser.add_argument(
        "--hub-url",
        type=str,
        default=None,
        help="国内 VPS 行情中心地址，例如 http://100.x.y.z:8765",
    )
    parser.add_argument(
        "--hub-key",
        type=str,
        default=None,
        help="国内 VPS 行情中心 API Key（也可通过环境变量 MARKET_HUB_API_KEY 设置）",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_LOOKBACK_CALENDAR_DAYS,
        help=f"首次拉取的历史回溯自然日天数（默认 {DEFAULT_LOOKBACK_CALENDAR_DAYS} 天）",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="生成后自动在默认浏览器中打开最新 Dashboard",
    )
    args = parser.parse_args()

    use_hub = (
        args.from_hub
        or bool(args.hub_url)
        or (not args.local and not args.skip_fetch and bool(os.environ.get("MARKET_HUB_URL", "").strip()))
    )

    if use_hub:
        client = MarketHubClient(base_url=args.hub_url, api_key=args.hub_key)
        print(f"[Main] Querying Aliyun Data Hub API on demand ({client.base_url}, lookback={args.days}d)...")
        db = RemoteHubDataSource(client, lookback_days=args.days)
        prelim = run_full_analysis(db, include_backtest=False)
        leader_names = extract_priority_leader_names(prelim)
        ok_leaders = db.prefetch_leaders(leader_names, days=120)
        print(f"[Main] Fetched {ok_leaders}/{len(leader_names)} leader stocks via Hub API (zero local DB copy).")
    else:
        db = MarketDatabase()
        if not args.skip_fetch:
            trade_date = update_all_data(db, lookback_days=args.days)
            # First pass (without backtest) to identify priority leader stocks for resonance analysis
            prelim = run_full_analysis(db, include_backtest=False)
            leader_names = extract_priority_leader_names(prelim)
            fetch_leader_stocks_history(db, leader_names, trade_date)
            print(f"[Main] Data update complete for trade_date={trade_date}")
        else:
            print("[Main] --skip-fetch enabled, using local SQLite cache.")

    print("[Main] Computing dual-lens analytics, leader resonance & historical backtest...")
    payload = run_full_analysis(db, include_backtest=True)

    dated_path, latest_path = generate_dashboard(payload, output_dir=OUTPUT_DIR)

    # Save compact summary JSON (excluding bulky per-sector 90D history arrays)
    summary_copy = {k: v for k, v in payload.items() if k not in ("sector_histories", "sw_histories")}
    json_path = Path(OUTPUT_DIR) / f"summary_{payload['trade_date']}.json"
    json_path.write_text(json.dumps(summary_copy, ensure_ascii=False, indent=2), encoding="utf-8")

    # Terminal summary
    m = payload["market"]
    mac = m.get("macro", {})
    sigs = payload["sector_signals"]
    sw_sigs = payload["sw_signals"]
    bt = payload.get("backtest", {})

    print("\n" + "=" * 70)
    print(f"📊 A股收盘复盘摘要 ({payload['trade_date']})")
    print(f"   市场状态：{m['regime_tag']} | 温度：{m['heat_score']} ({m['heat_zone']}, 5日{m['heat_delta_5d']:+.1f})")
    print(f"   两市成交：{m['amount_yi']:.0f}亿 (RVOL {m['rvol_20']}x, 近1年{m['amount_pct_252']}%分位)")
    if mac.get("fin_balance") is not None:
        print(
            f"   两融杠杆：融资余额 {mac['fin_balance']:.0f}亿 (5日{mac['fin_balance_chg_5d']:+.0f}亿) | "
            f"买占比 {mac.get('fin_buy_ratio')}% | 担保比例 {mac.get('avg_guarantee_ratio')}%"
        )
    if mac.get("north_adv_ratio") is not None:
        print(
            f"   跨境资金：北向池涨比 {mac['north_adv_ratio']}% ({mac['north_up']}↑/{mac['north_down']}↓) | "
            f"南向今日 {mac.get('south_net_1d'):+.2f}亿 (20日 {mac.get('south_net_20d'):+.1f}亿)"
        )
    print("-" * 70)
    print(f"   [同花顺90] 🌱底部启动({len(sigs['bottom_breakout'])}): " + ", ".join(x["sector"] for x in sigs["bottom_breakout"][:6]))
    print(f"   [同花顺90] 🚀趋势加速({len(sigs['trend_acceleration'])}): " + ", ".join(x["sector"] for x in sigs["trend_acceleration"][:6]))
    print(f"   [同花顺90] ⚠️拥挤预警({len(sigs['crowding_warning'])}): " + ", ".join(x["sector"] for x in sigs["crowding_warning"][:6]))
    print(f"   [同花顺90] 📉破位转弱({len(sigs['trend_breakdown'])}): " + ", ".join(x["sector"] for x in sigs["trend_breakdown"][:6]))
    print(f"   [申万31]   🌱底部启动({len(sw_sigs['bottom_breakout'])}): " + ", ".join(x["sector"] for x in sw_sigs["bottom_breakout"][:6]))
    print(f"   [申万31]   ⚠️拥挤预警({len(sw_sigs['crowding_warning'])}): " + ", ".join(x["sector"] for x in sw_sigs["crowding_warning"][:6]))
    tf = payload.get("trader_feel", {})
    if tf.get("available"):
        ddr = tf.get("down_day_resilience", {})
        brk = tf.get("breakout_thermometer", {})
        vp = tf.get("volume_price_divergence", {})
        print("-" * 70)
        print(
            f"   🦅 [盘感量化] 🌡️突破温度计：{brk.get('score')}分 ({brk.get('zone')}) | "
            f"假突破率 {brk.get('false_breakout_rate')}% | 5D胜率 {brk.get('win_rate_5d')}% (n={brk.get('sample_5d')})"
        )
        print(
            f"   🦅 [盘感量化] 🛡️大跌低位潜龙({ddr.get('down_day_count')}次大跌)："
            + ", ".join(f"{x['sector']}({x['avg_excess']:+.2f}%)" for x in (ddr.get("leaders_offensive") or [])[:5])
        )
        print(
            "   🦅 [盘感量化] 🔴放量滞涨："
            + (", ".join(x["sector"] for x in (vp.get("high_vol_stalling") or [])[:5]) or "无")
            + " | 🟢缩量抗跌："
            + (", ".join(x["sector"] for x in (vp.get("low_vol_stabilizing") or [])[:5]) or "无")
        )
    if bt.get("available"):
        print("-" * 70)
        print(f"   🔬 历史回测 ({bt['window_start']} ~ {bt['window_end']}, {bt['trading_days']} 交易日) — 20日超额收益 / 胜率:")
        for k, label in (
            ("bottom_breakout", "底部启动"),
            ("trend_acceleration", "趋势加速"),
            ("crowding_warning", "拥挤预警"),
            ("trend_breakdown", "破位转弱"),
        ):
            v1 = bt["sector_comparison"][k]["v1"]
            v2 = bt["sector_comparison"][k]["v2"]
            print(
                f"      {label}: v1({v1['count']}次, {v1['avg_excess_20d']}%, 胜率{v1['win_excess_20d']}%)  -->  "
                f"v2({v2['count']}次, {v2['avg_excess_20d']}%, 胜率{v2['win_excess_20d']}%)"
            )
    print("=" * 70)
    print(f"✅ Dashboard generated:\n   - {dated_path}\n   - {latest_path}")

    if args.open:
        webbrowser.open(latest_path.resolve().as_uri())

    return 0


if __name__ == "__main__":
    sys.exit(main())
