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
                "risk_flags": "未发现重大司法风险记录",
                "contagion_level": "公开记录中未见重大司法风险",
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
                "risk_flags": "未发现重大司法风险记录",
                "contagion_level": "公开记录中未见重大司法风险",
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
    dual = report.get("risk_dual_track") if isinstance(report.get("risk_dual_track"), Mapping) else {}
    dual_dims = dual.get("dimensions") if isinstance(dual.get("dimensions"), Mapping) else {}
    cur_items = [x for x in (dual.get("current_items") or []) if isinstance(x, Mapping)]
    hist_items = [x for x in (dual.get("historical_items") or []) if isinstance(x, Mapping)]

    inv_n = _num(metrics_map.get("对外投资"))
    pat_n = _num(metrics_map.get("专利数量"))
    tm_n = _num(metrics_map.get("商标数量"))
    bid_n = _num(metrics_map.get("招投标参与"))
    win_n = _num(metrics_map.get("中标记录"))
    rec_n = _num(metrics_map.get("在招岗位"))
    fin_n = _num(metrics_map.get("融资轮次"))
    rk_n = _num(metrics_map.get("权威上榜"))
    neg_n = _num(metrics_map.get("负面舆情"))
    news_tot = _num(metrics_map.get("舆情总数"))
    ed_n = _num(metrics_map.get("失信被执行人")) or risk_map.get("失信被执行人", 0)
    bk_n = _num(metrics_map.get("破产重整")) or risk_map.get("破产重整", 0)
    enf_n = _num(metrics_map.get("被执行人")) or risk_map.get("被执行人", 0)
    kt_n = _num(metrics_map.get("开庭公告")) or risk_map.get("开庭公告", 0)
    xg_n = _num(metrics_map.get("限制高消费")) or risk_map.get("限制高消费", 0)
    pen_n = _num(metrics_map.get("行政处罚")) or risk_map.get("行政处罚", 0)
    anom_n = _num(metrics_map.get("经营异常")) or risk_map.get("经营异常", 0)

    op_kv = core.get("fp_operation") if isinstance(core.get("fp_operation"), Mapping) else {}
    base_kv = core.get("fp_base") if isinstance(core.get("fp_base"), Mapping) else {}
    inn_kv = core.get("fp_innovation") if isinstance(core.get("fp_innovation"), Mapping) else {}
    bid_kv = core.get("fp_bidding") if isinstance(core.get("fp_bidding"), Mapping) else {}
    rec_kv = core.get("fp_recruitment") if isinstance(core.get("fp_recruitment"), Mapping) else {}
    news_kv = core.get("fp_news") if isinstance(core.get("fp_news"), Mapping) else {}
    staff_txt = str(op_kv.get("人员规模") or "-")
    turn_txt = str(op_kv.get("年营业额") or "-")
    reg_cap = str(base_kv.get("注册资本") or metrics_map.get("注册资本") or "-")

    # 1. Cross-Domain Growth & Health Cross-Validation Matrix
    checks: List[Dict[str, str]] = []
    highlights: List[str] = []
    watch_alerts: List[str] = []

    # Separate HARD current redlines from predominantly historical commercial litigation
    hard_redlines: List[str] = []
    if ed_n and ed_n > 0:
        hard_redlines.append(f"当前失信 {int(ed_n)} 条")
    if xg_n and xg_n > 0:
        hard_redlines.append(f"限制高消费 {int(xg_n)} 条")
    if bk_n and bk_n > 0:
        hard_redlines.append(f"破产重整 {int(bk_n)} 条")
    anom_cur = int((dual_dims.get("anomalies") or {}).get("current") or 0) if isinstance(dual_dims.get("anomalies"), Mapping) else int(anom_n or 0)
    if anom_cur > 0:
        hard_redlines.append(f"当前在列经营异常 {anom_cur} 条")
    enf_cur = int((dual_dims.get("enforcement") or {}).get("current") or 0) if isinstance(dual_dims.get("enforcement"), Mapping) else 0
    enf_hist = int((dual_dims.get("enforcement") or {}).get("historical") or 0) if isinstance(dual_dims.get("enforcement"), Mapping) else 0
    hear_cur = int((dual_dims.get("court_hearings") or {}).get("current") or 0) if isinstance(dual_dims.get("court_hearings"), Mapping) else 0
    hear_hist = int((dual_dims.get("court_hearings") or {}).get("historical") or 0) if isinstance(dual_dims.get("court_hearings"), Mapping) else 0
    if enf_cur >= 10:
        hard_redlines.append(f"近12月高频被执行 {enf_cur} 条（累计 {int(enf_n or enf_cur)} 条）")

    # Check 1: Hiring Pulse (recruitment) x Current vs Historical Risk (risk_dual_track)
    hire_signals: List[str] = []
    if rec_n and rec_n > 0:
        hire_signals.append(f"在招 {int(rec_n)} 岗")
    jobs_3m = _num(rec_kv.get("近三月岗位数"))
    if jobs_3m and jobs_3m > 0:
        hire_signals.append(f"近三月岗位 {int(jobs_3m)} 个")
    pos_kw = str(rec_kv.get("核心岗位方向") or "")
    biz_kw = str(rec_kv.get("业务职能关键词") or "")
    if pos_kw:
        hire_signals.append(f"岗位方向({pos_kw})")
    if biz_kw:
        hire_signals.append(f"业务职能({biz_kw})")
    if fin_n and fin_n >= 1:
        hire_signals.append(f"融资 {int(fin_n)} 轮")

    dual_risk_brief = (
        f"当前重大风险：{'、'.join(hard_redlines)}"
        if hard_redlines
        else (
            f"公开记录中未见失信、限高或破产；近12月风险 {len(cur_items)} 项（被执行 {enf_cur} / 开庭样本 {hear_cur}），"
            f"12个月前历史风险 {len(hist_items)} 项（历史被执行 {enf_hist} / 历史开庭样本 {hear_hist}）"
            if (cur_items or hist_items)
            else "当前与历史公开维度均未见异常或涉诉红线"
        )
    )
    if hire_signals and hard_redlines:
        st1 = "招聘扩张与当前重大风险并存"
        watch_alerts.append(
            f"近期招聘与扩张迹象包括{'、'.join(hire_signals[:3])}，但当前存续 {'、'.join(hard_redlines)}，需核实资金状况及履约能力。"
        )
    elif hard_redlines:
        st1 = "当前存续重大司法风险"
        watch_alerts.append(f"当前存续重大司法风险：{'、'.join(hard_redlines)}，建议立即启动专项法律与信用核验。")
    elif hire_signals and not hard_redlines:
        if enf_cur > 0:
            st1 = "招聘活跃，仍需核查近期执行记录"
            highlights.append(
                f"招聘活跃（{'、'.join(hire_signals[:3])}）且公开记录中未见失信、限高或破产；风险时效分层显示涉诉以历史为主，仅需核验近12月 {enf_cur} 条执行动态。"
            )
            watch_alerts.append(
                f"近期动态关注：主体公开记录中未见失信、限高或处罚，但近12个月样本存在新增被执行 {enf_cur} 条与开庭 {hear_cur} 条，建议常规核验涉案标的与结案状态。"
            )
        else:
            st1 = "招聘扩张，当前未发现重大司法风险"
            highlights.append(f"公开招聘和融资记录（{'、'.join(hire_signals[:3])}）且当前未检出任何硬性司法红线。")
    else:
        st1 = "基础平稳/样本有限"
    checks.append({
        "check_pair": "招聘情况与司法风险",
        "evidence": f"人才与扩张：{'、'.join(hire_signals) or '未发现明显招聘活动'} ｜ 风险双轨：{dual_risk_brief}",
        "status": st1,
    })

    # Check 2: Patent Structure (patent) x Commercial Bidding (bidding)
    inv_app = _num(inn_kv.get("发明申请")) or 0
    inv_lic = _num(inn_kv.get("发明授权")) or 0
    inv_ratio_txt = str(inn_kv.get("发明类专利占比（约）") or "")
    bid_area_txt = str(bid_kv.get("中标覆盖省份数") or "")
    bid_large_txt = str(bid_kv.get("大额中标(≥100万)") or "")
    pat_ev = f"专利 {int(pat_n) if pat_n is not None else '-'} 件" + (f"（{inv_ratio_txt}）" if inv_ratio_txt else "")
    bid_ev = f"招投标 {int(bid_n) if bid_n is not None else '-'} 条 / 中标 {int(win_n) if win_n is not None else '-'} 次" + (f" / 覆盖{bid_area_txt}" if bid_area_txt else "") + (f" / 大额中标{bid_large_txt}" if bid_large_txt else "")
    if (pat_n or 0) >= 100 and (inv_app + inv_lic) >= 50 and (bid_n or 0) >= 50:
        st2 = "发明专利占比较高，中标记录较多"
        highlights.append(
            f"研发与商业化双强印证：{pat_ev}，同步实现{bid_ev}，技术研发与 B2B/政企商业落地高度匹配。"
        )
    elif (pat_n or 0) >= 20 and (bid_n or 0) >= 10:
        st2 = "知产储备与招采活跃同步显现"
        highlights.append(f"专利基础（{pat_ev}）与公开招采（{bid_ev}）同步活跃，可结合有效状态进一步核验壁垒。")
    elif (pat_n or 0) <= 5 and (pat_n is not None):
        st2 = "轻专利结构（偏资源/地产/渠道服务型）"
    else:
        st2 = "研发与招采常规匹配"
    checks.append({
        "check_pair": "专利研发结构 × 商业招投标落地",
        "evidence": f"{pat_ev} ｜ {bid_ev}",
        "status": st2,
    })

    # Check 3: Financing & Rankings (operation) x Trademark Moat & Scale (trademark)
    tm_valid = _num(inn_kv.get("有效商标"))
    tm_inv = _num(inn_kv.get("无效商标"))
    tm_yr = _num(inn_kv.get("本年新增商标"))
    tm_cls = str(inn_kv.get("覆盖类别数") or "")
    rk_rep = str(op_kv.get("代表性榜单") or "")
    new_qual = str(op_kv.get("近12月新增资质") or "")
    op_ev_parts = [f"人员 {staff_txt}", f"营收 {turn_txt}"]
    if fin_n:
        op_ev_parts.append(f"融资 {int(fin_n)} 轮")
    if rk_n:
        op_ev_parts.append(f"权威上榜 {int(rk_n)} 次")
    if new_qual:
        op_ev_parts.append(f"近12月资质({new_qual})")
    tm_ev = f"商标 {int(tm_n) if tm_n is not None else '-'} 件"
    if tm_valid is not None:
        tm_ev += f"（有效 {int(tm_valid)}" + (f" / 无效 {int(tm_inv)}" if tm_inv is not None else "") + (f" / 本年新增 {int(tm_yr)}" if tm_yr is not None else "") + "）"
    if tm_cls:
        tm_ev += f" / 覆盖{tm_cls}"

    if (rk_n or 0) >= 5 and (fin_n or 0) >= 3 and (tm_yr or 0) > 0 and not hard_redlines:
        st3 = "融资、公开榜单与商标情况"
        highlights.append(
            f"累计 {int(rk_n)} 次上榜（{rk_rep[:48] or '权威企业榜单'}）、{int(fin_n)} 轮融资"
            + (f"、近12月新增{new_qual}" if new_qual else "")
            + f"，商标布局 {tm_cls or str(int(tm_n or 0)) + '件'} 且本年新增 {int(tm_yr)} 件。"
        )
    elif tm_n and tm_inv and (tm_inv / max(1, tm_n) >= 0.5) and (tm_yr or 0) == 0:
        st3 = "存量品牌高失效率且年度零新增"
        watch_alerts.append(
            f"品牌维护动能走弱：商标总数 {int(tm_n)} 件中无效 {int(tm_inv)} 件（约占 {tm_inv / tm_n * 100:.1f}%），且本年新增 0 件。"
        )
    elif (rk_n or 0) >= 1 or (fin_n or 0) >= 1:
        st3 = "具备历史资本与榜单背书"
    else:
        st3 = "经营体量与品牌常规分布"
    checks.append({
        "check_pair": "融资、公开榜单与商标情况",
        "evidence": f"{' / '.join(op_ev_parts)} ｜ {tm_ev}",
        "status": st3,
    })

    # Check 4: Media Sentiment (news) x Current vs Historical Risk (risk_dual_track)
    pos_n = _num(news_kv.get("正面舆情")) or 0
    neg_pct = (neg_n / news_tot * 100.0) if (neg_n is not None and news_tot and news_tot > 0) else None
    pos_pct = (pos_n / news_tot * 100.0) if (news_tot and news_tot > 0) else None
    news_ev = (
        f"舆情 {int(news_tot)} 条（正面 {int(pos_n)} 约占 {pos_pct:.1f}% / 负面 {int(neg_n or 0)} 约占 {neg_pct:.1f}%）"
        if (news_tot and neg_pct is not None and pos_pct is not None)
        else f"负面舆情 {int(neg_n) if neg_n is not None else '-'} 条"
    )
    if hard_redlines and (neg_n or 0) > 0:
        st4 = "负面舆情与当前重大司法风险并存"
        watch_alerts.append(
            f"公开舆情显示{news_ev}。同时查到仍然存续的风险事项 {'、'.join(hard_redlines[:3])}，应核查相关事项对履约的影响。"
        )
    elif not hard_redlines and (pos_pct is not None and pos_pct >= 35) and (neg_pct is not None and neg_pct <= 10):
        st4 = "正面报道占比较高，未见重大司法风险"
        highlights.append(f"公开舆情显示{news_ev}；已查风险记录未见失信、限高或处罚。")
    elif (neg_n or 0) >= 5 and not hard_redlines:
        st4 = "负面声量需抽核 · 当前无硬性红线"
    else:
        st4 = "舆情及司法风险概况"
    checks.append({
        "check_pair": "媒体报道倾向与司法记录",
        "evidence": f"{news_ev} ｜ {dual_risk_brief}",
        "status": st4,
    })

    # Check 5: Investment Portfolio & Cancelled Subsidiaries
    investments_list = list((model or {}).get("investments") or core.get("fp_investments") or [])
    cancelled_n = sum(1 for x in investments_list if isinstance(x, Mapping) and any(k in str(x.get("经营状态") or x.get("operStatus") or x.get("状态") or "") for k in ("注销", "吊销", "迁出")))
    if cancelled_n > 0:
        st5 = f"存量投资含 {cancelled_n} 家注销/吊销主体"
        watch_alerts.append(f"对外投资样本中存在 {cancelled_n} 家已注销或吊销主体，需核查历史债务剥离与业务收缩原因。")
    elif inv_n and inv_n > 0:
        st5 = "对外投资主体存续质量平稳"
    else:
        st5 = "单体经营/暂无对外投资"
    checks.append({
        "check_pair": "投资版图 × 主体存续质量",
        "evidence": f"对外投资 {int(inv_n) if inv_n is not None else len(investments_list)} 家（注册资本 {reg_cap}，样本注销/吊销 {cancelled_n} 家）",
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
        {"domain": "9. 资质荣誉", "status": "按需专项核查（资质证书与行政许可）"},
        {"domain": "10. 外贸与渠道", "status": "按需专项核查（海关外贸与线下门店）"},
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

    if deep_probe_enabled and group_probe["probed_affiliates"] > 0:
        checks.append({
            "check_pair": "关联企业司法风险与招采情况",
            "evidence": (
                f"穿透 {group_probe['probed_affiliates']} 家核心关联主体："
                f"司法传导关注 {group_probe['contagion_alerts']} 家 ｜ 公开招采活跃 {group_probe['synergy_active']} 家"
            ),
            "status": (
                "需核查关联企业风险"
                if group_probe["contagion_alerts"] >= max(3, group_probe["probed_affiliates"] // 2)
                else ("个别关联企业存在司法风险" if group_probe["contagion_alerts"] > 0 else "已查关联企业未见重大司法风险")
            ),
        })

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
        "risk_dual_summary": {
            "hard_redlines": hard_redlines,
            "current_count": len(cur_items),
            "historical_count": len(hist_items),
            "verdict": str(dual.get("verdict") or ""),
            "cutoff_date": str(dual.get("cutoff_date") or ""),
        },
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
