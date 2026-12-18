#!/usr/bin/env python3
"""First-step MCP data hygiene for full-profile-skill.

Deduplicates cross-domain raw lists (shareholders, investments, executives,
hearings, restrictions, penalties, anomalies, mortgages, bids, rankings),
normalizes dates/timestamps, audits per-domain completeness, and writes
data_source.data_hygiene.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SENTINELS = {"", "-", "—", "--", "null", "none", "n/a", "暂无", "无", "未知"}


def norm_key(val: Any) -> str:
    if val in (None, ""):
        return ""
    s = str(val).strip().replace("（", "(").replace("）", ")").replace("　", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s.casefold() in _SENTINELS else s.casefold()


def normalize_date_str(val: Any) -> Tuple[Any, Optional[str]]:
    if val in (None, "", [], {}):
        return val, None
    now_year = dt.datetime.now().year
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        iv = int(val)
        if abs(iv) >= 100_000_000_000:
            try:
                d = dt.datetime.fromtimestamp(iv / 1000.0)
                if 1950 <= d.year <= now_year + 5:
                    return d.strftime("%Y-%m-%d"), None
                return d.strftime("%Y-%m-%d"), f"时间戳年份越界({d.year})"
            except (OverflowError, OSError, ValueError):
                return "-", f"非法时间戳({iv})"
    if isinstance(val, str):
        m = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", val)
        if m:
            y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if not (1950 <= y <= now_year + 5) or not (1 <= mo <= 12) or not (1 <= da <= 31):
                return f"{y:04d}-{mo:02d}-{da:02d}", f"日期越界({val})"
            return f"{y:04d}-{mo:02d}-{da:02d}", None
    return val, None


def _effective(v: Any) -> bool:
    if v in (None, "", "-", [], {}):
        return False
    if isinstance(v, Mapping):
        return any(_effective(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_effective(x) for x in v)
    return True


def _clean_list(
    rows: Sequence[Any],
    *,
    dataset: str,
    key_fields: Sequence[str],
    date_fields: Sequence[str] = (),
) -> Tuple[List[Any], Dict[str, Any]]:
    raw_cnt = 0
    removed = 0
    seen: set[Tuple[str, ...]] = set()
    cleaned: List[Any] = []
    anomalies: List[Dict[str, str]] = []

    for item in rows:
        if not isinstance(item, Mapping):
            continue
        raw_cnt += 1
        row = dict(item)
        for df in date_fields:
            if df in row and row[df] not in (None, ""):
                nv, err = normalize_date_str(row[df])
                row[df] = nv
                if err:
                    anomalies.append({"dataset": dataset, "item": str(row.get(key_fields[0]) or "-")[:32], "issue": err})
        sig = tuple(norm_key(row.get(k)) for k in key_fields)
        if any(sig):
            if sig in seen:
                removed += 1
                continue
            seen.add(sig)
        cleaned.append(row)

    return cleaned, {
        "dataset": dataset,
        "raw_count": raw_cnt,
        "dedup_removed": removed,
        "clean_count": len(cleaned),
        "anomaly_count": len(anomalies),
        "anomalies": anomalies[:6],
    }


_DOMAIN_SPECS: Sequence[tuple[str, str]] = (
    ("enterprise", "工商与股权"),
    ("risk", "司法与风控"),
    ("operation", "经营与资本"),
    ("patent", "专利创新"),
    ("trademark", "商标品牌"),
    ("bidding", "招投标市场"),
    ("news", "新闻舆情"),
    ("recruitment", "人才招聘"),
)


def clean_full_profile_data(data: Mapping[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Deduplicate raw cross-domain lists and audit per-domain completeness before cross-analysis."""
    cleaned = dict(data)
    audits: List[Dict[str, Any]] = []

    list_targets: Sequence[tuple[str, str, str, Sequence[str], Sequence[str]]] = (
        ("enterprise", "holders", "股东明细", ("name", "holderName", "股东名称"), ()),
        ("enterprise", "investments", "对外投资", ("name", "entName", "被投资企业"), ()),
        ("enterprise", "persons", "主要人员", ("name", "personName", "姓名", "position"), ()),
        ("risk", "court_hearings", "开庭公告", ("relatedCaseNumber", "caseId", "caseNo", "caseNumber", "caCaseNo", "案号", "publishDate"), ("hearingDate", "courtTime", "publishDate")),
        ("risk", "restrictions", "限制高消费", ("efCaseNumber", "caseNo", "案号", "efLimitedPersonCasePublishTime"), ("efLimitedPersonCasePublishTime", "efCaseCreateTime", "publishDate")),
        ("risk", "penalties", "行政处罚", ("punishId", "penaltyNo", "文号", "punishDecisionDate"), ("punishDecisionDate", "penaltyDate", "publishDate")),
        ("risk", "anomalies", "经营异常", ("createReason", "reason", "createDate"), ("createDate", "removeDate", "inDate", "outDate")),
        ("risk", "serious_violations", "严重违法", ("putReason", "reason", "putDate"), ("putDate", "removeDate", "createDate")),
        ("risk", "tax_arrears", "欠税公告", ("taxType", "authority", "publishDate"), ("publishDate", "createDate")),
        ("risk", "bankruptcy", "破产重整", ("brId", "caseNumber", "brHandlingCourt"), ("brPublishDate", "publishDate")),
        ("risk", "mortgages", "动产抵押", ("mortgageRegNum", "登记编号"), ("regDate",)),
        ("bidding", "bidding_info", "招投标明细", ("biddingId", "title", "biddingPublishTime", "publishTime"), ("biddingPublishTime", "publishTime")),
        ("operation", "rankings", "上榜记录", ("rankingListName", "rankingName", "name", "rankingListYear", "year"), ()),
        ("operation", "financing_list", "融资历程", ("financingSeries", "financingRound", "round", "financingTime", "financingDate"), ("financingTime", "financingDate", "date")),
    )

    for dom, key, label, kfields, dfields in list_targets:
        sub = cleaned.get(dom)
        if isinstance(sub, Mapping) and isinstance(sub.get(key), list):
            sub_copy = dict(sub)
            c_rows, aud = _clean_list(sub_copy[key], dataset=label, key_fields=kfields, date_fields=dfields)
            if dom == "risk" and key == "court_hearings" and "hearing_timing_count" in sub_copy:
                timing_rows, _ = _clean_list(
                    sub_copy[key][:sub_copy["hearing_timing_count"]],
                    dataset=label, key_fields=kfields, date_fields=dfields,
                )
                sub_copy["hearing_timing_count"] = len(timing_rows)
            sub_copy[key] = c_rows
            cleaned[dom] = sub_copy
            audits.append(aud)

    domain_completeness: List[Dict[str, Any]] = []
    covered = 0
    for dom_key, dom_label in _DOMAIN_SPECS:
        ok = _effective(cleaned.get(dom_key))
        if ok:
            covered += 1
        domain_completeness.append({
            "domain": dom_label,
            "key": dom_key,
            "status": "已覆盖" if ok else "缺失/空返回",
        })

    raw_total = sum(int(a["raw_count"]) for a in audits)
    dedup_total = sum(int(a["dedup_removed"]) for a in audits)
    clean_total = sum(int(a["clean_count"]) for a in audits)
    anoms: List[Dict[str, str]] = []
    for a in audits:
        anoms.extend(a.get("anomalies") or [])

    comp_pct = round(covered / len(_DOMAIN_SPECS) * 100) if _DOMAIN_SPECS else 0
    parts = [f"8 大直连域完整度 {covered}/{len(_DOMAIN_SPECS)}（{comp_pct}%）；核查跨域明细原始记录 {raw_total} 条，清洗后有效 {clean_total} 条"]
    if dedup_total:
        parts.append(f"跨表归一化去重剔除 {dedup_total} 条")
    if anoms:
        parts.append(f"标注日期异常 {len(anoms)} 处")

    audit_summary = {
        "raw_records": raw_total,
        "dedup_removed": dedup_total,
        "clean_records": clean_total,
        "covered_domains": covered,
        "total_domains": len(_DOMAIN_SPECS),
        "completeness_pct": comp_pct,
        "domain_completeness": domain_completeness,
        "anomaly_count": len(anoms),
        "anomalies": anoms[:10],
        "datasets": audits,
        "summary_text": "；".join(parts) + "。",
    }
    return cleaned, audit_summary
