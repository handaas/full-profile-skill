"""Cross-check hiring, judicial exposure, patent grants, and awarded business."""

from __future__ import annotations


def _count(value):
    text = str(value).replace(",", "").strip()
    return int(text) if text.isdecimal() else None


def fusion_findings(data: dict) -> list[str]:
    if data.get("report_type") != "full_profile_direct":
        return []
    source = data.get("data_source") or {}
    if source.get("dry_run"):
        return []
    if (data.get("subject") or {}).get("resolved") is not True:
        return ["先核验工商主体身份，再归并招聘、知识产权与司法记录。"]

    core = data.get("core_analysis") or {}
    risk = data.get("risk_dual_track") or {}
    items = risk.get("current_items") or []
    active = {}
    for item in items:
        category = item.get("category")
        count = _count(item.get("count"))
        if category in {"失信被执行人", "限制高消费", "破产重整（近12月）"} and count:
            active[category] = count
    jobs = _count((core.get("fp_recruitment") or {}).get("当前在招"))
    lines = []
    if active:
        record = "、".join(f"{category} {count:,} 条" for category, count in active.items())
        hiring = f"招聘公开记录显示当前在招 {jobs:,} 岗，司法侧同时披露" if jobs else "司法侧披露"
        lines.append(
            f"{hiring}{record}。安排信用合作前，优先调取执行结案及限高解除材料，核实合同主体的履约能力。"
        )
    else:
        enforcement = (risk.get("dimensions") or {}).get("enforcement") or {}
        current = _count(enforcement.get("current"))
        restrictions = (source.get("pagination") or {}).get("限制高消费明细") or {}
        gaps = []
        if current:
            gaps.append(f"核对近12个月执行明细中 {current:,} 条近期记录的结案状态")
        if restrictions.get("source_exhausted") is False:
            gaps.append("补查限高记录及撤销状态")
        if gaps:
            hiring = f"招聘公开记录显示当前在招 {jobs:,} 岗。" if jobs else ""
            lines.append(hiring + "信用合作前应" + "并".join(gaps) + "。")
        elif not items:
            lines.append("司法侧缺少足以判断当前风险的记录，合作前应核实最新执行及限高状态。")

    grants = _count((core.get("fp_innovation") or {}).get("发明授权"))
    wins = _count((core.get("fp_bidding") or {}).get("中标次数"))
    if grants and wins:
        lines.append(
            f"公开记录分别披露发明授权 {grants:,} 件和中标 {wins:,} 次，两项统计之间的产品对应关系有待核查。"
            "产品尽调可先用中标标的匹配产品型号，再核对核心专利权属与有效状态。"
        )
    elif jobs and not lines:
        lines.append(f"招聘公开记录显示当前在招 {jobs:,} 岗，需补核岗位发布周期及用工主体后判断人员变化。")
    return lines


_UNVERIFIED_LIMIT_WORDING = (
    "未检出失信、限高、破产或严重违法等当前硬性红线",
    "当前与历史公开维度均未见异常或涉诉红线",
    "当前未检出任何硬性司法红线",
    "零失信/限高/破产红线",
    "零失信/限高/处罚红线",
    "零失信/限高/处罚的风控底盘高度一致",
    "当前无硬性红线",
    "无失信/限高红线",
    "无硬性红线",
    "零硬性红线",
    "零失信限高",
)


def _qualify_risk_wording(node):
    if isinstance(node, dict):
        has_unsupported_claim = any(
            isinstance(node.get(key), str) and any(term in node[key] for term in _UNVERIFIED_LIMIT_WORDING)
            for key in ("headline", "verdict", "evidence", "summary", "conclusion", "level")
        )
        if has_unsupported_claim and "confidence" in node:
            node["confidence"] = "限高待核"
        for key, value in node.items():
            node[key] = _qualify_risk_wording(value)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            node[index] = _qualify_risk_wording(value)
    elif isinstance(node, str) and any(term in node for term in _UNVERIFIED_LIMIT_WORDING):
        node = node.replace("与零失信/限高/处罚的风控底盘高度一致", "。限高待核")
        for term in _UNVERIFIED_LIMIT_WORDING:
            node = node.replace(term, "限高待核")
        node = (
            node.replace("高置信(全量统计)", "限高待核")
            .replace("健康招聘脉搏", "招聘活动")
            .replace("仅需核验", "还需核验")
            .replace("，。", "。")
            .replace("。。", "。")
        )
    return node


def repair_fusion_caliber(data: dict) -> None:
    """Retain the scope of an incomplete restrictions check throughout the report."""
    if data.get("report_type") != "full_profile_direct":
        return
    source = data.get("data_source") or {}
    limits = (source.get("pagination") or {}).get("限制高消费明细") or {}
    if source.get("dry_run") or limits.get("source_exhausted") is not False:
        return
    risk = data.get("risk_dual_track") or {}
    if any(
        item.get("category") == "限制高消费" and _count(item.get("count"))
        for item in (risk.get("current_items") or [])
    ):
        return
    for key in ("abstract", "summary", "verdict", "executive_summary", "insights", "risk_dual_track", "data_insights"):
        if key in data:
            data[key] = _qualify_risk_wording(data[key])
    core = data.get("core_analysis") or {}
    for key in ("full_profile", "fullprof_forensics"):
        if key in core:
            core[key] = _qualify_risk_wording(core[key])
    for verdict in ((data.get("verdict") or {}), (core.get("full_profile") or {}).get("verdict") or {}):
        if "限高待核" in (verdict.get("level") or ""):
            verdict["recommendation"] = "合作前补核限制高消费及撤销状态"
