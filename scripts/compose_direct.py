#!/usr/bin/env python3
"""Direct multi-MCP composition for the full-profile report.

Connects to 8 MCP servers (or reads cached reports for dry-run), runs
cross-domain analysis across all 8 dimensions, and assembles a comprehensive
enterprise profile with cross-dimensional insights, an 8-axis specialty score
matrix, and a structured positioning verdict.

Output payload follows the unified JSON skeleton so render_report.py renders it
unchanged.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
import runpy
import json
import sys
from typing import Any, Dict, List, Mapping, Optional

import mcp_orchestration as orch
import cross_analysis as xa
from risk_time_split import analyze_risk_bundle_dual
from full_profile_model import build_full_profile_model
from fullprof_hygiene import clean_full_profile_data
from fullprof_forensics import build_fullprof_forensics
from fullprof_conclusions import synthesize_fullprof_conclusions
from fullprof_cross_probe import probe_group_contagion_and_synergy
from cross_analysis import (
    _pick,
    _i,
    _base,
    _risk,
    _operation,
    _patent,
    _trademark,
    _bidding,
    _news,
    _recruitment,
    _investments,
)

repair_fusion_caliber = runpy.run_path(str(Path(__file__).with_name("fusion_evidence.py")))["repair_fusion_caliber"]


REPORT_TYPE = "full_profile_direct"
BANNER = "企业综合画像报告"

# --------------------------------------------------------------------------- #
# Per-domain detail extractors
# --------------------------------------------------------------------------- #
_BASE_FIELDS = [
    ("企业名称", ("企业名称", "name", "名称")),
    (
        "统一社会信用代码",
        ("统一社会信用代码", "socialCreditCode", "scCode", "信用代码"),
    ),
    ("法定代表人", ("法定代表人", "legalRepresentative", "法人代表")),
    ("企业类型", ("企业类型", "enterpriseType")),
    ("行业", ("行业", "industry", "industryName")),
    ("注册资本", ("注册资本", "regCapital", "regCapitalValue")),
    ("实缴资本", ("实缴资本", "realCapital", "paidInCapital")),
    ("成立日期", ("成立日期", "foundTime", "成立时间")),
    ("经营状态", ("经营状态", "operStatus")),
    ("注册地址", ("注册地址", "address", "addressValue")),
    ("经营范围", ("经营范围", "businessScope", "business")),
]


def _base_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    base = _base(data)
    out: Dict[str, str] = {}
    for label, keys in _BASE_FIELDS:
        v = _pick(base, *keys)
        if v not in (None, "", "-"):
            out[label] = str(v)
    rate = _pick(base, "资本实缴率", "实缴率")
    if rate:
        out["资本实缴率"] = str(rate)
    return out


_RISK_DIMS = [
    ("失信被执行人", "dishonest", None),
    ("限制高消费", "restrictions", "consumption_restrictions"),
    ("被执行人", "enforcement", "enforcement"),
    ("破产重整", "bankruptcy", "bankruptcy"),
    ("严重违法", "serious_violations", "serious_violations"),
    ("欠税公告", "tax_arrears", "tax_arrears"),
    ("行政处罚", "penalties", "penalties"),
    ("经营异常", "anomalies", "anomalies"),
    ("开庭公告", "court_hearings", "court_hearings"),
    ("裁判文书", "judgments", "judgments"),
    ("法院公告", "court_announcements", "court_announcements"),
    ("动产抵押", "mortgages", "chattel_mortgage"),
]


def _compute_risk_dual_track(data: Mapping[str, Any]) -> Dict[str, Any]:
    """Wire Wave 0 risk_time_split.analyze_risk_bundle_dual on normalized + paginated risk bundle."""
    risk = _risk(data)
    lp = risk.get("litigation_profile") if isinstance(risk.get("litigation_profile"), Mapping) else None
    hearings = risk.get("court_hearings")
    if isinstance(hearings, list):
        hearings = hearings[:risk.get("hearing_timing_count")]

    def _wrap_list(items: Any, total: Any) -> Optional[Dict[str, Any]]:
        lst = items if isinstance(items, list) else []
        tot = _i(total)
        if not lst and not tot:
            return None
        return {"resultList": lst, "total": tot if tot is not None else len(lst)}

    dual = analyze_risk_bundle_dual(
        litigation_profile=lp,
        penalties=_wrap_list(risk.get("penalties"), risk.get("penalties_total")),
        anomalies=_wrap_list(risk.get("anomalies"), risk.get("anomalies_total")),
        serious_violations=_wrap_list(risk.get("serious_violations"), risk.get("serious_violations_total")),
        consumption_restrictions=_wrap_list(risk.get("restrictions"), risk.get("restrictions_total")),
        tax_arrears=_wrap_list(risk.get("tax_arrears"), risk.get("tax_arrears_total")),
        court_hearings=_wrap_list(hearings, risk.get("court_hearings_total")),
        bankruptcy=_wrap_list(risk.get("bankruptcy"), risk.get("bankruptcy_total")),
        chattel_mortgage=_wrap_list(risk.get("mortgages"), risk.get("mortgages_total")),
    )
    if "hearing_timing_count" in risk and not dual["current_items"]:
        dual["verdict"] = "近期司法情况待核（开庭公告时效计数覆盖来源起始样本）"
    return dual


def _risk_dim_rows(data: Mapping[str, Any], dual: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
    risk = _risk(data)
    lit = xa._litigation_summary(data)
    dims = (dual or {}).get("dimensions") if isinstance(dual, Mapping) and isinstance(dual.get("dimensions"), Mapping) else {}
    rows: List[Dict[str, Any]] = []
    for label, key, dual_key in _RISK_DIMS:
        count = 0
        if key == "dishonest":
            count = _i(lit.get("dishonest")) or 0
        elif key == "enforcement":
            count = _i(lit.get("executed")) or 0
        elif key == "judgments":
            count = _i(lit.get("judgments")) or 0
        elif key == "court_announcements":
            count = _i(lit.get("announcements")) or 0
        else:
            val = risk.get(key)
            tot = _i(risk.get(key + "_total"))
            if tot is not None and tot > 0:
                count = tot
            elif isinstance(val, list) and val:
                count = len(val)
        if not count:
            continue
        dinfo = dims.get(dual_key) if (dual_key and isinstance(dims.get(dual_key), Mapping)) else {}
        if key == "dishonest":
            cur_s, hist_s, latest_s = f"{count}（当前重大风险）", "-", "-"
        elif dinfo:
            cur_n = int(dinfo.get("current") or 0)
            hist_n = int(dinfo.get("historical") or 0)
            cur_s = str(cur_n)
            hist_s = str(hist_n)
            latest_s = str(dinfo.get("latest_current") or dinfo.get("latest_historical") or "-")
        else:
            cur_s, hist_s, latest_s = "-", "-", "-"
        rows.append({
            "风险维度": label,
            "记录数": str(count),
            "当前存续/近12月": cur_s,
            "历史/12月前": hist_s,
            "最新日期": latest_s,
        })
    return rows


def _hearing_rows(data: Mapping[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    risk = _risk(data)
    records = risk.get("court_hearings") or []
    if "hearing_timing_count" in risk and len(records) > 25:
        records = [records[i * (len(records) - 1) // 24] for i in range(25)]
    for h in records[:25]:
        if not isinstance(h, dict):
            continue
        case_no = _pick(h, "relatedCaseNumber", "caseNo", "caseNumber", "caCaseNo", "案号")
        hearing_date = _pick(
            h,
            "hearingDate",
            "courtTime",
            "startDate",
            "publishDate",
            "noticeDate",
            "开庭日期",
            "发布日期",
        )
        related_party = _pick(
            h,
            "enterpriseName",
            "partyName",
            "relatedEntity",
            "当事人",
            "相关主体",
        )
        if not related_party and isinstance(h.get("caseRelatedPerson"), list):
            names = [
                str(p.get("name") or "").strip()
                for p in h["caseRelatedPerson"]
                if isinstance(p, Mapping) and str(p.get("name") or "").strip()
            ]
            if names:
                related_party = "、".join(names[:3])
        rows.append(
            {
                "案号": str(case_no or "-"),
                "案由": str(_pick(h, "case_reason", "caseReason", "案由") or "-"),
                "法院": str(_pick(h, "publishUnit", "court", "法院") or "-"),
                "相关主体": str(related_party or "-"),
                "开庭/发布日期": str(hearing_date or "-"),
                "公告类型": str(_pick(h, "caseType", "公告类型") or "开庭公告"),
                "去重键状态": (
                    "案号+日期可用"
                    if case_no and hearing_date
                    else "缺少案号或日期，无法逐案去重"
                ),
            }
        )
    return rows


def _hearing_note(data: Mapping[str, Any], rows: List[Dict[str, Any]]) -> str:
    total = _risk(data).get("court_hearings_total")
    total_text = total if total is not None else "未知"
    fields = ("案号", "开庭/发布日期", "相关主体")
    retained = [
        label for label in fields if any(str(row.get(label) or "-") != "-" for row in rows)
    ]
    if retained:
        retention = "；上游已返回 " + "、".join(retained) + "，可用于人工去重"
    else:
        retention = "；上游未返回案号/日期/主体，无法逐案去重"
    sample_note = (
        " 明细沿来源排序分段抽取，时效计数和日期覆盖来源起始样本。"
        if "hearing_timing_count" in _risk(data) else ""
    )
    return (
        f"报告总量 {total_text} 条（当前展示 {len(rows)} 条）"
        f"{retention}；展示条数不等于去重后案件数"
    ) + sample_note


def _patent_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    pat = _patent(data)
    out: Dict[str, str] = {}
    for label, key in [
        ("专利总数", "patentCount"),
        ("发明申请", "inventionAppPatentCount"),
        ("发明授权", "inventionLicPatentCount"),
        ("实用新型", "utilityModelPatentCount"),
        ("外观设计", "appearanceDesignPatentCount"),
    ]:
        v = _i(pat.get(key))
        if v is not None:
            out[label] = str(v)
    tot = _i(pat.get("patentCount")) or 0
    inv_app = _i(pat.get("inventionAppPatentCount")) or 0
    inv_lic = _i(pat.get("inventionLicPatentCount")) or 0
    if tot > 0 and (inv_app or inv_lic):
        inv_pct = (inv_app + inv_lic) / tot * 100.0
        out["发明类专利占比（约）"] = f"约 {inv_pct:.1f}%（发明申请 {inv_app} + 发明授权 {inv_lic}）"
    return out


def _trademark_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    tm = _trademark(data)
    out: Dict[str, str] = {}
    tm_tot = _i(tm.get("tmCount"))
    if tm_tot is not None:
        out["商标总数"] = str(tm_tot)
    tm_valid = _i(tm.get("tmValidNumber"))
    if tm_valid is None:
        tm_valid = _i(tm.get("validTmCount"))
    if tm_valid is not None:
        out["有效商标"] = str(tm_valid)
    tm_inv = _i(tm.get("tmInvalidNumber"))
    if tm_inv is not None:
        out["无效商标"] = str(tm_inv)
    tm_yr = _i(tm.get("tmNumberThisYear"))
    if tm_yr is not None:
        out["本年新增商标"] = str(tm_yr)
    tm_types = tm.get("tmTypeList") or []
    type_cnt = _i(tm.get("tmTypeCount")) or (len(tm_types) if isinstance(tm_types, list) else 0)
    if type_cnt:
        out["覆盖类别数"] = f"{type_cnt} 类"
    if tm_types:
        preview = "、".join(str(t) for t in tm_types[:8])
        out["覆盖类别"] = f"{preview}（共 {len(tm_types)} 类）" if len(tm_types) > 8 else preview
    return out


def _bidding_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    bid = _bidding(data)
    out: Dict[str, str] = {}
    for label, key in [
        ("招投标参与", "bidding_total"),
        ("中标次数", "winbidCount"),
        ("招标次数", "tenderCount"),
    ]:
        v = _i(bid.get(key))
        if v:
            out[label] = str(v)
    areas = bid.get("winbidAreaStat") or []
    if isinstance(areas, list) and areas:
        out["中标覆盖省份数"] = f"{len(areas)} 省/区/市"
        top_areas = sorted(
            [a for a in areas if isinstance(a, Mapping) and a.get("area")],
            key=lambda x: _i(x.get("count")) or 0,
            reverse=True,
        )[:4]
        if top_areas:
            out["高频中标区域"] = "、".join(f"{a['area']}({a.get('count', 0)})" for a in top_areas)
    amt_stats = bid.get("winbidAmountStatList") or []
    if isinstance(amt_stats, list) and amt_stats:
        large_cnt = 0
        large_pct = 0.0
        for row in amt_stats:
            if not isinstance(row, Mapping):
                continue
            rng = str(row.get("range") or "").strip()
            if rng.startswith(("100万", "500万", "1000万")) or "≥100" in rng or "100万以上" in rng:
                large_cnt += _i(row.get("count")) or 0
                try:
                    large_pct += float(row.get("percent") or 0)
                except (TypeError, ValueError):
                    pass
        if large_cnt > 0:
            out["大额中标(≥100万)"] = f"{large_cnt} 次（约占 {large_pct:.1f}%）"
    return out


def _news_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    news = _news(data)
    out: Dict[str, str] = {}
    # Live and cached normalizers use different keys; accept both instead of
    # silently dropping the whole 舆情 section.
    stats = news.get("sentiment_stats") or news.get("newsSentimentStats") or {}
    for label, key in [
        ("正面舆情", "positive"),
        ("负面舆情", "negative"),
        ("中立舆情", "neutral"),
        ("未知情感", "unknown"),
    ]:
        v = _i(stats.get(key))
        if v is not None:
            out[label] = str(v)
    return out


def _operation_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    op = _operation(data)
    scale = op.get("scale") or {}
    out: Dict[str, str] = {}
    for label, keys in [
        ("人员规模", ("staff", "人员规模", "enterpriseScale")),
        ("年营业额", ("turnover", "年营业额", "annualTurnover")),
    ]:
        v = _pick(scale, *keys)
        if v not in (None, "", "-"):
            out[label] = str(v)
    fin_n = _i(op.get("financing_count"))
    if fin_n is not None:
        out["融资轮次"] = str(fin_n)
    fin_list = op.get("financing_list") or []
    if isinstance(fin_list, list) and fin_list and isinstance(fin_list[0], Mapping):
        f0 = fin_list[0]
        f_ser = str(f0.get("financingSeries") or f0.get("round") or "-")
        f_dt = str(f0.get("financingTime") or f0.get("date") or "-")
        f_amt = str(f0.get("financingAmount") or f0.get("amount") or "未透露")
        out["最近融资动态"] = f"{f_dt} · {f_ser}（{f_amt}）"
    rankings = op.get("rankings") or []
    rk_tot = _i(op.get("rankings_total")) or len(rankings)
    if rk_tot:
        out["权威上榜记录"] = f"{rk_tot} 次"
        rep_rks = []
        for rk in rankings[:3]:
            if isinstance(rk, Mapping):
                rn = str(rk.get("rankingListName") or rk.get("name") or "").strip()
                r_no = rk.get("rank")
                if rn:
                    rep_rks.append(f"{rn}(第{r_no}名)" if r_no else rn)
        if rep_rks:
            out["代表性榜单"] = "；".join(rep_rks)
    trends = op.get("trends") if isinstance(op.get("trends"), Mapping) else {}
    quals = trends.get("qualificationIn12MonthList") or trends.get("qualificationIn6MonthList") or []
    if isinstance(quals, list) and quals:
        out["近12月新增资质"] = "、".join(str(q) for q in quals if q)
    dyn_flags = []
    if trends.get("isStaffExpandIn6Month") == 1 or trends.get("isStaffExpandIn3Month") == 1:
        dyn_flags.append("人员扩张")
    if trends.get("isFoundSubsidiaryIn3Month") == 1:
        dyn_flags.append("新设子公司")
    if trends.get("isExpandNewCityIn12Month") == 1:
        dyn_flags.append("跨城拓展")
    if trends.get("isDiffAreaWinBidIn12Month") == 1:
        dyn_flags.append("异地中标活跃")
    if dyn_flags:
        out["近12月经营动态"] = "、".join(dyn_flags)
    return out


def _ranking_rows(data: Mapping[str, Any]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for rk in (_operation(data).get("rankings") or [])[:30]:
        if not isinstance(rk, Mapping):
            continue
        rows.append({
            "榜单名称": str(rk.get("rankingListName") or rk.get("rankingName") or rk.get("name") or "-"),
            "年份": str(rk.get("rankingListYear") or rk.get("year") or "-"),
            "排名": str(rk.get("rank") if rk.get("rank") not in (None, "") else "-"),
            "榜单级别": str(rk.get("rankingListLevel") or rk.get("rankingListType") or "-"),
            "发布机构": str(rk.get("rankingListInstitution") or "-"),
        })
    return rows


def _financing_rows(data: Mapping[str, Any]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for f in (_operation(data).get("financing_list") or [])[:25]:
        if not isinstance(f, Mapping):
            continue
        invs = f.get("investorList")
        inv_txt = "、".join(str(x) for x in invs[:5] if x) if isinstance(invs, list) else str(invs or "-")
        rows.append({
            "融资日期": str(f.get("financingTime") or f.get("financingDate") or f.get("date") or "-"),
            "融资轮次": str(f.get("financingSeries") or f.get("financingRound") or f.get("round") or "-"),
            "融资金额": str(f.get("financingAmount") or f.get("amount") or "-"),
            "投资方": inv_txt or "-",
        })
    return rows


def _recruitment_kv(data: Mapping[str, Any]) -> Dict[str, str]:
    rec = _recruitment(data)
    out: Dict[str, str] = {}
    for label, key in [("当前在招", "current"), ("近三月招聘", "last_3m"), ("近三月岗位数", "last_3m_jobs")]:
        v = _i(rec.get(key))
        if v is not None:
            out[label] = str(v)
    current = _i(rec.get("current"))
    last3 = _i(rec.get("last_3m"))
    if current is not None and last3 is not None and current == last3:
        out["窗口口径"] = (
            "上游当前值与近三月值相同，两个时间窗口不可区分；"
            "不能视为两次独立招聘信号"
        )
    sal = rec.get("avg_salary")
    if sal not in (None, "", "-"):
        try:
            out["平均薪酬"] = f"{float(str(sal).replace(',', '')):.2f} 元/月"
        except (TypeError, ValueError):
            out["平均薪酬"] = str(sal)
    pos_kw = rec.get("position_keywords") or []
    if pos_kw:
        out["核心岗位方向"] = "、".join(str(x) for x in pos_kw[:6] if x)
    biz_kw = rec.get("business_keywords") or []
    if biz_kw:
        out["业务职能关键词"] = "、".join(str(x) for x in biz_kw[:6] if x)
    welfare = rec.get("welfare") or []
    if welfare:
        out["福利与雇主标签"] = "、".join(str(x) for x in welfare[:10] if x)
    return out


# --------------------------------------------------------------------------- #
# Payload assembly
# --------------------------------------------------------------------------- #
def _call_numbers(calls: Any) -> Dict[str, Any]:
    numbers: Dict[str, Any] = {}
    win_counts: List[int] = []
    if not isinstance(calls, list):
        return numbers
    for call in calls:
        if not isinstance(call, dict):
            continue
        for evidence in call.get("numeric_evidence") or []:
            if not isinstance(evidence, dict):
                continue
            path = str(evidence.get("path") or "")
            value = evidence.get("value")
            if path in (
                "newsSentimentStats.positive",
                "newsSentimentStats.negative",
                "newsSentimentStats.neutral",
                "newsSentimentStats.unknown",
            ):
                numbers[path.rsplit(".", 1)[-1]] = _i(value)
            elif path.startswith("winbidStatList[") and path.endswith(".count"):
                count = _i(value)
                if count is not None:
                    win_counts.append(count)
    if win_counts:
        numbers["winbidCount"] = sum(win_counts)
    return numbers


def _quality_nonempty(value: Any) -> bool:
    """0/False are real values; only None/''/[]/{} count as empty."""
    if value is None or value == "":
        return False
    if isinstance(value, dict):
        return any(_quality_nonempty(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_quality_nonempty(v) for v in value)
    return True


def _refresh_quality_report(report: Dict[str, Any]) -> None:
    data_source = report.get("data_source")
    core = report.get("core_analysis")
    if not isinstance(data_source, dict) or not isinstance(core, dict):
        return
    sections = core.get("sections")
    if not isinstance(sections, list):
        return
    declared = [s for s in sections if isinstance(s, dict)]
    populated = sum(
        1 for section in declared if _quality_nonempty(core.get(section.get("key")))
    )
    quality = data_source.get("quality_report")
    if not isinstance(quality, dict):
        quality = {}
    # The composer declares every section it attempted before empty bodies are
    # dropped. Keep that declared total so a review pass cannot turn missing
    # dimensions into a false 100% coverage; grow it only when a section was
    # added, and fall back to the current count for foreign payloads.
    try:
        previous_total = int(quality.get("total_sections") or 0)
    except (TypeError, ValueError):
        previous_total = 0
    total = max(len(declared), populated, previous_total)
    quality["total_sections"] = total
    quality["populated_sections"] = populated
    quality["empty_sections"] = max(0, total - populated)
    quality["coverage_pct"] = round(populated / total * 100) if total else 0
    data_source["quality_report"] = quality


def apply_content_review(
    report: Mapping[str, Any], calls: Any = None
) -> Dict[str, Any]:
    """Offline content repair for a frozen full-profile report.

    ``calls`` is optional frozen calls.json evidence. When supplied, it restores
    the 舆情 section and negative/win counts that the old composer dropped; no
    MCP call is made.
    """
    reviewed = json.loads(json.dumps(report, ensure_ascii=False))
    old_conflict = "上游原等级与司法记录冲突待核验"
    new_conflict = "上游风险等级未在报告中保留；司法暴露需人工核验"
    for key in ("abstract", "summary"):
        if old_conflict in str(reviewed.get(key) or ""):
            reviewed[key] = str(reviewed[key]).replace(old_conflict, new_conflict)
    verdict = reviewed.get("verdict")
    if isinstance(verdict, dict):
        for key in ("summary", "level"):
            if old_conflict in str(verdict.get(key) or ""):
                verdict[key] = str(verdict[key]).replace(old_conflict, new_conflict)
    for metric in reviewed.get("metrics") or []:
        if metric.get("label") == "上游风险评分":
            metric["hint"] = (
                "上游原始评分；来源未说明阈值或方向，"
                "存在司法暴露时不得解读为低风险"
            )
    for record in reviewed.get("representative_records") or []:
        if old_conflict in str(record.get("关键记录") or ""):
            record["关键记录"] = str(record["关键记录"]).replace(
                old_conflict, new_conflict
            )

    core = reviewed.get("core_analysis")
    if isinstance(core, dict):
        rec = core.get("fp_recruitment")
        if isinstance(rec, dict):
            current = _i(rec.get("当前在招"))
            last3 = _i(rec.get("近三月招聘"))
            if current is not None and last3 is not None and current == last3:
                rec["窗口口径"] = (
                    "上游当前值与近三月值相同，两个时间窗口不可区分；"
                    "不能视为两次独立招聘信号"
                )
            salary = rec.get("平均薪酬")
            try:
                rec["平均薪酬"] = f"{float(str(salary).replace(',', '')):.2f} 元/月"
            except (TypeError, ValueError):
                pass
        hearing_rows = core.get("fp_hearings")
        pagination = (reviewed.get("data_source") or {}).get("pagination") or {}
        hearing_paging = pagination.get("开庭公告明细") or {}
        if isinstance(hearing_rows, list) and hearing_paging.get("collection_mode") != "stratified_page_position":
            retained = [
                label
                for label in ("案号", "开庭/发布日期", "相关主体")
                if any(str(row.get(label) or "-") != "-" for row in hearing_rows)
            ]
            for section in core.get("sections") or []:
                if section.get("key") == "fp_hearings":
                    section["note"] = (
                        "展示条数不等于去重后案件数；"
                        + (
                            "上游已返回 " + "、".join(retained) + "，可用于人工去重"
                            if retained
                            else "上游未返回案号/日期/主体，无法逐案去重"
                        )
                    )
        subject = reviewed.get("subject") or {}
        # An unconfirmed subject is a same-name search lead; do not attach
        # calls.json facts to it.
        numbers = (
            _call_numbers(calls) if subject.get("resolved") is not False else {}
        )
        sentiment = {
            label: numbers.get(key)
            for key, label in (
                ("positive", "正面舆情"),
                ("negative", "负面舆情"),
                ("neutral", "中立舆情"),
                ("unknown", "未知情感"),
            )
            if numbers.get(key) is not None
        }
        if sentiment and "fp_news" not in core:
            core["fp_news"] = sentiment
            sections = core.get("sections")
            if isinstance(sections, list):
                spec = {
                    "key": "fp_news",
                    "title": "舆情健康度",
                    "kind": "kv",
                    "note": "正面/负面/中立情感分布；需复核样本、时间和相关性",
                }
                index = next(
                    (
                        i
                        for i, section in enumerate(sections)
                        if section.get("key") == "fp_risk_dims"
                    ),
                    len(sections),
                )
                sections.insert(index, spec)
            quality = (reviewed.get("data_source") or {}).get("quality_report")
            if isinstance(quality, dict):
                total = int(quality.get("total_sections") or len(sections or []))
                populated = int(quality.get("populated_sections") or 0) + 1
                quality["populated_sections"] = populated
                quality["empty_sections"] = max(0, total - populated)
                quality["coverage_pct"] = round(populated / total * 100) if total else 0
        negative = numbers.get("negative")
        if negative is not None and not any(
            m.get("label") == "负面舆情" for m in reviewed.get("metrics") or []
        ):
            reviewed.setdefault("metrics", []).append(
                {
                    "label": "负面舆情",
                    "value": str(negative),
                    "hint": "负面情感条数；需复核样本、时间和相关性，不作法律定性",
                }
            )
        win_count = numbers.get("winbidCount")
        if win_count is not None:
            bidding_kv = core.get("fp_bidding")
            if isinstance(bidding_kv, dict) and "中标次数" not in bidding_kv:
                bidding_kv["中标次数"] = str(win_count)
            for metric in reviewed.get("metrics") or []:
                if metric.get("label") == "招投标参与" and metric.get("hint") == "市场活跃度信号":
                    metric["hint"] = "招投标公开记录数，不等同中标次数"
                if metric.get("label") == "中标记录":
                    break
            else:
                reviewed.setdefault("metrics", []).append(
                    {
                        "label": "中标记录",
                        "value": str(win_count),
                        "hint": "中标标的统计合计；不代表收入、履约或市场份额",
                    }
                )
    caliber = reviewed.get("caliber")
    if isinstance(caliber, dict):
        scope = str(caliber.get("data_scope") or "")
        sections = (reviewed.get("core_analysis") or {}).get("sections") or []
        parts = scope.split("个明细章节")
        if len(parts) == 2 and isinstance(sections, list):
            prefix = parts[0].rstrip()
            digits = ""
            for char in reversed(prefix):
                if not char.isdigit():
                    break
                digits = char + digits
            if digits:
                caliber["data_scope"] = (
                    f"{prefix[:-len(digits)]}{len(sections)}"
                    f" 个明细章节{parts[1]}"
                )
        note = "内容整理仅使用报告及既有调用记录中的字段，未新增推断。"
        if note not in str(caliber.get("limit") or ""):
            caliber["limit"] = str(caliber.get("limit") or "") + note
    _refresh_quality_report(reviewed)
    return reviewed


def build_direct_payload(
    enterprise: str, keyword_type: str, *, dry_run: bool, skills_root: str,
    max_pages: Optional[int] = None, calls: Any = None,
    deep_probe: bool = False, probe_top: int = 10,
) -> Dict[str, Any]:
    data = orch.collect_direct(
        enterprise, keyword_type, dry_run=dry_run, skills_root=skills_root,
        detail_max_pages=max_pages,
    )
    data, data_hygiene = clean_full_profile_data(data)
    risk_dual_track = _compute_risk_dual_track(data)
    data["risk_dual_track"] = risk_dual_track
    meta = data.get("_meta") or {}
    evidence = calls
    if evidence is None:
        evidence = data.get("calls")
    if evidence is None:
        evidence = meta.get("calls")
    resolved = meta.get("resolved") or {}
    canon = resolved.get("enterprise") or enterprise
    errors = meta.get("errors") or {}
    source_mode = "live_mcp" if meta.get("source") == "live" else "cached_reports"
    identity_base = _base(data)
    identity_name = str(_pick(identity_base, "企业名称", "name", "名称") or "").strip()
    identity_code = str(
        _pick(identity_base, "统一社会信用代码", "socialCreditCode", "信用代码") or ""
    ).strip()
    subject_confirmed = (
        identity_name not in ("", "-")
        and identity_code not in ("", "-")
        and identity_name == canon
    )
    subject_reason = (
        "工商基础信息中的企业名称和统一社会信用代码已返回"
        if subject_confirmed
        else "工商基础信息未返回可核验企业名称及统一社会信用代码"
    )

    if errors:
        for k, msg in list(errors.items())[:5]:
            print(f"⚠️  工具调用失败 [{k}]: {msg[:120]}", file=sys.stderr)

    cross = xa.analyze(data)
    verdict = dict(cross["verdict"])
    scores: Dict[str, Any] = {"items": [], "average": None}
    factual_metric_labels = {
        "上游风险评分",
        "对外投资",
        "专利数量",
        "商标数量",
        "招投标参与",
        "舆情总数",
        "行政处罚",
        "注册资本",
        "资本实缴率",
        "融资轮次",
        "权威上榜",
        "在招岗位",
        "失信被执行人",
        "限制高消费",
        "破产重整",
        "被执行人",
        "开庭公告",
        "负面舆情",
        "中标记录",
        "经营异常",
        "股东数量",
    }
    cross["metrics"] = [
        dict(item)
        for item in cross["metrics"]
        if item.get("label") in factual_metric_labels
    ]
    cross["section_specs"] = [
        spec for spec in cross["section_specs"] if spec.get("key") != "fp_specialty"
    ]
    cross["section_data"].pop("fp_specialty", None)
    judicial_exposure = bool(
        (_i(_risk(data).get("court_hearings_total")) or 0)
        or (_i(_risk(data).get("restrictions_total")) or 0)
    )
    cross["insights"] = [
        item
        for item in cross["insights"]
        if "评分" not in str(item)
        and "观察值" not in str(item)
        and not (judicial_exposure and "上游风险等级" in str(item))
    ]
    verdict["specialty_average"] = None
    upstream_level = str(_risk(data).get("level") or "").strip()
    if upstream_level:
        risk_level_display = (
            f"{upstream_level}，另有司法记录需要核实"
            if judicial_exposure and not any(
                token in upstream_level for token in ("高", "严重")
            )
            else upstream_level
        )
    else:
        risk_level_display = (
            "上游未返回风险等级（司法暴露需人工核验）"
            if judicial_exposure
            else "上游未返回风险等级"
        )
    verdict["key_concerns"] = [
        concern
        for concern in verdict.get("key_concerns", [])
        if concern != "创新实力偏弱"
    ]
    if not subject_confirmed:
        verdict.update(
            level="主体未确认",
            recommendation="仅作具名检索线索",
            summary="工商名称与统一社会信用代码未同时确认；返回内容不得归属于目标主体，不作综合画像评级。",
            blockers=[],
            key_concerns=["主体身份未确认"],
        )
    elif verdict.get("blockers"):
        verdict.update(
            level="当前存在重大风险（暂不作综合评级）",
            recommendation="人工司法核验",
            summary=f"公开记录显示以下仍然存续的司法或合规风险：{'、'.join(verdict['blockers'])}；建议优先核实案件进展及其对履约的影响。",
        )
    else:
        cur_n = int(risk_dual_track.get("current_count") or 0)
        hist_n = int(risk_dual_track.get("historical_count") or 0)
        verdict.update(
            level="公开记录中未见当前重大风险" if not verdict.get("key_concerns") else "公开记录中未见当前重大风险，近期事项需核查",
            recommendation="正常推进并核验关注项" if verdict.get("key_concerns") else "可按常规程序核查",
            summary=(
                f"已核查的公开记录中未发现当前存续的失信、限制高消费、破产或严重违法事项；"
                f"近12个月风险记录涉及 {cur_n} 项、12个月前历史记录 {hist_n} 项"
                "。建议核查近期涉诉或执行记录的处理进度。"
            ),
        )
    core_risk_keys = {"risk_score", "risk_litigation", "risk_hearings", "risk_restrictions"}
    risk_errors = any(str(key) in core_risk_keys for key in errors)
    evidence_gate = (
        subject_confirmed and xa._risk_evidence_known(data) and not risk_errors
    )
    if not evidence_gate:
        cross["insights"] = (
            []
            if not subject_confirmed
            else [
                item
                for item in cross["insights"]
                if not any(
                    word in str(item.get("feature") or "")
                    for word in ("风险", "司法", "诉讼")
                )
            ]
        )

    sections: List[Dict[str, Any]] = []
    core: Dict[str, Any] = {}
    attempted_sections = 0

    def _effective(value: Any) -> bool:
        if value in (None, "", "-", [], {}):
            return False
        if isinstance(value, dict):
            return any(_effective(v) for v in value.values())
        if isinstance(value, list):
            return any(_effective(v) for v in value)
        return True

    def _add(spec: Dict[str, Any], body: Any) -> None:
        nonlocal attempted_sections
        attempted_sections += 1
        key = spec["key"]
        if spec.get("kind") == "radar":
            sections.append(spec)
            if body:
                core[key] = body
            return
        if _effective(body):
            sections.append(spec)
            core[key] = body

    # 工商基础
    _add(
        {
            "key": "fp_base",
            "title": "工商基础信息",
            "kind": "kv",
            "note": "工商登记 + 经营范围",
        },
        _base_kv(data),
    )

    # cross-analysis sections (shareholders, investments, specialty matrix)
    for spec in cross["section_specs"]:
        _add(spec, cross["section_data"].get(spec["key"]))

    # 创新储备（专利 + 商标）
    pat_kv = _patent_kv(data)
    tm_kv = _trademark_kv(data)
    innovation_kv = {**pat_kv, **tm_kv}
    _add(
        {
            "key": "fp_innovation",
            "title": "专利与商标公开统计",
            "kind": "kv",
            "note": "专利与商标公开字段事实统计；未核验权属、有效性、质量或同行分母，不推断技术壁垒与品牌保护强度",
        },
        innovation_kv,
    )

    # 招投标表现
    _add(
        {
            "key": "fp_bidding",
            "title": "招投标公开统计",
            "kind": "kv",
            "note": "中标、招标与采购公开记录事实统计；未核验金额、履约结果或同行分母，不推断市场强弱",
        },
        _bidding_kv(data),
    )

    # 舆情健康
    _add(
        {
            "key": "fp_news",
            "title": "舆情健康度",
            "kind": "kv",
            "note": "正面/负面/中立情感分布",
        },
        _news_kv(data),
    )

    # 风险评分 gauge + 风险维度统计 — paired
    risk_score = _i(_risk(data).get("score"))
    if risk_score is not None:
        _add(
            {
                "key": "fp_risk_gauge",
                "title": "综合风险评分",
                "kind": "gauge",
                "chart": {"value_key": "风险评分", "level_key": "风险等级", "max": 100},
                "note": "评分沿用原始记录，判断风险时还需核对司法记录",
                "pair_with": "fp_risk_dims",
            },
            {"风险评分": risk_score, "风险等级": risk_level_display},
        )
    _add(
        {
            "key": "fp_risk_dims",
            "title": "风险维度统计（含时效分层）",
            "kind": "table",
            "note": "各风险维度独立计数（含当前存续/近12月与历史12月前拆分）" + (
                "。开庭公告的时效计数和日期只覆盖来源起始样本。"
                if "hearing_timing_count" in _risk(data) else ""
            ),
            "columns": [
                ("风险维度", "风险维度"),
                ("记录数", "记录数"),
                ("当前存续/近12月", "当前存续/近12月"),
                ("历史/12月前", "历史/12月前"),
                ("最新日期", "最新日期"),
            ],
        },
        _risk_dim_rows(data, risk_dual_track),
    )

    # 风险明细
    _add(
        {
            "key": "fp_hearings",
            "title": "开庭公告明细",
            "kind": "table",
            "note": _hearing_note(data, _hearing_rows(data)),
            "columns": [
                ("案号", "案号"),
                ("案由", "案由"),
                ("法院", "法院"),
                ("相关主体", "相关主体"),
                ("开庭/发布日期", "开庭/发布日期"),
                ("公告类型", "公告类型"),
                ("去重键状态", "去重键状态"),
            ],
        },
        _hearing_rows(data),
    )

    # 经营
    _add(
        {
            "key": "fp_operation",
            "title": "经营规模与资本运作",
            "kind": "kv",
            "note": "人员规模 / 营业额 / 融资 / 权威榜单 / 新增资质",
        },
        _operation_kv(data),
    )
    _add(
        {
            "key": "fp_rankings",
            "title": "权威企业上榜明细",
            "kind": "table",
            "note": "分页拉取的公开权威企业榜单入榜记录",
            "columns": [
                ("榜单名称", "榜单名称"),
                ("年份", "年份"),
                ("排名", "排名"),
                ("榜单级别", "榜单级别"),
                ("发布机构", "发布机构"),
            ],
        },
        _ranking_rows(data),
    )
    _add(
        {
            "key": "fp_financing",
            "title": "历史融资历程明细",
            "kind": "table",
            "note": "公开披露的历次融资轮次、金额与投资方",
            "columns": [
                ("融资日期", "融资日期"),
                ("融资轮次", "融资轮次"),
                ("融资金额", "融资金额"),
                ("投资方", "投资方"),
            ],
        },
        _financing_rows(data),
    )

    # 招聘
    _add(
        {
            "key": "fp_recruitment",
            "title": "招聘公开统计",
            "kind": "kv",
            "note": "招聘平台公开字段事实统计；“当前/近三月”为上游窗口标签，未返回精确观察起止日期，不能单独证明经营动能、扩张结果或履约能力",
        },
        _recruitment_kv(data),
    )

    # Metrics
    metrics: List[Dict[str, Any]] = [
        item
        for item in cross["metrics"]
        if item.get("label") not in (None, "", "-")
        and item.get("value") not in (None, "", "-")
    ]
    for item in metrics:
        if item.get("label") == "上游风险评分":
            item["hint"] = "评分沿用原始记录，判断风险时还需核对司法记录"
            if judicial_exposure:
                item.pop("delta", None)
        elif item.get("label") == "专利数量":
            item["hint"] = "专利公开数量；归属、有效性和质量待核验"
        elif item.get("label") == "商标数量":
            item["hint"] = "商标公开数量；归属、状态和类别适用性待核验"
        elif item.get("label") == "招投标参与":
            item["hint"] = "公开记录数量；不代表市场强弱或履约结果"
        elif item.get("label") == "在招岗位":
            item["hint"] = "招聘平台公开数量；不代表经营动能或扩张结果"

    # Insights
    insights: List[Dict[str, Any]] = list(cross["insights"])

    # Representative records
    rep_records: List[Dict[str, str]] = []
    inv_total = _risk(data).get("investments_total") or len(_investments(data))
    if inv_total:
        rep_records.append({"维度": "对外投资", "关键记录": f"对外投资 {inv_total} 家被投企业"})
    ls = xa._litigation_summary(data)
    if ls["executed"]:
        rep_records.append(
            {"维度": "执行风险", "关键记录": f"被执行记录 {ls['executed']} 条"}
        )
    if risk_score is not None:
        rep_records.append(
            {
                "维度": "风险评级",
                "关键记录": f"上游风险评分 {risk_score}（{risk_level_display}）",
            }
        )
    patent_count = _i(_patent(data).get("patentCount"))
    if patent_count:
        rep_records.append({"维度": "创新储备", "关键记录": f"专利 {patent_count} 件"})
    fin_n = _i(_operation(data).get("financing_count"))
    if fin_n:
        rep_records.append({"维度": "资本运作", "关键记录": f"已完成 {fin_n} 轮融资"})
    if not rep_records:
        rep_records.append({"维度": "数据状态", "关键记录": "多维数据覆盖，详见各章节"})

    n_sources = sum(
        1
        for d in (
            data.get("enterprise"),
            data.get("risk"),
            data.get("operation"),
            data.get("patent"),
            data.get("trademark"),
            data.get("bidding"),
            data.get("news"),
            data.get("recruitment"),
        )
        if _effective(d)
    )
    abstract_parts = [
        f"本报告以「{canon}」为分析对象，直接聚合工商、风险、经营、创新、商标、招投标、舆情、招聘 {n_sources} 大维度数据源，",
    ]
    if verdict["blockers"]:
        abstract_parts.append(f"阻断项：{'、'.join(verdict['blockers'])}。")
    abstract_parts.append(verdict["summary"])
    abstract = "".join(abstract_parts)

    if not subject_confirmed:
        sections = []
        core = {}
        metrics = []
        insights = []
        risk_dual_track = {}
        rep_records = [
            {
                "维度": "检索状态",
                "关键记录": "仅形成具名检索线索；工商名称与统一社会信用代码未同时确认，所有返回记录归属待核验",
            }
        ]
        abstract = (
            f"本报告仅记录对关键词「{enterprise}」的具名检索线索。"
            "工商名称与统一社会信用代码未同时确认，返回的风险、投资、专利、经营、商标、标讯、舆情及招聘记录不得归属于目标主体；不作综合画像评级。"
        )

    # Upstream risk scores may remain as explicitly sourced factual metrics,
    # but must never be promoted into this report's own gauge or "综合" chart.
    gauge_keys = {
        str(section.get("key") or "")
        for section in sections
        if section.get("kind") == "gauge"
    }
    if gauge_keys:
        sections = [section for section in sections if section.get("kind") != "gauge"]
        for key in gauge_keys:
            core.pop(key, None)
        attempted_sections = max(0, attempted_sections - len(gauge_keys))

    populated = sum(
        1
        for s in sections
        if s.get("kind") == "radar" or _effective(core.get(s["key"]))
    )
    quality = {
        "total_sections": attempted_sections,
        "populated_sections": populated,
        "empty_sections": attempted_sections - populated,
        "coverage_pct": round(populated / max(1, attempted_sections) * 100),
        "data_sources": n_sources,
        "cross_insights": len(insights),
    }

    report = {
        "report_type": REPORT_TYPE,
        "title": f"{canon} 企业综合画像报告",
        "banner": BANNER,
        "subject": {
            "enterprise": canon,
            "match_raw": enterprise,
            "resolved": subject_confirmed,
            "resolve_reason": subject_reason,
        },
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": [verdict["summary"]]
        + [i["interpretation"] for i in insights[:4]],
        "verdict": verdict,
        "risk_dual_track": risk_dual_track,
        "specialty_scores": scores,
        "metrics": metrics,
        "caliber": {
            "match_target": canon,
            "match_type": f"全维度综合画像（聚合 {n_sources} 大业务域公开数据）",
            "data_scope": f"覆盖 {n_sources}/8 大数据源，{len(sections)} 个明细章节，{len(insights)} 条跨维度洞察",
            "products": [
                "企业大数据",
                "企业风险洞察",
                "企业经营分析",
                "专利大数据",
                "商标大数据",
                "标讯大数据",
                "舆情大数据",
                "招聘大数据",
            ],
            "limit": "未确认主体时所有返回仅为具名检索线索；已确认主体时也仅整理公开事实，不生成自定义评分，并需结合行业适用性、权属核验与财务审计判断。",
        },
        "core_analysis": {**core, "sections": sections},
        "representative_records": rep_records,
        "insights": insights,
        "data_source": {
            "mcp_server": f"{n_sources} MCP（工商/风险/经营/创新/商标/招投标/舆情/招聘）",
            "mcp_servers": list(
                __import__("multi_mcp_client").SERVER_REGISTRY.values()
            ),
            "mode": source_mode,
            "dry_run": dry_run,
            "generated_at": dt.datetime.now()
            .astimezone()
            .isoformat(timespec="seconds"),
            "quality_report": quality,
            "tool_errors": list(errors.keys()) if errors else [],
        },
    }
    if meta.get("source") == "live":
        from common import attach_pagination

        report = attach_pagination(report, meta.get("pagination_payloads") or {})
        call_usage = meta.get("call_usage")
        if isinstance(call_usage, dict) and call_usage:
            report["data_source"]["call_usage"] = call_usage
        pending_sources = meta.get("billing_unconfirmed_sources")
        if pending_sources:
            report["data_source"]["billing_status"] = "unconfirmed"
            report["data_source"]["billing_unconfirmed_sources"] = pending_sources
            report["caliber"]["limit"] += "部分来源的查询计费状态待确认，已保留取得的记录。"
        if max_pages is not None:
            report["caliber"]["limit"] += f"每项明细最多采集 {max_pages} 页。"
        report["caliber"]["limit"] += "各项明细的采集量及披露总量见分页统计。"
        for note in (meta.get("schema_limited") or {}).values():
            report["caliber"]["limit"] += note
    reviewed = apply_content_review(report, evidence)
    reviewed.setdefault("data_source", {})["data_hygiene"] = data_hygiene
    reviewed["data_source"]["enabled_modules"] = {"deep_probe_enabled": bool(deep_probe)}
    fp_model = build_full_profile_model(reviewed, dry_run=dry_run)
    reviewed.setdefault("core_analysis", {})["full_profile"] = fp_model
    probe_res: Optional[Dict[str, Any]] = None
    if (not dry_run) and deep_probe and probe_top > 0 and subject_confirmed:
        sh_raw = (data.get("enterprise") or {}).get("holders") if isinstance(data.get("enterprise"), Mapping) else []
        probe_res = probe_group_contagion_and_synergy(
            canon,
            _investments(data) or fp_model.get("investments") or [],
            sh_raw or fp_model.get("shareholders") or [],
            max_entities=probe_top,
        )
    reviewed["core_analysis"]["fullprof_forensics"] = build_fullprof_forensics(
        reviewed,
        model=fp_model,
        probe_result=probe_res,
        dry_run=dry_run,
        deep_probe_enabled=bool(deep_probe),
    )
    result = synthesize_fullprof_conclusions(reviewed)
    repair_fusion_caliber(result)
    return result
