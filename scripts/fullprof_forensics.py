#!/usr/bin/env python3
"""Deep L3 + L4 forensics for full-profile-skill.

L3 (0 extra MCP calls):
  - 10-domain cross-consistency health check (expansion vs risk / IP vs business scale / bidding vs trade & brand / news vs risk / equity stability)
  - Key highlights & cross-domain watch alerts

L4 (optional cross-MCP probe via fullprof_cross_probe.py):
  - Group-level subsidiary/affiliate risk contagion & commercial bidding synergy.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _build_dry_run_group_probe(subject_name: str) -> Dict[str, Any]:
    short = subject_name[:6] if len(subject_name) > 6 else subject_name
    return {
        "probed_affiliates": 3,
        "contagion_alerts": 1,
        "synergy_active": 2,
        "affiliate_rows": [
            {
                "enterprise": f"{short}华东智能科技有限公司（样例控股子公司）",
                "relation": "对外投资/子公司",
                "ratio": "100%",
                "oper_status": "存续",
                "risk_score": "74",
                "risk_level": "中风险（样例）",
                "risk_flags": "被执行(1)、开庭(3)",
                "contagion_level": "中传导关注",
                "has_contagion": True,
                "bidding_total": 11,
                "latest_bid": "华东区域工业互联网平台实施项目（样例）",
                "synergy_tag": "商业招采活跃",
            },
            {
                "enterprise": f"{short}大数据研究院有限公司（样例子公司）",
                "relation": "对外投资/子公司",
                "ratio": "70%",
                "oper_status": "存续",
                "risk_score": "92",
                "risk_level": "低风险（样例）",
                "risk_flags": "暂无司法红线",
                "contagion_level": "暂未见司法红线",
                "has_contagion": False,
                "bidding_total": 6,
                "latest_bid": "政务数据治理咨询采购项目（样例）",
                "synergy_tag": "商业招采活跃",
            },
            {
                "enterprise": f"{short}创新投资合伙企业（样例关联方）",
                "relation": "机构股东/上层关联",
                "ratio": "15%",
                "oper_status": "存续",
                "risk_score": "95",
                "risk_level": "低风险（样例）",
                "risk_flags": "暂无司法红线",
                "contagion_level": "暂未见司法红线",
                "has_contagion": False,
                "bidding_total": 0,
                "latest_bid": "-",
                "synergy_tag": "暂无公开标讯",
            },
        ],
        "errors": [],
    }


def build_fullprof_forensics(
    report: Mapping[str, Any],
    *,
    model: Optional[Mapping[str, Any]] = None,
    probe_result: Optional[Mapping[str, Any]] = None,
    dry_run: bool = False,
    deep_probe_enabled: bool = True,
) -> Dict[str, Any]:
    """Compute L3 10-domain cross-consistency health check + L4 group contagion & commercial synergy."""
    subj = report.get("subject") or {}
    core = report.get("core_analysis") or {}
    ds = report.get("data_source") or {}
    canon = str(subj.get("enterprise") or subj.get("match_raw") or "目标企业")
    subject_resolved = bool(subj.get("resolved"))

    metrics_map = {str(m.get("label")): m.get("value") for m in (report.get("metrics") or []) if isinstance(m, Mapping)}
    risk_map = {str(r.get("风险维度")): _num(r.get("记录数")) or 0 for r in (core.get("fp_risk_dims") or []) if isinstance(r, Mapping)}

    inv_n = _num(metrics_map.get("对外投资"))
    pat_n = _num(metrics_map.get("专利数量"))
    tm_n = _num(metrics_map.get("商标数量"))
    bid_n = _num(metrics_map.get("招投标参与"))
    rec_n = _num(metrics_map.get("在招岗位"))
    fin_n = _num(metrics_map.get("融资轮次"))
    neg_n = _num(metrics_map.get("负面舆情"))
    kt_n = _num(metrics_map.get("开庭公告")) or risk_map.get("开庭公告", 0)
    xg_n = _num(metrics_map.get("限制高消费")) or risk_map.get("限制高消费", 0)
    pen_n = _num(metrics_map.get("行政处罚")) or risk_map.get("行政处罚", 0)
    anom_n = _num(metrics_map.get("经营异常")) or risk_map.get("经营异常", 0)

    op_kv = core.get("fp_operation") if isinstance(core.get("fp_operation"), Mapping) else {}
    base_kv = core.get("fp_base") if isinstance(core.get("fp_base"), Mapping) else {}
    staff_txt = str(op_kv.get("人员规模") or "-")
    turn_txt = str(op_kv.get("年营业额") or "-")
    reg_cap = str(base_kv.get("注册资本") or metrics_map.get("注册资本") or "-")

    # 1. 10-domain cross-consistency health check
    checks: List[Dict[str, str]] = []
    highlights: List[str] = []
    watch_alerts: List[str] = []

    # Check 1: Expansion vs Judicial Risk
    exp_signals = []
    if inv_n and inv_n >= 3:
        exp_signals.append(f"对外投资 {int(inv_n)} 家")
    if fin_n and fin_n >= 1:
        exp_signals.append(f"融资 {int(fin_n)} 轮")
    if rec_n and rec_n >= 10:
        exp_signals.append(f"在招 {int(rec_n)} 岗")
    risk_signals = []
    if xg_n and xg_n > 0:
        risk_signals.append(f"限高 {int(xg_n)} 条")
    if pen_n and pen_n > 0:
        risk_signals.append(f"行政处罚 {int(pen_n)} 条")
    if anom_n and anom_n > 0:
        risk_signals.append(f"经营异常 {int(anom_n)} 条")
    if kt_n and kt_n >= 5:
        risk_signals.append(f"开庭公告 {int(kt_n)} 条")

    if exp_signals and risk_signals:
        st1 = "扩张与风控悖论预警"
        watch_alerts.append(f"扩张与风险并存：{'/'.join(exp_signals)} 同时存在 {'/'.join(risk_signals)}，须重点核查履约与资金链压力。")
    elif risk_signals:
        st1 = "司法/合规风险需核验"
        watch_alerts.append(f"存在司法/合规暴露：{'、'.join(risk_signals)}，建议人工核验最新履行及整改状态。")
    elif exp_signals:
        st1 = "扩张信号与底盘一致"
        highlights.append(f"多维扩张信号（{'、'.join(exp_signals)}）且未检出限高/异常等硬性司法红线。")
    else:
        st1 = "基础平稳/样本有限"
    checks.append({
        "check_pair": "扩张动能 vs 司法风控",
        "evidence": f"扩张：{'、'.join(exp_signals) or '暂未见显著扩张'} ｜ 风控：{'、'.join(risk_signals) or '未见限高/处罚/异常红线'}",
        "status": st1,
    })

    # Check 2: IP vs Business Scale
    ip_txt = f"专利 {int(pat_n) if pat_n is not None else '-'} 件 / 商标 {int(tm_n) if tm_n is not None else '-'} 件"
    scale_txt = f"注册资本 {reg_cap} / 人员 {staff_txt} / 营收 {turn_txt}"
    if (pat_n or 0) >= 20 and (tm_n or 0) >= 10:
        st2 = "知产与品牌双轨并进"
        highlights.append(f"具备较厚知识产权基础（{ip_txt}），可结合有效期与权属进一步核验技术壁垒。")
    elif (pat_n or 0) == 0 and (tm_n or 0) == 0 and (pat_n is not None or tm_n is not None):
        st2 = "轻知产/渠道服务型特征"
    else:
        st2 = "知产与体量常规匹配"
    checks.append({
        "check_pair": "知识产权 vs 经营体量",
        "evidence": f"{ip_txt} ｜ {scale_txt}",
        "status": st2,
    })

    # Check 3: Bidding vs Market/Trade & Brand Footprint
    bid_txt = f"招投标 {int(bid_n) if bid_n is not None else '-'} 条"
    news_tot = _num(metrics_map.get("舆情总数"))
    market_txt = f"舆情总量 {int(news_tot) if news_tot is not None else '-'} 条 / 商标 {int(tm_n) if tm_n is not None else '-'} 件"
    if (bid_n or 0) >= 10:
        st3 = "政企招采市场活跃"
        highlights.append(f"公开招投标记录 {int(bid_n)} 条，政企/B2B 项目触达活跃。")
    elif bid_n == 0:
        st3 = "非公开招采渠道主导（偏商贸/C端/直客）"
    else:
        st3 = "招采与市场触点常规分布"
    checks.append({
        "check_pair": "招投标活跃度 vs 市场/品牌触点",
        "evidence": f"{bid_txt} ｜ {market_txt}（外贸海关/线下门店未纳入本 8 MCP 直连集，如需可联动专项 Skill）",
        "status": st3,
    })

    # Check 4: Media Sentiment vs Judicial Baseline
    if (neg_n or 0) >= 5 and not risk_signals:
        st4 = "舆情偏热/风控未见实锤"
        watch_alerts.append(f"负面舆情 {int(neg_n)} 条但司法/行政端未见硬性红线，需人工抽核新闻原文区分公关噪音。")
    elif (neg_n or 0) > 0 and risk_signals:
        st4 = "负面舆情与司法实锤共振"
        watch_alerts.append(f"负面舆情 {int(neg_n)} 条与风控端 {'、'.join(risk_signals)} 同向共振，应列为重点核查项。")
    elif (neg_n or 0) == 0 and risk_signals:
        st4 = "静默风险（舆情平静但风控有记录）"
    else:
        st4 = "舆情与司法底盘口径一致"
    checks.append({
        "check_pair": "舆情声誉 vs 司法合规底盘",
        "evidence": f"负面舆情 {int(neg_n) if neg_n is not None else '-'} 条 ｜ 司法/合规：{'、'.join(risk_signals) or '暂未见红线'}",
        "status": st4,
    })

    # Check 5: Investment Portfolio & Cancelled Subsidiaries
    investments_list = list((model or {}).get("investments") or core.get("fp_investments") or [])
    cancelled_n = sum(1 for x in investments_list if isinstance(x, Mapping) and any(k in str(x.get("经营状态") or x.get("operStatus") or x.get("状态") or "") for k in ("注销", "吊销", "迁出")))
    if cancelled_n > 0:
        st5 = f"存量投资含 {cancelled_n} 家注销/吊销主体"
        watch_alerts.append(f"对外投资样本中存在 {cancelled_n} 家已注销或吊销主体，需核查历史债务剥离与业务收缩原因。")
    elif inv_n and inv_n > 0:
        st5 = "对外投资主体结构平稳"
    else:
        st5 = "单体经营/暂无对外投资"
    checks.append({
        "check_pair": "投资版图 vs 主体存续质量",
        "evidence": f"对外投资 {int(inv_n) if inv_n is not None else len(investments_list)} 家（样本注销/吊销 {cancelled_n} 家）",
        "status": st5,
    })

    # 10-domain coverage snapshot (transparently listing 8 direct MCPs + 2 extended domains)
    hyg_doms = {d.get("key"): d.get("status") for d in ((ds.get("data_hygiene") or {}).get("domain_completeness") or []) if isinstance(d, Mapping)}
    domain_10 = [
        {"domain": "1. 工商与股权", "status": hyg_doms.get("enterprise", "已覆盖" if core.get("fp_base") else "缺口")},
        {"domain": "2. 司法与风控", "status": hyg_doms.get("risk", "已覆盖" if core.get("fp_risk_dims") or core.get("fp_hearings") else "缺口")},
        {"domain": "3. 经营与资本", "status": hyg_doms.get("operation", "已覆盖" if core.get("fp_operation") else "缺口")},
        {"domain": "4. 专利创新", "status": hyg_doms.get("patent", "已覆盖" if pat_n is not None else "缺口")},
        {"domain": "5. 商标品牌", "status": hyg_doms.get("trademark", "已覆盖" if tm_n is not None else "缺口")},
        {"domain": "6. 招投标市场", "status": hyg_doms.get("bidding", "已覆盖" if core.get("fp_bidding") else "缺口")},
        {"domain": "7. 新闻舆情", "status": hyg_doms.get("news", "已覆盖" if core.get("fp_news") else "缺口")},
        {"domain": "8. 人才招聘", "status": hyg_doms.get("recruitment", "已覆盖" if core.get("fp_recruitment") else "缺口")},
        {"domain": "9. 资质荣誉", "status": "专项可扩展（qualification-skill）"},
        {"domain": "10. 外贸与渠道", "status": "专项可扩展（customs/store-skill）"},
    ]

    # 2. L4 Group-level Subsidiary Risk Contagion & Commercial Synergy
    if not deep_probe_enabled:
        group_probe: Dict[str, Any] = {"probed_affiliates": 0, "contagion_alerts": 0, "synergy_active": 0, "affiliate_rows": [], "errors": []}
    elif probe_result is not None:
        group_probe = {
            "probed_affiliates": int(probe_result.get("probed_affiliates") or len(probe_result.get("affiliate_rows") or [])),
            "contagion_alerts": int(probe_result.get("contagion_alerts") or 0),
            "synergy_active": int(probe_result.get("synergy_active") or 0),
            "affiliate_rows": list(probe_result.get("affiliate_rows") or []),
            "errors": list(probe_result.get("errors") or []),
        }
    elif dry_run and subject_resolved:
        group_probe = _build_dry_run_group_probe(canon)
    else:
        group_probe = {"probed_affiliates": 0, "contagion_alerts": 0, "synergy_active": 0, "affiliate_rows": [], "errors": []}

    if deep_probe_enabled and group_probe["contagion_alerts"] > 0:
        watch_alerts.append(
            f"集团传导提示：穿透 {group_probe['probed_affiliates']} 家子公司/关联方，检出 {group_probe['contagion_alerts']} 家存在司法传导关注信号。"
        )
    if deep_probe_enabled and group_probe["synergy_active"] > 0:
        highlights.append(
            f"集团商业协同：穿透关联方中有 {group_probe['synergy_active']} 家存在公开招投标记录，可开展集团级联合客户挖掘。"
        )

    return {
        "deep_probe_enabled": bool(deep_probe_enabled),
        "consistency_checks": checks,
        "domain_10": domain_10,
        "key_highlights": highlights,
        "watch_alerts": watch_alerts,
        "group_probe": group_probe,
        "summary_kpis": {
            "checks_count": len(checks),
            "highlights_count": len(highlights),
            "watch_alerts_count": len(watch_alerts),
            "probed_affiliates": group_probe["probed_affiliates"] if deep_probe_enabled else 0,
            "contagion_alerts": group_probe["contagion_alerts"] if deep_probe_enabled else 0,
            "synergy_active": group_probe["synergy_active"] if deep_probe_enabled else 0,
        },
    }
