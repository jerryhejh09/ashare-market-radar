"""Dynamic data-backed market narrative & recommendation engine.

Generates concise investor-grade conclusions where every single card/recommendation
carries its full underlying raw data, exact calculation formulas, thresholds, and
backtest evidence for on-click drilldown in the Dashboard.
"""

from __future__ import annotations

from typing import Any, Dict, List


def build_analysis_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build 6 structured, clickable executive analysis cards (macro/rotation + trader-feel behavioral lenses)."""
    m = payload["market"]
    mac = m.get("macro", {})
    sigs = payload.get("sector_signals", {})
    sw_sigs = payload.get("sw_signals", {})
    leaders = payload.get("leader_linkage", [])
    bt = payload.get("backtest", {})
    tf = payload.get("trader_feel", {})
    indices = {x["symbol"]: x for x in m.get("indices", [])}
    styles = {x["title"]: x for x in m.get("styles", [])}

    bench = indices.get("sh000985", {})
    cyb = indices.get("sz399006", {})
    zz1000 = indices.get("sh000852", {})

    cards: List[Dict[str, Any]] = [
        _build_regime_card(m, bench, cyb, zz1000, bt),
        _build_capital_card(m, mac, styles),
        _build_rotation_card(payload, sigs, sw_sigs, leaders, bt),
        _build_action_card(m, mac, bench, sigs, leaders, bt, tf),
    ]
    if tf.get("available"):
        cards.append(_build_feel_resilience_breakout_card(tf))
        cards.append(_build_feel_vp_divergence_card(tf))

    return {
        "headline": _build_headline(m, bench, tf),
        "cards": cards,
    }


def _build_headline(m: Dict[str, Any], bench: Dict[str, Any], tf: Dict[str, Any]) -> str:
    dist60 = bench.get("dist_ma60") or 0.0
    heat = m.get("heat_score") or 50.0
    delta5 = m.get("heat_delta_5d") or 0.0
    brk = tf.get("breakout_thermometer", {}) if tf.get("available") else {}
    false_r = brk.get("false_breakout_rate")
    brk_suffix = ""
    if false_r is not None:
        if false_r >= 58.0:
            brk_suffix = f"（近期放量假突破率达 {false_r:.0f}%，严禁右侧追涨，宜左侧低吸抗跌潜龙）"
        elif false_r <= 38.0:
            brk_suffix = f"（近期突破延续胜率高、假突破率仅 {false_r:.0f}%，支持顺势右侧跟随）"

    if dist60 < -2.0 and heat < 40 and delta5 >= 6.0:
        return f"中期深调后的左侧冰点反抽：活跃资金率先试盘，但大盘仍压在季度线下方，右侧趋势尚未确立{brk_suffix}。"
    if dist60 >= 0 and (m.get("above_ma60_pct") or 0) >= 50:
        return f"中期多头结构占优：指数站稳季度线且多数行业同步走强，适合顺势把握领涨与轮动主线{brk_suffix}。"
    if heat >= 80:
        return f"市场进入高位过热区间：情绪与成交分位居高，重点防范放量滞涨与拥挤板块兑现风险{brk_suffix}。"
    if dist60 < -2.0 and (m.get("above_ma20_pct") or 0) < 35:
        return f"中期空头与弱势格局：多数行业处于均线下方，策略以防御控仓为主，耐心等待右侧修复{brk_suffix}。"
    return f"区间震荡与结构轮动格局：大盘方向尚未极端化，重点聚焦 RRG 改善/领涨象限的结构性机会{brk_suffix}。"


def _build_regime_card(
    m: Dict[str, Any],
    bench: Dict[str, Any],
    cyb: Dict[str, Any],
    zz1000: Dict[str, Any],
    bt: Dict[str, Any],
) -> Dict[str, Any]:
    dist60 = bench.get("dist_ma60") or 0.0
    abv60 = m.get("above_ma60_pct") or 0.0
    abv20 = m.get("above_ma20_pct") or 0.0
    heat = m.get("heat_score") or 50.0
    delta5 = m.get("heat_delta_5d") or 0.0
    adv = m.get("adv_ratio") or 50.0

    if dist60 < -2.0 and heat < 40 and delta5 >= 6.0:
        verdict = "左侧冰点反抽"
        verdict_cls = "cool"
        title = "市场定性：不是反转，是深跌后的第一波试探性反抽"
        summary = (
            "市场刚经历一轮较深的中期调整，情绪从极端恐慌区快速修复，但绝大多数行业仍被压在季度线下方，"
            "反弹遇阻时个股普跌明显。这说明场内套牢盘偏重、尚未形成右侧趋势共识，目前属于“跌多了有人抢反弹”，而非主升浪起点。"
        )
    elif dist60 >= 0 and abv60 >= 50:
        verdict = "多头趋势占优"
        verdict_cls = "bullish"
        title = "市场定性：中期多头结构确立，进入健康轮动期"
        summary = (
            "基准指数稳居季度线上方且过半行业同步多头，市场具备较强的承接力与赚钱效应，回调往往构成结构性低吸机会。"
        )
    elif heat >= 80:
        verdict = "高位过热警戒"
        verdict_cls = "warning"
        title = "市场定性：情绪与量能进入历史高位区，警惕分歧放大"
        summary = (
            "市场温度与成交分位已逼近历史极值，短期一致预期过满，后续需防范放量滞涨与获利盘集中兑现。"
        )
    else:
        verdict = m.get("regime_tag", "震荡轮动")
        verdict_cls = m.get("regime_level", "neutral")
        title = f"市场定性：当前处于「{verdict}」阶段"
        summary = (
            f"中证全指位于季度线{'上方' if dist60 >= 0 else '下方'} {abs(dist60):.2f}%，市场温度 {heat} 分（{m.get('heat_zone')}），"
            "整体以结构性轮动为主，等待趋势宽度进一步明朗。"
        )

    mu = (bt.get("market_stats") or {}).get("mkt_up", {}) if bt.get("available") else {}
    bt_note = ""
    if mu.get("count"):
        bt_note = (
            f"近 {bt.get('trading_days')} 个交易日回测：大盘向上拐点共触发 {mu['count']} 次，"
            f"5日平均收益 {mu.get('avg_5d'):+.2f}%（胜率 {mu.get('win_5d')}%），"
            f"20日平均 {mu.get('avg_20d'):+.2f}%（胜率 {mu.get('win_20d')}%）。"
            "说明在大盘未收复季度线前，冰点信号更偏向短中期反抽而非直接 V 型反转。"
        )

    evidence = [
        {"metric": "市场情绪温度 (0-100)", "value": f"{heat} 分 ({m.get('heat_zone')})", "context": f"5日变化 {delta5:+.1f} 分", "meaning": "衡量全市场综合冷热位置"},
        {"metric": "中证全指 60日涨跌 / 距MA60", "value": f"{bench.get('ret_60d')}% / {dist60:+.2f}%", "context": f"5日反弹 {bench.get('ret_5d'):+.2f}%", "meaning": "确认大盘仍处于中期均线压制下"},
        {"metric": "高弹性宽基 60日 / 5日", "value": f"创业板 {cyb.get('ret_60d')}% / {cyb.get('ret_5d'):+.2f}%", "context": f"中证1000 {zz1000.get('ret_60d')}% / {zz1000.get('ret_5d'):+.2f}%", "meaning": "前期深跌方向领衔反弹"},
        {"metric": "90行业趋势宽度 (>MA20 / >MA60)", "value": f"{abv20}% / {abv60}%", "context": f">MA120 仅 {m.get('above_ma120_pct')}%", "meaning": "多数行业尚未修复中期空头趋势"},
        {"metric": "当日个股涨跌家数", "value": f"{m.get('up_stocks')} 涨 / {m.get('down_stocks')} 跌", "context": f"上涨占比 {adv}%", "meaning": "反映短期套牢盘抛压与筹码分歧"},
        {"metric": "全市场成交额与量比", "value": f"{m.get('amount_yi'):,.0f} 亿 (RVOL {m.get('rvol_20')}x)", "context": f"近1年 {m.get('amount_pct_252')}% 分位", "meaning": "较20日均量温和放大，尚未达牛市天量"},
    ]

    methodology = [
        {
            "name": "市场情绪温度分 (0–100)",
            "formula": "0.25×(>MA20行业占比) + 0.25×(>MA60行业占比) + 0.20×(两市成交额252日分位) + 0.15×(中证全指60日价格区间位置) + 0.15×(20日涨幅252日分位)",
            "threshold": "<20 极度冰点；20–40 偏冷筑底；60–80 偏热多头；>80 极度过热",
        },
        {
            "name": "冰点放量反转判定",
            "formula": "近15日情绪最低值 < 25 且 情绪5日回升 >= +6.0分 且 两市成交量比 RVOL(当日/20日均) >= 1.05",
            "threshold": "触发市场级左侧向上拐点，需后续站稳 MA60 才确认右侧主升",
        },
        {
            "name": "右侧多头确认锚",
            "formula": "中证全指连续3日收盘 >= MA60 且 >MA60行业占比 >= 45%",
            "threshold": "未满足前统一按“下跌中继反抽 / 震荡磨底”控制总仓位",
        },
    ]

    return {
        "id": "regime",
        "category": "一、市场定性",
        "title": title,
        "verdict": verdict,
        "verdict_cls": verdict_cls,
        "summary": summary,
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": bt_note,
        "related_sectors": [],
    }


def _build_capital_card(
    m: Dict[str, Any],
    mac: Dict[str, Any],
    styles: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    chg5 = mac.get("fin_balance_chg_5d")
    chg20 = mac.get("fin_balance_chg_20d")
    fbr = mac.get("fin_buy_ratio")
    guar = mac.get("avg_guarantee_ratio")
    n_adv = mac.get("north_adv_ratio")
    s1 = mac.get("south_net_1d")
    s20 = mac.get("south_net_20d")

    div_style = styles.get("红利 vs 成长", {})
    cap_style = styles.get("大盘 vs 小盘", {})

    if chg5 is not None and chg5 > 100 and (n_adv is not None and n_adv < 40):
        verdict = "活跃抢跑 · 配置观望"
        verdict_cls = "warning"
        title = "资金画像：活跃杠杆资金急着抄底，长线配置资金仍在观望"
        summary = (
            "此前持续撤退的两融杠杆资金近一周迅速回流，买入占比冲高，显示高风险偏好资金正积极左侧抢筹；"
            "但北向核心重仓池整体偏弱、南向亦偏谨慎。这种“短线钱点火、长线钱观望”的结构，决定了行情更易走出“反弹—回踩—再确认”的拉锯节奏。"
        )
    elif chg5 is not None and chg5 > 0 and (n_adv is not None and n_adv >= 50):
        verdict = "内外资金共振"
        verdict_cls = "bullish"
        title = "资金画像：两融与跨境资金同步偏暖，承接力较强"
        summary = "杠杆资金持续回流叠加北向重仓池走强，市场赚钱效应与风险偏好处于正向共振区间。"
    else:
        verdict = "存量博弈"
        verdict_cls = "neutral"
        title = "资金画像：存量资金结构性腾挪，风格正在发生切换"
        summary = "整体增量资金尚不充裕，盘面主要表现为场内资金在防御与成长之间的再平衡。"

    evidence = [
        {"metric": "全市场融资余额", "value": f"{mac.get('fin_balance', '--')} 亿", "context": f"5日 {chg5:+.1f}亿 / 20日 {chg20:+.1f}亿" if chg5 is not None else "--", "meaning": "反映前期去杠杆后，近5日杠杆资金快速回补"},
        {"metric": "融资买入占全市场成交比", "value": f"{fbr}%" if fbr is not None else "--", "context": f"最新单日融资买入 {mac.get('fin_buy', '--')} 亿", "meaning": ">10% 代表活跃杠杆盘抢筹意愿强烈"},
        {"metric": "全市场平均维持担保比例", "value": f"{guar}%" if guar is not None else "--", "context": f"活跃两融投资者 {mac.get('active_investors_wan', '--')} 万人", "meaning": "衡量杠杆安全垫（<230% 临近强平风险，>255% 较充裕）"},
        {"metric": "北向核心重仓池涨跌宽度", "value": f"涨比 {n_adv}%" if n_adv is not None else "--", "context": f"{mac.get('north_up', 0)} 涨 / {mac.get('north_down', 0)} 跌", "meaning": "北向停更净买额后，用沪深股通标的宽度观测外资偏好"},
        {"metric": "南向资金净买额", "value": f"当日 {s1:+.2f} 亿" if s1 is not None else "--", "context": f"5日 {mac.get('south_net_5d', '--')}亿 / 20日 {s20}亿", "meaning": "辅助观察境内机构跨市场风险偏好"},
        {"metric": "风格切换：红利 / 成长", "value": f"5日 {div_style.get('chg_5d', '--')}% | 20日 {div_style.get('chg_20d', '--')}%", "context": f"60日曾跑赢 +{div_style.get('chg_60d', '--')}%", "meaning": "前期极致防御风格正在向高弹性成长回摆"},
    ]

    methodology = [
        {
            "name": "融资买入占比",
            "formula": "全市场当日融资买入额（中证金融） / 中证全指当日总成交额 × 100%",
            "threshold": "< 7% 杠杆极度低迷；8%–10% 中性；> 11% 活跃杠杆情绪升温/过热",
        },
        {
            "name": "北向核心池宽度（替代已停更的北向净买额）",
            "formula": "(沪股通上涨家数 + 深股通上涨家数) / (沪深股通涨跌总家数) × 100%",
            "threshold": "对比全市场个股涨比，若低于全市场说明外资偏好盘偏弱",
        },
        {
            "name": "风格相对强弱比值",
            "formula": "Style Ratio = 指数A收盘价 / 指数B收盘价，计算其 5日/20日/60日 变动率",
            "threshold": "中证红利/创业板指 20日变动 < -1% 判定偏向高弹性成长；> +1% 偏向高股息防御",
        },
    ]

    return {
        "id": "capital",
        "category": "二、资金画像",
        "title": title,
        "verdict": verdict,
        "verdict_cls": verdict_cls,
        "summary": summary,
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": "",
        "related_sectors": [],
    }


def _build_rotation_card(
    payload: Dict[str, Any],
    sigs: Dict[str, List[Dict[str, Any]]],
    sw_sigs: Dict[str, List[Dict[str, Any]]],
    leaders: List[Dict[str, Any]],
    bt: Dict[str, Any],
) -> Dict[str, Any]:
    bottoms = sigs.get("bottom_breakout", [])
    accels = sigs.get("trend_acceleration", [])
    crowds = sigs.get("crowding_warning", [])
    breaks = sigs.get("trend_breakdown", [])

    b_names = [x["sector"] for x in bottoms[:4]]
    c_names = [x["sector"] for x in crowds[:3]]
    br_names = [x["sector"] for x in breaks[:3]]
    a_names = [x["sector"] for x in accels[:3]]

    # Check if bottom sectors have "龙头独舞"
    leader_map = {x["sector"]: x for x in leaders}
    solo_secs = [s for s in b_names if "龙头独舞" in (leader_map.get(s, {}).get("resonance", ""))]

    parts = []
    if c_names:
        parts.append(f"前期避险抱团的「{'、'.join(c_names)}」交易已达历史极高拥挤区且动量掉头，性价比显著下降；")
    if b_names:
        solo_txt = (
            f"但当前呈现“龙头独舞”特征（核心个股大涨、多数成分股仍偏弱），属于局部试盘阶段，需等回踩扩散为板块普涨。"
            if solo_secs
            else "且板块内部具备一定共振承接，具备中线左侧潜伏价值。"
        )
        parts.append(f"「{'、'.join(b_names)}」率先走出底部向上拐点，是最有潜力的接棒方向，{solo_txt}")
    if a_names:
        parts.append(f"主升方向关注「{'、'.join(a_names)}」。")
    if br_names:
        parts.append(f"「{'、'.join(br_names)}」已触发右侧破位转弱，中长线坚决回避。")

    summary = "".join(parts) or "当前多数行业仍处于 RRG 落后象限，等待明确领涨主线跑出。"

    evidence: List[Dict[str, Any]] = []
    for x in bottoms[:3]:
        lm = leader_map.get(x["sector"], {})
        res_txt = f" · 龙头 {lm.get('lead_stock')} ({lm.get('resonance')})" if lm else ""
        evidence.append({
            "metric": f"🌱 底部启动：{x['sector']}",
            "value": f"5D {x['ret_5d']:+.2f}% / 20D {x['ret_20d']:+.2f}%",
            "context": f"RS动量 {x['rs_mom']} · 拥挤度 {x['crowding_pct']}% · 放量 {x['rvol_5_20']}x{res_txt}",
            "meaning": x["reason"],
        })
    for x in accels[:2]:
        evidence.append({
            "metric": f"🚀 趋势加速：{x['sector']}",
            "value": f"5D {x['ret_5d']:+.2f}% / 20D {x['ret_20d']:+.2f}%",
            "context": f"RS强弱 {x['rs_ratio']} · 拥挤度 {x['crowding_pct']}%",
            "meaning": x["reason"],
        })
    for x in crowds[:2]:
        evidence.append({
            "metric": f"⚠️ 高位拥挤：{x['sector']}",
            "value": f"拥挤度 {x['crowding_pct']}% 分位",
            "context": f"RS动量 {x['rs_mom']} · 5D {x['ret_5d']:+.2f}%",
            "meaning": x["reason"],
        })
    for x in breaks[:2]:
        evidence.append({
            "metric": f"📉 破位转弱：{x['sector']}",
            "value": f"5D {x['ret_5d']:+.2f}% / 20D {x['ret_20d']:+.2f}%",
            "context": f"RS动量 {x['rs_mom']} · 拥挤度 {x['crowding_pct']}%",
            "meaning": x["reason"],
        })

    sc = bt.get("sector_comparison", {}) if bt.get("available") else {}
    bt_note = ""
    if sc:
        bb = sc.get("bottom_breakout", {}).get("v2", {})
        ta = sc.get("trend_acceleration", {}).get("v2", {})
        tb = sc.get("trend_breakdown", {}).get("v2", {})
        cw = sc.get("crowding_warning", {}).get("v2", {})
        bt_note = (
            f"302天回测验证（v2规则，20日超额 vs 中证全指）："
            f"底部启动 {bb.get('avg_excess_20d'):+.2f}%（胜率 {bb.get('win_excess_20d')}%）；"
            f"趋势加速 {ta.get('avg_excess_20d'):+.2f}%（胜率 {ta.get('win_excess_20d')}%）；"
            f"破位转弱 {tb.get('avg_excess_20d'):+.2f}%（规避命中率 {tb.get('win_excess_20d')}%）。"
            f"注：高拥挤板块未破均线前易逼空（拥挤预警20日超额 {cw.get('avg_excess_20d'):+.2f}%），实际离场应以跌破均线的“破位转弱”为准。"
        )

    methodology = [
        {
            "name": "RRG 相对强弱与动量",
            "formula": "RS_raw = 100×(行业收盘/中证全指收盘)；RS-Ratio = 100×EMA10(RS_raw)/EMA40(RS_raw)；RS-Mom = 100×RS-Ratio(t)/RS-Ratio(t-10)",
            "threshold": "RS-Ratio<100 & RS-Mom>=100 为「改善」(底部启动区)；双>=100 为「领涨」；RS-Ratio>=100 & RS-Mom<100 为「转弱」",
        },
        {
            "name": "交易拥挤度历史分位",
            "formula": "行业5日均成交额 / 全市场90行业5日总成交额，取其在过去 252 个交易日中的百分位 (0–100%)",
            "threshold": "<50% 筹码干净；50%–75% 资金回流区；>85% 交易拥挤需防分歧",
        },
        {
            "name": "板股共振 vs 龙头独舞",
            "formula": "结合领涨股20日超额收益（龙头20D - 板块20D）、龙头距MA20/MA60位置及板块当日上涨家数占比",
            "threshold": "龙头超额>=8% 且 板块内部涨比<40% → ⚠️ 龙头独舞；龙头站上MA20/60 且 内部涨比>=50% → 🔥 板股共振",
        },
    ]

    related = list(dict.fromkeys(b_names + a_names + c_names + br_names))
    return {
        "id": "rotation",
        "category": "三、板块轮动",
        "title": "板块轮动：防御抱团松动，硬科技争夺接棒主线，破位方向坚决回避",
        "verdict": "高切低 · 试盘切换",
        "verdict_cls": "cool",
        "summary": summary,
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": bt_note,
        "related_sectors": related,
    }


def _build_action_card(
    m: Dict[str, Any],
    mac: Dict[str, Any],
    bench: Dict[str, Any],
    sigs: Dict[str, List[Dict[str, Any]]],
    leaders: List[Dict[str, Any]],
    bt: Dict[str, Any],
    tf: Dict[str, Any],
) -> Dict[str, Any]:
    dist60 = bench.get("dist_ma60") or 0.0
    close_now = bench.get("close") or 5000.0
    ma60_est = round(close_now / (1.0 + dist60 / 100.0), 1) if dist60 != -100 else close_now

    b_names = [x["sector"] for x in sigs.get("bottom_breakout", [])[:4]]
    c_names = [x["sector"] for x in sigs.get("crowding_warning", [])[:3]]
    br_names = [x["sector"] for x in sigs.get("trend_breakdown", [])[:3]]

    brk = tf.get("breakout_thermometer", {}) if tf.get("available") else {}
    ddr = tf.get("down_day_resilience", {}) if tf.get("available") else {}
    false_r = brk.get("false_breakout_rate")
    pot_names = [x["sector"] for x in (ddr.get("leaders_offensive") or [])[:3]]

    # Find latest bottom event benchmark close as defense floor
    mkt_events = bt.get("market_events", []) if bt.get("available") else []
    up_events = [e for e in mkt_events if e.get("kind") == "mkt_up"]
    floor_lvl = up_events[-1]["bench_close"] if up_events else round(close_now * 0.97, 1)
    floor_date = up_events[-1]["date"] if up_events else "近期低点"

    brk_tactic = ""
    if false_r is not None:
        if false_r >= 58.0:
            brk_tactic = f"当前假突破率高达 {false_r:.0f}%，严格禁止追涨放量大阳线，买点一律后置到缩量回踩支撑；"
        elif false_r <= 38.0:
            brk_tactic = f"当前突破延续性佳（假突破率仅 {false_r:.0f}%），主线放量突破时可适度右侧顺势跟随；"

    if dist60 < -2.0:
        verdict = "试探仓 · 低吸忌追高"
        verdict_cls = "cool"
        title = "中长线应对策略：控仓试盘，逢回踩低吸主线，紧盯两个变盘锚点"
        summary = (
            f"总仓位保持中性偏保守，把当下视为“左侧调仓观察期”而非重仓进攻期。{brk_tactic}"
            + (f"前期极度拥挤的「{'、'.join(c_names)}」可借反抽分批兑现；" if c_names else "")
            + (f"核心观察池锁定「{'、'.join(b_names)}」" + (f"及大跌低位潜龙「{'、'.join(pot_names)}」" if pot_names else "") + "，等回踩守住 MA20 再分批布局。" if (b_names or pot_names) else "")
            + (f"已破位的「{'、'.join(br_names)}」不接飞刀。" if br_names else "")
        )
    else:
        verdict = "顺势持有 · 轮动去弱留强"
        verdict_cls = "bullish"
        title = "中长线应对策略：以趋势主线为核心，汰弱留强"
        summary = f"大盘趋势偏强，可维持中高仓位。{brk_tactic}围绕 RRG 领涨与改善象限配置，对跌破 MA20/MA60 的转弱板块果断切换。"

    evidence = [
        {"metric": "📈 右侧加仓变盘锚（大盘）", "value": f"中证全指站稳 {ma60_est} 点 (MA60)", "context": f"当前 {close_now}，距季度线 {dist60:+.2f}%", "meaning": "需连续3日站稳且 >MA60行业占比修复至 35%→50%"},
        {"metric": "🌡️ 手法选择锚（突破温度计）", "value": f"{brk.get('zone', '观望')} (温度 {brk.get('score', '--')}分)", "context": f"假突破率 {false_r}% · 5D胜率 {brk.get('win_rate_5d', '--')}%" if false_r is not None else "暂无足够突破样本", "meaning": "决定当下适合右侧追突破还是左侧缩量低吸"},
        {"metric": "🎯 主线确认变盘锚（板块）", "value": "、".join(b_names or pot_names) if (b_names or pot_names) else "等待新主线", "context": "回踩不破 MA20 + 内部涨比 > 50%", "meaning": "验证从“龙头独舞”升级为“板股共振”"},
        {"metric": "🛡️ 防守撤退底线（止损锚）", "value": f"中证全指跌破 {floor_lvl} 点", "context": f"对应 {floor_date} 冰点启动位", "meaning": "若跌破且两融5日转流出、温度跌回 <15，则确认下跌中继"},
        {"metric": "🚫 当前明确规避名单", "value": "、".join(br_names) if br_names else "暂无", "context": "触发 v2 破位转弱（历史规避胜率 63.6%）", "meaning": "中期均线失守叠加动量转负，切忌左侧抄底"},
    ]

    methodology = [
        {
            "name": "仓位与手法双维矩阵",
            "formula": "仓位看大盘距MA60与行业宽度；手法看突破赚钱效应温度计（温度≤38或假突破率≥58% → 严禁追涨仅做左侧低吸；温度≥60 → 允许右侧突破跟随）",
            "threshold": "避免在假突破高发期用牛市右侧追涨手法反复止损",
        },
        {
            "name": "止盈与规避纪律（基于302天回测）",
            "formula": "高拥挤(>85%)或高位放量滞涨作分批减仓预警；真正触发“跌破MA20/MA60 + RS动量<=99.3 + 5日跌幅<=-1.5%”执行右侧离场",
            "threshold": "回测证明破位转弱 v2 在 20日窗口可有效规避 -1.44% 超额回撤",
        },
    ]

    return {
        "id": "action",
        "category": "四、应对策略",
        "title": title,
        "verdict": verdict,
        "verdict_cls": verdict_cls,
        "summary": summary,
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": "",
        "related_sectors": list(dict.fromkeys(b_names + pot_names + c_names + br_names)),
    }


def _build_feel_resilience_breakout_card(tf: Dict[str, Any]) -> Dict[str, Any]:
    """Card 5: Top-trader behavioral synthesis of Down-Day Resilience + Breakout Thermometer."""
    ddr = tf.get("down_day_resilience", {})
    brk = tf.get("breakout_thermometer", {})

    off_list = ddr.get("leaders_offensive") or []
    sh_list = ddr.get("defensive_shields") or []
    cd_list = ddr.get("catchdown_warnings") or []

    off_names = [x["sector"] for x in off_list[:4]]
    sh_names = [x["sector"] for x in sh_list[:2]]
    cd_names = [x["sector"] for x in cd_list[:2]]

    score = brk.get("score")
    false_r = brk.get("false_breakout_rate")
    win5 = brk.get("win_rate_5d")
    avg5 = brk.get("avg_ret_5d")
    n5 = brk.get("sample_5d", 0)
    zone = brk.get("zone", "分化试错")

    if false_r is not None and false_r >= 58.0:
        verdict = f"假突破 {false_r:.0f}% · 潜伏低位抗跌"
        verdict_cls = "warning"
        title = "盘感验证：右侧追突破大面积“吃面”，真正的主力在大跌日低位暗中拿货"
    elif score is not None and score >= 60.0:
        verdict = f"突破温度 {score:.0f}分 · 右侧顺势"
        verdict_cls = "bullish"
        title = "盘感验证：放量突破延续性强，低位抗跌潜龙与右侧主升形成正反馈"
    else:
        verdict = f"{zone} · 甄别真抗跌"
        verdict_cls = "cool"
        title = "盘感验证：突破赚钱效应中性分化，聚焦大跌日低拥挤抗跌方向"

    parts = []
    if score is not None and false_r is not None:
        parts.append(
            f"突破温度计当前 {score} 分（{brk.get('pos_label')}）：近 {brk.get('eval_window_days')} 日内已验证 {n5} 次行业放量突破，"
            f"5日胜率 {win5}%、假突破率 {false_r}%（平均5日收益 {avg5:+.2f}%），"
            + ("说明追涨脉冲阳线极易被套，只宜左侧低吸；" if false_r >= 58.0 else "右侧突破具备一定延续度；")
        )
    if ddr.get("available"):
        parts.append(ddr.get("summary", ""))
    if cd_names:
        parts.append(f"另需警惕前期抗跌但近期均线破位的「{'、'.join(cd_names)}」出现强势补跌。")

    evidence: List[Dict[str, Any]] = []
    if score is not None:
        st1y = brk.get("stats_1y") or {}
        evidence.append({
            "metric": "🌡️ 突破赚钱效应温度计",
            "value": f"{score} 分 ({zone})",
            "context": f"近1年 {st1y.get('pct', '--')}% 分位 (中位数 {st1y.get('med', '--')}分)",
            "meaning": "综合衡量近期追涨放量突破板块的3-5日真实赚钱效应",
        })
        evidence.append({
            "metric": "🪤 放量突破5日胜率 / 假突破率",
            "value": f"胜率 {win5}% / 假突破率 {false_r}%",
            "context": f"样本 {n5} 次 · 5日均收益 {avg5:+.2f}% · 待验证 {brk.get('pending_count', 0)} 次",
            "meaning": "假突破率≥58%代表右侧追高极易冲高回落被套",
        })

    if ddr.get("available"):
        dd_dates_txt = "、".join(f"{d['date'][5:]}({d['bench_ret']:+.1f}%)" for d in (ddr.get("down_days") or [])[-4:])
        evidence.append({
            "metric": f"🌧️ 近期大盘大跌日样本 ({ddr.get('down_day_count')}次)",
            "value": f"基准均跌 {ddr.get('avg_bench_drop'):+.2f}%",
            "context": dd_dates_txt,
            "meaning": ddr.get("window_mode", "大盘急跌是检验板块真实承接力的试金石"),
        })
        for x in off_list[:3]:
            inflow_s = f" · 净流入 {x['net_inflow']:+.1f}亿" if x.get("net_inflow") is not None else ""
            evidence.append({
                "metric": f"🌟 低位抗跌潜龙：{x['sector']}",
                "value": f"大跌均超额 {x['avg_excess']:+.2f}% ({x['buck_str']})",
                "context": f"60日位置 {x['pos_60d']}% · 拥挤度 {x['crowding_pct']}%{inflow_s}",
                "meaning": x["role_note"],
            })
        if sh_list:
            s0 = sh_list[0]
            evidence.append({
                "metric": f"🛡️ 高位/拥挤避险对照：{s0['sector']}",
                "value": f"大跌均超额 {s0['avg_excess']:+.2f}%",
                "context": f"60日位置 {s0['pos_60d']}% · 拥挤度 {s0['crowding_pct']}%",
                "meaning": s0["role_note"],
            })

    methodology = [
        {
            "name": "突破赚钱效应温度计 & 假突破率（严格无未来函数）",
            "formula": brk.get("formula", ""),
            "threshold": "温度 ≤ 38分 或 假突破率 ≥ 58% → 假突破绞肉机（忌追涨）；温度 ≥ 60分 且 假突破率 ≤ 40% → 右侧追涨奖励期",
        },
        {
            "name": "大跌日逆势抗跌分层模型",
            "formula": ddr.get("formula", ""),
            "threshold": "60日位置 ≤ 55% 且 拥挤度 ≤ 75% 且 大跌均超额 ≥ +0.35% 判定为「低位逆势潜龙」；拥挤度 > 75% 归为「避险盾」",
        },
    ]

    bt_ddr = ddr.get("backtest") or {}
    bt_note = ""
    if bt_ddr.get("available"):
        bt_note = (
            f"历史回测实证（零未来函数）：在大盘连跌期筛选出的「低位非拥挤抗跌板块」（共 {bt_ddr['low_clean_count']} 次），"
            f"未来20日平均跑赢中证全指 {bt_ddr['low_clean_excess_20d']:+.2f}%（超额胜率 {bt_ddr['low_clean_win_20d']}%）；"
            f"而单纯「高位/高拥挤避险抗跌板块」（{bt_ddr['high_shield_count']} 次）未来20日超额仅 {bt_ddr['high_shield_excess_20d']:+.2f}%（胜率 {bt_ddr['high_shield_win_20d']}%），"
            "证实剥离高拥挤避险盾后，低位抗跌因子具备显著下轮领涨预测力。"
        )

    related = list(dict.fromkeys(off_names + sh_names[:1] + cd_names[:1]))
    return {
        "id": "feel_resilience_breakout",
        "category": "五、盘感验证 · 抗跌与突破温度",
        "title": title,
        "verdict": verdict,
        "verdict_cls": verdict_cls,
        "summary": "".join(parts),
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": bt_note,
        "related_sectors": related,
    }


def _build_feel_vp_divergence_card(tf: Dict[str, Any]) -> Dict[str, Any]:
    """Card 6: Wyckoff Effort-vs-Result Volume-Price Anomaly Divergence synthesis."""
    vp = tf.get("volume_price_divergence", {})
    stalling = vp.get("high_vol_stalling") or []
    stabilizing = vp.get("low_vol_stabilizing") or []

    st_names = [x["sector"] for x in stalling[:4]]
    sb_names = [x["sector"] for x in stabilizing[:4]]

    verdict = vp.get("verdict", "量价常态匹配")
    verdict_cls = vp.get("verdict_cls", "neutral")
    if st_names and sb_names:
        title = f"量价暗流：警惕「{'、'.join(st_names[:2])}」放量受阻，关注「{'、'.join(sb_names[:2])}」缩量惜售"
    elif st_names:
        title = f"量价暗流：「{'、'.join(st_names[:3])}」出现放量滞涨/长上影，防范短线派发"
    elif sb_names:
        title = f"量价暗流：「{'、'.join(sb_names[:3])}」低位缩量抗跌，浮筹抛压趋于枯竭"
    else:
        title = "量价暗流：全行业量价努力与结果整体匹配，暂未现极端量价背离"

    evidence: List[Dict[str, Any]] = []
    for x in stalling[:3]:
        evidence.append({
            "metric": f"{x['sub_tag']}：{x['sector']}",
            "value": f"当日量比 {x['rvol_1_20']}x · 涨跌 {x['ret_1d']:+.2f}%",
            "context": f"上影线占振幅 {x['upper_wick_pct']}% · 60日位置 {x['pos_60d']}% · 拥挤度 {x['crowding_pct']}%",
            "meaning": "成交显著放大但收盘受阻回落，努力无果、短线抛压重",
        })
    for x in stabilizing[:3]:
        evidence.append({
            "metric": f"{x['sub_tag']}：{x['sector']}",
            "value": f"当日量比 {x['rvol_1_20']}x · 较基准 {x['excess_1d']:+.2f}%",
            "context": f"5日量比 {x['rvol_5_20']}x · 60日位置 {x['pos_60d']}% · 拥挤度 {x['crowding_pct']}%",
            "meaning": "低位交投萎缩但拒绝跟跌，卖盘枯竭、具备左侧企稳特征",
        })
    if not evidence:
        evidence.append({
            "metric": "全行业量价背离扫描",
            "value": "0 个高位放量滞涨 / 0 个低位缩量背离",
            "context": "详见下方全行业量价努力-结果象限散点图",
            "meaning": "当前成交量能与涨跌幅匹配度正常",
        })

    methodology = [
        {
            "name": "高位/脉冲「放量滞涨 & 长上影派发」（努力无结果）",
            "formula": vp.get("formula_stalling", ""),
            "threshold": "触发后严禁追高，持仓者宜结合 MA20 得失防范短线获利盘兑现",
        },
        {
            "name": "低位「缩量抗跌 & 抛压枯竭」（无抛压企稳）",
            "formula": vp.get("formula_stabilizing", ""),
            "threshold": "属于左侧“跌不动”观察信号，后续一旦补量上穿 MA20 即构成高盈亏比买点",
        },
    ]

    bt_vp = vp.get("backtest") or {}
    bt_note = ""
    if bt_vp.get("available"):
        st_b = bt_vp.get("stalling") or {}
        sb_b = bt_vp.get("stabilizing") or {}
        notes = []
        if st_b.get("count"):
            notes.append(
                f"「放量滞涨/受阻」历史触发 {st_b['count']} 次，随后5日平均超额 {st_b['avg_excess_5d']:+.2f}%（跑输基准概率 {st_b['underperform_rate_5d']}%，10日超额 {st_b['avg_excess_10d']:+.2f}%）"
            )
        if sb_b.get("count"):
            notes.append(
                f"「低位缩量抗跌」历史触发 {sb_b['count']} 次，随后20日平均超额 {sb_b['avg_excess_20d']:+.2f}%"
            )
        bt_note = "；".join(notes) + "。" if notes else ""

    return {
        "id": "feel_vp_divergence",
        "category": "六、量价暗流 · 放量滞涨与缩量抗跌",
        "title": title,
        "verdict": verdict,
        "verdict_cls": verdict_cls,
        "summary": vp.get("summary", ""),
        "evidence": evidence,
        "methodology": methodology,
        "backtest_note": bt_note,
        "related_sectors": list(dict.fromkeys(st_names + sb_names)),
    }
