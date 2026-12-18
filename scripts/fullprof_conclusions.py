#!/usr/bin/env python3
"""Executive Conclusion Synthesis Engine for full-profile-skill (Severity x Confidence ranked, sample-gated)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SEV_WEIGHT = {
    "P0红线": 100.0,
    "P0阻断": 100.0,
    "高关注": 86.0,
    "合规核查(控股/管理)": 82.0,
    "合规核查(集团关联)": 74.0,
    "合规核查": 74.0,
    "中关注": 66.0,
    "核心发现": 58.0,
    "样本观察": 48.0,
    "提示参考": 42.0,
}

_PROTECTED_PHRASES = (
    "未提供当事人角色",
    "未按事件去重",
    "跨产品数量不可相加",
    "不代表独立案件数",
    "负面舆情提示",
    "主体未确认",
    "未返回下游行业",
    "不作违法定性",
    "采购侧统计为空，不能据此宣称该企业存在采购需求",
)

_PROTECTED_FEATURES = (
    "司法记录核验",
    "关联投资与司法暴露",
    "扩张活动与司法暴露",
    "扩张活动交叉线索",
    "采购与中标角色区分",
    "负面舆情提示",
)

_GAP_PREFIXES = ("主体解析受阻", "数据缺口", "数据状态", "输入未唯一")

_HEDGE_ONLY_RE = re.compile(
    r"(仅描述|仅表示|仅为|仅说明|仅按|不能据此|不代表|不等同|不直接|不作|不推断|不足以)"
)
_ACTION_RE = re.compile(r"(建议|优先|应当|核查|核验|跟进|重点|立即|纳入|锁定|预警|排查|切入|拓展)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _num(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _is_blocked_or_empty(report: Mapping[str, Any]) -> bool:
    subj = report.get("subject") or {}
    ds = report.get("data_source") or {}
    qr = ds.get("quality_report") or {}
    if subj.get("blocked_reason") or subj.get("requires_confirmation") or ds.get("blocked_reason"):
        return True
    if subj.get("resolved") is False:
        return True
    if "populated_sections" in qr and int(qr.get("populated_sections") or 0) == 0:
        return True
    return False


def _pagination_gate(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute sample-size gate and truncation status from pagination + data_hygiene."""
    ds = report.get("data_source") or {}
    pag = ds.get("pagination") or {}
    hyg = ds.get("data_hygiene") or {}
    truncated: List[Tuple[str, int, int]] = []
    max_total = 0
    total_fetched = 0
    items = pag.items() if isinstance(pag, Mapping) else []
    for lbl, info in items:
        if not isinstance(info, Mapping):
            continue
        f = int(info.get("fetched") or info.get("count") or 0)
        t = int(info.get("total") or 0)
        total_fetched += f
        max_total = max(max_total, t)
        if t > f and f > 0:
            truncated.append((str(lbl), f, t))
    clean_n = int(hyg.get("clean_records") or hyg.get("clean_rows") or hyg.get("raw_records") or hyg.get("raw_total") or total_fetched or 0)
    small_truncated = any(f < 30 and t > f for _, f, t in truncated)
    return {
        "clean_n": clean_n,
        "max_total": max_total,
        "truncated": truncated,
        "small_truncated": small_truncated,
    }


def _detail_conf(sample_n: int, gate: Mapping[str, Any], *, is_stats: bool = False, is_l4: bool = False) -> Tuple[str, float]:
    if is_l4:
        return "高置信(多维交叉核验)", 1.0
    if is_stats:
        return "高置信(全量统计)", 0.95
    trunc = gate.get("truncated") or []
    if sample_n >= 30:
        return f"中置信(样本{sample_n}条)", 0.85
    if trunc and sample_n > 0:
        lbl, f, t = trunc[0]
        return f"样本观察({f}/{t}条，建议扩大分页采样范围)", 0.68
    if sample_n > 0:
        return f"样本观察(样本{sample_n}条)", 0.72
    return "线索观察(待补采)", 0.60


def _mk(
    severity: str,
    confidence: str,
    conf_score: float,
    layer: str,
    headline: str,
    evidence: str,
    action: str,
) -> Dict[str, Any]:
    sev = severity.strip() or "核心发现"
    w = _SEV_WEIGHT.get(sev, 52.0) * max(0.5, min(1.0, conf_score))
    act = action.strip().rstrip("。")
    if not act.startswith("建议"):
        act = "建议" + act
    hl = headline.strip().rstrip("。")
    ev = evidence.strip().rstrip("。")
    return {
        "severity": sev,
        "confidence": confidence,
        "score": round(w, 1),
        "layer": layer,
        "headline": hl,
        "evidence": ev,
        "action": act + "。",
        "summary_line": f"【{sev}｜{confidence}】{hl}；{act}。",
    }


def _apply_conclusions(
    report: Dict[str, Any],
    forensics_key: str,
    findings: List[Dict[str, Any]],
    *,
    consolidated_limit_note: str = "",
) -> Dict[str, Any]:
    if not findings:
        return report

    # Deduplicate by headline prefix and rank by severity * confidence
    seen: set[str] = set()
    uniq: List[Dict[str, Any]] = []
    for item in sorted(findings, key=lambda x: (-float(x.get("score") or 0), x.get("headline", ""))):
        key = re.sub(r"\s+", "", item.get("headline", ""))[:26]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(item)

    top = uniq[:6]
    for idx, item in enumerate(top, 1):
        item["rank"] = idx

    # Store structured conclusions under forensics (never affects quality_report section count)
    core = report.setdefault("core_analysis", {})
    fobj = core.get(forensics_key)
    if isinstance(fobj, dict):
        fobj["synthesized_conclusions"] = top
    else:
        report["synthesized_conclusions"] = top

    # 1. Wire executive_summary: preserve leading gap lines, then Top 5 ranked conclusions
    existing_exec = list(report.get("executive_summary") or [])
    gap_lines = [str(x) for x in existing_exec if any(str(x).startswith(p) for p in _GAP_PREFIXES)]
    new_exec = gap_lines + [c["summary_line"] for c in top[:5]]
    report["executive_summary"] = list(dict.fromkeys(new_exec))

    # 2. Wire insights: prepend actionable forensic insights + retain protected compliance insights
    old_insights = [x for x in (report.get("insights") or []) if isinstance(x, Mapping)]
    protected: List[Dict[str, Any]] = []
    other_informative: List[Dict[str, Any]] = []
    for ins in old_insights:
        feat = str(ins.get("feature") or "")
        blob = f"{feat} {ins.get('evidence', '')} {ins.get('interpretation', '')}"
        if feat in _PROTECTED_FEATURES or any(p in blob for p in _PROTECTED_PHRASES):
            protected.append(dict(ins))
        elif _ACTION_RE.search(str(ins.get("interpretation") or "")) and not _HEDGE_ONLY_RE.search(str(ins.get("interpretation") or "")):
            other_informative.append(dict(ins))

    synth_insights: List[Dict[str, Any]] = [
        {
            "feature": f"[{c['severity']}] {c['layer']}",
            "evidence": f"{c['evidence']}（{c['confidence']}）。",
            "interpretation": f"{c['headline']}；{c['action']}",
        }
        for c in top[:5]
    ]
    report["insights"] = synth_insights + protected + other_informative[:2]

    # 3. Consolidate boundary disclaimer once in caliber.limit
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        gate = _pagination_gate(report)
        extra_bits: List[str] = []
        if consolidated_limit_note and consolidated_limit_note not in str(caliber.get("limit") or ""):
            extra_bits.append(consolidated_limit_note)
        if gate["small_truncated"]:
            lbl, f, t = gate["truncated"][0]
            gate_txt = f"采样边界提示：{lbl}当前仅采集 {f}/{t} 条，明细级规律标注为「样本观察」，如需全量统计建议扩大分页采样范围。"
            if "采样边界提示" not in str(caliber.get("limit") or ""):
                extra_bits.append(gate_txt)
        if extra_bits:
            caliber["limit"] = (str(caliber.get("limit") or "").rstrip("；。") + "；" + "；".join(extra_bits)).lstrip("；")

    return report


def _extract_findings(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    core = report.get("core_analysis") or {}
    f = core.get("fullprof_forensics") or {}
    dual = report.get("risk_dual_track") if isinstance(report.get("risk_dual_track"), Mapping) else {}
    rd_sum = f.get("risk_dual_summary") if isinstance(f.get("risk_dual_summary"), Mapping) else {}
    gate = _pagination_gate(report)
    out: List[Dict[str, Any]] = []

    # 1. Dual-track risk conclusion (Current active/12m vs Historical closed)
    hard_redlines = list(rd_sum.get("hard_redlines") or [])
    cur_items = [x for x in (dual.get("current_items") or []) if isinstance(x, Mapping)]
    hist_items = [x for x in (dual.get("historical_items") or []) if isinstance(x, Mapping)]
    if hard_redlines:
        conf, cs = _detail_conf(0, gate, is_stats=True)
        out.append(_mk(
            "P0红线",
            conf, cs, "当前重大风险与历史记录",
            f"已查到以下仍然存续的重大风险：{'、'.join(hard_redlines[:4])}（近12月/存续风险 {len(cur_items)} 项，12个月前历史记录 {len(hist_items)} 项）",
            f"风险时效切分点 {dual.get('cutoff_date', '-')}；综合判定：{dual.get('verdict', '-')}",
            "暂停常规授信，核实破产重整、限制高消费和失信记录对履约的影响，再评估是否需要担保",
        ))
    elif cur_items or hist_items:
        conf, cs = _detail_conf(0, gate, is_stats=True)
        cur_txt = "、".join(str(x.get("category") or "") for x in cur_items[:3]) or "无新增"
        hist_txt = "、".join(str(x.get("category") or "") for x in hist_items[:3]) or "无"
        out.append(_mk(
            "中关注" if cur_items else "核心发现",
            conf, cs, "近期风险与历史记录",
            f"公开记录中未见失信、限高或破产；风险时效拆分显示近12月动态 {len(cur_items)} 项（{cur_txt}），历史已过窗口记录 {len(hist_items)} 项（{hist_txt}）",
            f"风险时效切分点 {dual.get('cutoff_date', '-')}，历史记录在表内单列",
            "核查近12个月新增记录的结案状态与涉案金额",
        ))

    alerts = [
        a for a in (f.get("watch_alerts") or [])
        if not str(a).startswith("集团传导提示：")
    ]
    for a in alerts[:2]:
        conf, cs = _detail_conf(0, gate, is_stats=True)
        is_severe_alert = bool(hard_redlines) or (
            not str(a).startswith("近期动态关注：")
            and any(k in a for k in ("背离", "悖论", "共振", "红线集中", "风险并存", "失效率"))
        )
        out.append(_mk(
            "高关注" if is_severe_alert else "中关注",
            conf, cs, "需要核查的经营与风险事项",
            a,
            "对照八类公开记录及风险事项",
            "对命中的风控/舆情/品牌异常维度启动专项核验，避免单维度信号误判",
        ))

    gp = f.get("group_probe") or {}
    if f.get("deep_probe_enabled") and int(gp.get("probed_affiliates") or 0) > 0:
        conf, cs = _detail_conf(int(gp.get("probed_affiliates") or 0), gate, is_l4=True)
        c_n = int(gp.get("contagion_alerts") or 0)
        s_n = int(gp.get("synergy_active") or 0)
        probed_n = int(gp.get("probed_affiliates") or 0)
        gp_sev = "高关注" if (c_n >= max(3, probed_n // 2) or (hard_redlines and c_n > 0)) else ("中关注" if c_n > 0 else "核心发现")
        out.append(_mk(
            gp_sev, conf, cs, "集团子公司传导与协同",
            f"穿透 {probed_n} 家集团子公司/关联方：司法传导关注 {c_n} 家、招采活跃协同 {s_n} 家",
            "对照各子公司公开的司法和招投标记录",
            "对传导预警子公司排查连带担保敞口，对招采活跃子公司挖掘集团联合商机",
        ))

    highlights = list(f.get("key_highlights") or [])
    for idx_h, h in enumerate(highlights[:3]):
        conf, cs = _detail_conf(0, gate, is_stats=True)
        # On healthy leaders without hard redlines, promote primary cross-domain growth highlights to top executive cards
        hl_layer = "多维成长与竞争力印证" if (not hard_redlines and idx_h < 2) else "跨域经营与成长印证"
        out.append(_mk(
            "核心发现", conf, cs + (0.04 if not hard_redlines and idx_h < 2 else 0.0), hl_layer,
            h,
            f"覆盖 8 大直连数据源（完整度 {((report.get('data_source') or {}).get('quality_report') or {}).get('coverage_pct', '-')}%）",
            "在管理层汇报中重点呈现研发专利、招采落地、权威榜单与人才脉搏的交叉印证亮点",
        ))
    # Guarantee healthy leaders surface growth highlights inside top 3 executive summary cards
    if not hard_redlines:
        for item in out:
            if item.get("layer") == "多维成长与竞争力印证":
                item["score"] = max(float(item.get("score") or 0), 70.0)
    return out


def synthesize_fullprof_conclusions(report: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize top ranked, numbered, confidence-tagged, actionable conclusions from multi-domain forensics."""
    if not isinstance(report, dict) or _is_blocked_or_empty(report):
        return report
    findings = _extract_findings(report)
    if not findings:
        return report
    return _apply_conclusions(
        report,
        "fullprof_forensics",
        findings,
        consolidated_limit_note="所有口径局限与样本边界已统一收口至本附录，结论严格基于已返回客观数据与标注置信度。",
    )
