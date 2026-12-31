#!/usr/bin/env python3
"""Domain data model for full-profile-skill deliverables (9-Slide PPTX, 6-Sheet Excel & Cockpit HTML)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping


def _num(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).replace(",", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", text)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _text(val: Any, default: str = "-") -> str:
    if val is None:
        return default
    t = " ".join(str(val).split())
    return t if t else default


def _kv_list(mapping: Any) -> List[Dict[str, str]]:
    if not isinstance(mapping, Mapping):
        return []
    return [{"label": str(k), "value": _text(v)} for k, v in mapping.items() if str(k)]


def _rows_list(val: Any) -> List[Dict[str, Any]]:
    if not isinstance(val, list):
        return []
    return [dict(r) for r in val if isinstance(r, Mapping)]


def build_full_profile_model(payload: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Build factual 360-degree Enterprise Panorama model preserving strict verdict & evidence gates."""
    subject = dict(payload.get("subject") or {})
    core = dict(payload.get("core_analysis") or {})
    ds = dict(payload.get("data_source") or {})
    verdict = dict(payload.get("verdict") or {})
    caliber = dict(payload.get("caliber") or {})
    qr = dict(ds.get("quality_report") or {})

    subject_name = _text(subject.get("enterprise") or subject.get("match_raw"), "目标企业")
    subject_resolved = bool(subject.get("resolved"))
    metrics = [dict(m) for m in (payload.get("metrics") or []) if isinstance(m, Mapping)]
    insights = [dict(i) for i in (payload.get("insights") or []) if isinstance(i, Mapping)]
    rep_records = [dict(r) for r in (payload.get("representative_records") or []) if isinstance(r, Mapping)]
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    deep_on = bool(en.get("deep_probe_enabled", True))
    if not deep_on:
        for rr in rep_records:
            if isinstance(rr.get("关键记录"), str) and "关联企业" in rr["关键记录"]:
                rr["关键记录"] = rr["关键记录"].replace("关联企业", "被投企业")

    sections = [dict(s) for s in (core.get("sections") or []) if isinstance(s, Mapping)]
    base_kv = _kv_list(core.get("fp_base"))
    innovation_kv = _kv_list(core.get("fp_innovation"))
    bidding_kv = _kv_list(core.get("fp_bidding"))
    news_kv = _kv_list(core.get("fp_news"))
    operation_kv = _kv_list(core.get("fp_operation"))
    recruitment_kv = _kv_list(core.get("fp_recruitment"))

    risk_dims = _rows_list(core.get("fp_risk_dims"))
    hearings = _rows_list(core.get("fp_hearings"))
    rankings = _rows_list(core.get("fp_rankings"))
    financing = _rows_list(core.get("fp_financing"))
    risk_dual_track = dict(payload.get("risk_dual_track") or {}) if isinstance(payload.get("risk_dual_track"), Mapping) else {}

    # Patent type breakdown for structural chart
    inn_map = core.get("fp_innovation") if isinstance(core.get("fp_innovation"), Mapping) else {}
    patent_breakdown: List[Dict[str, Any]] = []
    for lbl in ("发明授权", "发明申请", "实用新型", "外观设计"):
        nv = _num(inn_map.get(lbl))
        if nv is not None and nv > 0:
            patent_breakdown.append({"name": lbl, "value": int(nv)})

    # Find dynamic shareholder / investment / qualification / other table sections produced by cross_analysis
    shareholders: List[Dict[str, Any]] = []
    investments: List[Dict[str, Any]] = []
    extra_tables: List[Dict[str, Any]] = []
    seen_known = {
        "fp_base", "fp_innovation", "fp_bidding", "fp_news",
        "fp_risk_dims", "fp_hearings", "fp_operation", "fp_recruitment",
        "fp_rankings", "fp_financing",
    }
    for spec in sections:
        key = str(spec.get("key") or "")
        body = core.get(key)
        if not key or key in seen_known or body in (None, "", [], {}):
            continue
        if "shareholder" in key or "股东" in str(spec.get("title") or ""):
            shareholders = _rows_list(body)
        elif "invest" in key or "投资" in str(spec.get("title") or ""):
            investments = _rows_list(body)
        elif isinstance(body, list):
            extra_tables.append({"key": key, "title": _text(spec.get("title"), key), "rows": _rows_list(body)})

    # Fallback: check legacy fusion keys if core came from fusion_engine
    if not shareholders:
        shareholders = _rows_list(core.get("fp_shareholders") or core.get("shareholders"))
    if not investments:
        investments = _rows_list(core.get("fp_investments") or core.get("investments"))

    # Extract factual domain count snapshot strictly from returned metrics & risk_dims (never fabricate score)
    metric_map = {str(m.get("label")): _text(m.get("value")) for m in metrics}
    factual_counts = []
    for lbl in (
        "对外投资", "股东数量", "专利数量", "商标数量", "招投标参与", "中标记录",
        "权威上榜", "融资轮次", "在招岗位", "舆情总数", "失信被执行人", "限制高消费",
        "被执行人", "破产重整", "开庭公告", "行政处罚", "经营异常",
    ):
        if lbl in metric_map:
            n = _num(metric_map[lbl])
            if n is not None:
                factual_counts.append({"label": lbl, "value": int(n), "display": metric_map[lbl]})

    disclosures: List[str] = [
        f"主体核验状态：{'已确认' if subject_resolved else '未确认（返回线索不得直接归属于目标主体）'} — {_text(subject.get('resolve_reason'))}",
        f"综合评价依据：{_text(verdict.get('level'), '事实观察（不评分）')} / 建议：{_text(verdict.get('recommendation'), '逐项人工核验')}。",
        _text(verdict.get("summary"), "报告仅整理公开事实和上游原始口径，不生成主观综合或专项评分。"),
    ]
    if ds.get("errors") or ds.get("tool_errors"):
        disclosures.append("存在未成功返回上游数据源，对应维度标示为缺口。")
    if dry_run or ds.get("dry_run"):
        disclosures.append("当前为离线样例演练数据，仅用于演示报告结构与交付样式。")

    return {
        "subject_name": subject_name,
        "subject_resolved": subject_resolved,
        "generated_at": _text(ds.get("generated_at")),
        "dry_run": bool(dry_run or ds.get("dry_run")),
        "coverage_pct": int(qr.get("coverage_pct") or 0),
        "data_sources_count": int(qr.get("data_sources") or len(sections)),
        "verdict": {
            "level": _text(verdict.get("level"), "事实观察（不评分）"),
            "recommendation": _text(verdict.get("recommendation"), "逐项人工核验"),
            "summary": _text(verdict.get("summary")),
            "blockers": [str(b) for b in (verdict.get("blockers") or [])],
            "key_concerns": [str(c) for c in (verdict.get("key_concerns") or [])],
        },
        "caliber": caliber,
        "metrics": metrics,
        "factual_counts": factual_counts,
        "base_kv": base_kv,
        "shareholders": shareholders,
        "investments": investments,
        "innovation_kv": innovation_kv,
        "bidding_kv": bidding_kv,
        "news_kv": news_kv,
        "operation_kv": operation_kv,
        "recruitment_kv": recruitment_kv,
        "risk_dims": risk_dims,
        "risk_dual_track": risk_dual_track,
        "hearings": hearings,
        "rankings": rankings,
        "financing": financing,
        "patent_breakdown": patent_breakdown,
        "extra_tables": extra_tables,
        "insights": insights,
        "rep_records": rep_records,
        "disclosures": disclosures,
    }
