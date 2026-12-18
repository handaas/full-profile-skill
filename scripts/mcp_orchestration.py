#!/usr/bin/env python3
"""Full-profile MCP orchestration: tool plan + multi-source collection + normalization.

Selects high-value tools across 8 MCP servers, tuned for full-profile comprehensive analysis:

  enterprise  : base_info / holders / investments / key persons
  risk        : score / litigation / hearings / penalties / anomalies /
                consumption-restrictions / chattel-mortgage
  operation   : business-scale / financing / company-trends / rankings
  patent      : patent_stats (专利统计)
  trademark   : profile / stats (商标概况/统计)
  bidding     : win_stats / bidding_info (中标统计/招投标参与)
  news        : news_stats (舆情统计)
  recruitment : trend / employer-profile (扩张活力)

Two collection modes:
  * live  — connect to the 8 MCP servers via MultiMcpClient (richest data)
  * cache — read pre-existing atomic report JSONs (reports_探迹/) for dry-run

Both normalize into the SAME unified structure consumed by cross_analysis.
"""

from __future__ import annotations

import asyncio
import copy
import json
import pathlib
from typing import Any, Dict, List, Mapping, Optional

from common import adaptive_tail_pages, billing_unconfirmed, collect_detail_pages, large_page_plan
from multi_mcp_client import MultiMcpClient, MultiMcpError

# Live detail interfaces traversed against their upstream total. Only tools
# whose input schema accepts pageIndex/pageSize AND that return a detail
# resultList+total are listed here; stats/summary, profile, fuzzy-resolution
# and single-shot interfaces stay one call.
#   key (from build_mcp_calls) -> safe interface label
PAGED_DETAIL_TOOLS: Dict[str, str] = {
    "risk_hearings": "开庭公告明细",
    "risk_restrictions": "限制高消费明细",
    "op_rankings": "企业上榜榜单明细",
    "bid_info": "招投标标讯明细",
}

# Detail-list interfaces that return resultList+total but whose tool input
# schema accepts only ``keyword`` (no pageIndex/pageSize). They stay a single
# call; when upstream total exceeds the rows returned we disclose the gap so
# consumers know the collection cannot be completed.
SCHEMA_LIMITED_DETAIL: Dict[str, str] = {
    "ent_invest": "对外投资明细",
    "ent_person": "主要人员明细",
}

# Upstream hard per-tool pageSize ceilings (prevent validation errors when paginating)
_TOOL_MAX_PAGE_SIZE: Dict[str, int] = {
    "operation_insight_enterprise_rankings": 10,
}

# Default paid-detail budget: 5 pages per detail interface (Wave 0 deep coverage).
# The first page doubles as upstream-total discovery (never refetched), and
# total/remaining counts are disclosed via attach_pagination.
DEFAULT_DETAIL_MAX_PAGES = 5


def _canonical_request_key(domain: str, tool: str, arguments: Mapping[str, Any]) -> str:
    """Canonical identity for a paid request so identical calls are never repaid."""
    return json.dumps(
        [domain, tool, dict(arguments)], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )

# --------------------------------------------------------------------------- #
# Generic extractors
# --------------------------------------------------------------------------- #


def _is_api_error(value: Any) -> bool:
    """Return True for protocol/tool/upstream failures, never for empty data."""
    markers = (
        "接口调用失败",
        "查询失败",
        "状态码：4",
        "状态码：5",
        "error executing tool",
        "unknown tool",
        "validation error",
        "signature",
        "credential",
        "unauthorized",
        "forbidden",
    )
    if value is None:
        return False
    if isinstance(value, str):
        return any(m in value.lower() for m in markers)
    if isinstance(value, dict):
        if (
            value.get("_error")
            or value.get("isError") is True
            or value.get("is_error") is True
        ):
            return True
        code = value.get("code")
        if code not in (None, 0, "0", 200, "200"):
            return True
        return any(_is_api_error(v) for v in value.values())
    if isinstance(value, list):
        return any(_is_api_error(v) for v in value)
    return False


def _first_list(value: Any) -> List[Any]:
    if _is_api_error(value):
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in (
            "resultList",
            "list",
            "items",
            "data",
            "holderList",
            "stockHolderList",
            "fpFinancingList",
            "tpQualificationList",
            "punishmentList",
            "anomalyList",
            "tmTypeList",
            "tmStatusList",
            "winbidStatList",
            "winbidAreaStat",
            "tenderStatList",
            "sentimentLabelList",
        ):
            if isinstance(value.get(key), list):
                return value[key]
    return []


def _tool_errors(raw: Mapping[str, Any]) -> Dict[str, str]:
    errors: Dict[str, str] = {}
    for key, value in raw.items():
        if str(key).startswith("_"):
            continue
        pending = billing_unconfirmed(value)
        if pending:
            errors[str(key)] = pending["_error"]
        elif _is_api_error(value):
            errors[str(key)] = "工具调用失败"
    return errors


def _safe_total(value: Any) -> Optional[int]:
    if isinstance(value, dict):
        if _is_api_error(value):
            return None
        t = value.get("total")
        try:
            return int(t) if t is not None else None
        except (TypeError, ValueError):
            return None
    return None


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    t = (
        json.dumps(value, ensure_ascii=False)
        if isinstance(value, (dict, list))
        else str(value)
    )
    t = " ".join(t.split())
    return (t[: limit - 1].rstrip() + "…") if (limit and len(t) > limit) else t


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> Optional[float]:
    try:
        return float(str(value).replace(",", "").replace("万", "").replace("亿", ""))
    except (TypeError, ValueError):
        return None


def _amount(value: Any) -> str:
    """Parse a HandaaS amount field into readable text.

    Accepts: {"coinType":"人民币","value":2e9} | 20000 | "100万" | "人民币 100万"
    """
    if value in (None, "", "-"):
        return "-"
    if isinstance(value, dict):
        val = value.get("value")
        coin = value.get("coinType") or value.get("currency") or ""
        if val is None:
            return "-"
        try:
            fv = float(val)
        except (TypeError, ValueError):
            return f"{coin} {val}".strip()
        if fv >= 1e8:
            return f"{coin} {fv / 1e8:.2f}亿".strip()
        if fv >= 1e4:
            return f"{coin} {fv / 1e4:.0f}万".strip()
        return f"{coin} {fv:.0f}".strip()
    return str(value)


def _industry_text(value: Any) -> str:
    """Flatten a nested industry dict into '一级/二级/三级' text."""
    if not isinstance(value, dict):
        return str(value) if value else "-"
    parts = []
    for k in ("firstIndustry", "secondIndustry", "thirdIndustry", "fourthIndustry"):
        v = value.get(k)
        if v and str(v) not in parts:
            parts.append(str(v))
    return " / ".join(parts) if parts else "-"


def _amount_num(value: Any) -> Optional[float]:
    """Extract the numeric value from a HandaaS amount field."""
    if isinstance(value, dict):
        return _float(value.get("value"))
    return _float(value)


def _kv_addr(value: Any) -> str:
    """Extract address string from a nested addressValue dict."""
    if isinstance(value, dict):
        return str(value.get("value") or value.get("address") or "-")
    return str(value) if value else ""


# --------------------------------------------------------------------------- #
# Live collection: MCP tool plan
# --------------------------------------------------------------------------- #
def build_mcp_calls(
    enterprise: str, keyword_type: str
) -> List[tuple[str, str, str, Dict[str, Any]]]:
    """Return [(key, domain, tool, args), ...] for all full-profile tools."""
    ent_kw: Dict[str, Any] = {"keyword": enterprise}
    mk_kw: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}
    return [
        # --- enterprise (工商) ---
        ("ent_base", "enterprise", "enterprise_get_enterprise_base_info", ent_kw),
        ("ent_holder", "enterprise", "enterprise_get_enterprise_holder_info", ent_kw),
        ("ent_invest", "enterprise", "enterprise_get_enterprise_invest_info", ent_kw),
        (
            "ent_person",
            "enterprise",
            "enterprise_get_enterprise_main_person_info",
            ent_kw,
        ),
        # --- risk (风险) ---
        ("risk_score", "risk", "enterprise_risk_insight_score", mk_kw),
        ("risk_litigation", "risk", "risk_insight_litigation_risk_profile", mk_kw),
        (
            "risk_hearings",
            "risk",
            "risk_insight_court_hearings",
            {**mk_kw, "pageSize": 50},
        ),
        ("risk_penalties", "risk", "risk_insight_penalties", mk_kw),
        ("risk_anomalies", "risk", "risk_insight_business_anomalies", mk_kw),
        ("risk_serious_violations", "risk", "risk_insight_serious_violations", mk_kw),
        ("risk_tax_arrears", "risk", "risk_insight_tax_arrears", mk_kw),
        ("risk_bankruptcy", "risk", "risk_insight_bankruptcy", mk_kw),
        (
            "risk_restrictions",
            "risk",
            "risk_insight_consumption_restrictions",
            {**mk_kw, "pageSize": 50},
        ),
        ("risk_mortgage", "risk", "risk_insight_chattel_mortgage", mk_kw),
        # --- operation (经营) ---
        ("op_scale", "operation", "operation_insight_business_scale", mk_kw),
        ("op_financing", "operation", "operation_insight_financing_info", mk_kw),
        ("op_trends", "operation", "operation_insight_company_trends", mk_kw),
        (
            "op_rankings",
            "operation",
            "operation_insight_enterprise_rankings",
            {**mk_kw, "pageSize": 10},
        ),
        # --- patent (专利) ---
        ("patent_stats", "patent", "patent_bigdata_patent_stats", mk_kw),
        # --- trademark (商标) ---
        ("tm_profile", "trademark", "trademark_bigdata_trademark_profile", mk_kw),
        ("tm_stats", "trademark", "trademark_bigdata_trademark_stats", mk_kw),
        # --- bidding (招投标) ---
        ("bid_win_stats", "bidding", "bid_bigdata_bid_win_stats", mk_kw),
        ("bid_info", "bidding", "bid_bigdata_bidding_info", {**mk_kw, "pageSize": 50}),
        # --- news (舆情) ---
        ("news_stats", "news", "news_bigdata_news_stats", mk_kw),
        # --- recruitment (招聘/扩张活跃度) ---
        ("rec_profile", "recruitment", "recruitment_employer_profile", mk_kw),
    ]


_ENTERPRISE_SUFFIXES = (
    "公司",
    "集团",
    "有限",
    "院",
    "厂",
    "中心",
    "事务所",
    "合作社",
    "合伙",
)


def is_full_name(raw: str) -> bool:
    return any(s in (raw or "") for s in _ENTERPRISE_SUFFIXES)


async def resolve_enterprise(client: MultiMcpClient, keyword: str, *, call: Any = None) -> Dict[str, Any]:
    """Resolve a keyword to a canonical enterprise name via enterprise MCP fuzzy search."""
    keyword = (keyword or "").strip()
    if not keyword:
        return {"keyword": "", "enterprise": "", "resolved": False}
    if is_full_name(keyword):
        return {
            "keyword": keyword,
            "enterprise": keyword,
            "resolved": True,
            "reason": "视为企业全称",
        }
    fuzzy = await (call or client.call)(
        "enterprise",
        "enterprise_get_keyword_search",
        {"matchKeyword": keyword, "pageSize": 5},
    )
    pending = billing_unconfirmed(fuzzy)
    if pending:
        raise ValueError(pending["_error"])
    candidates = [
        str(rec.get("name") or "").strip()
        for rec in _first_list(fuzzy)
        if isinstance(rec, dict) and str(rec.get("name") or "").strip()
    ]
    exact = next((name for name in candidates if name == keyword), None)
    if exact:
        return {
            "keyword": keyword,
            "enterprise": exact,
            "resolved": True,
            "reason": "精确名称命中",
        }
    if len(candidates) == 1:
        return {
            "keyword": keyword,
            "enterprise": candidates[0],
            "resolved": True,
            "reason": "唯一候选补全",
        }
    reason = (
        "模糊查询存在多个候选，未自动确认主体"
        if candidates
        else "模糊查询未命中，停止后续查询"
    )
    return {
        "keyword": keyword,
        "enterprise": keyword,
        "resolved": False,
        "reason": reason,
        "candidates": candidates,
    }


async def _collect_live(
    enterprise: str, keyword_type: str, *, detail_max_pages: Optional[int] = None
) -> Dict[str, Any]:
    """Connect to 8 MCP servers, resolve name, fan out all tool calls with
    bounded total-driven pagination for detail-list interfaces.

    An explicit detail_max_pages is a hard per-interface cap. Without it,
    the default budget can grow within the configured limit for a stable tail.
    """
    budget = detail_max_pages if detail_max_pages is not None else DEFAULT_DETAIL_MAX_PAGES
    if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
        raise ValueError("detail_max_pages 必须为正整数或 None")
    tail_pages = adaptive_tail_pages() if detail_max_pages is None else 0
    loop = asyncio.get_running_loop()
    async with MultiMcpClient() as client:

        # Client-scoped request reuse: identical domain+tool+params within this
        # task share ONE in-flight awaitable (failures included) and are never
        # repaid. Lives and dies with this client/task; no persistent cache.
        inflight: Dict[str, asyncio.Future] = {}
        executed = 0
        reused = 0

        async def _call_once(domain: str, tool: str, arguments: Dict[str, Any]) -> Any:
            nonlocal executed, reused
            key = _canonical_request_key(domain, tool, arguments)
            existing = inflight.get(key)
            if existing is not None:
                reused += 1
                return copy.deepcopy(await asyncio.shield(existing))
            task = asyncio.ensure_future(client.call(domain, tool, arguments))
            inflight[key] = task
            executed += 1
            return copy.deepcopy(await task)
        if keyword_type == "name":
            resolved = await resolve_enterprise(client, enterprise, call=_call_once)
        else:
            resolved = {"keyword": enterprise, "enterprise": enterprise,
                        "resolved": bool(enterprise.strip()), "reason": "使用显式企业标识"}
        if not resolved.get("resolved"):
            candidates = "；".join(resolved.get("candidates") or [])
            detail = f"候选企业：{candidates}。" if candidates else "请核对企业查询工具状态与输入。"
            raise ValueError("企业主体未唯一确认，已停止后续付费查询；请确认企业全称或明确企业标识。" + detail)
        canon = resolved["enterprise"] or enterprise
        calls = build_mcp_calls(canon, keyword_type)
        paged = [c for c in calls if c[0] in PAGED_DETAIL_TOOLS]
        plain = [c for c in calls if c[0] not in PAGED_DETAIL_TOOLS]

        needed: List[str] = []
        for _k, domain, _t, _a in plain:
            if domain not in needed:
                needed.append(domain)
        await client.warmup(needed)

        async def _one(key: str, domain: str, tool: str, args: Dict[str, Any]) -> tuple[str, Any]:
            return key, await _call_once(domain, tool, args)

        raw: Dict[str, Any] = {}
        tasks = [asyncio.ensure_future(_one(k, d, t, a)) for k, d, t, a in plain]
        for coro in asyncio.as_completed(tasks):
            try:
                key, value = await coro
                raw[key] = value
            except Exception as exc:  # last-resort isolation, mirrors call_many
                raw[f"_task_error_{len(raw)}"] = {"_error": str(exc)}

        pagination_payloads: Dict[str, Any] = {}
        for key, domain, tool, args in paged:
            label = PAGED_DETAIL_TOOLS[key]
            safe_args = dict(args)
            max_ps = _TOOL_MAX_PAGE_SIZE.get(tool)
            if max_ps is not None and isinstance(safe_args.get("pageSize"), int):
                safe_args["pageSize"] = min(safe_args["pageSize"], max_ps)

            def _sync_call(_tool: str, _arguments: Dict[str, Any]) -> Any:
                req_args = dict(_arguments)
                cap = _TOOL_MAX_PAGE_SIZE.get(_tool)
                if cap is not None and isinstance(req_args.get("pageSize"), int):
                    req_args["pageSize"] = min(req_args["pageSize"], cap)
                future = asyncio.run_coroutine_threadsafe(
                    _call_once(domain, _tool, req_args), loop
                )
                return future.result()

            collected = await asyncio.to_thread(
                collect_detail_pages,
                _sync_call, tool, safe_args,
                get_rows=_first_list,
                get_total=lambda payload: payload.get("total") if isinstance(payload, dict) else None,
                is_error=_is_api_error,
                max_pages=budget,
                tail_pages=tail_pages,
                page_plan=large_page_plan if key == "risk_hearings" else None,
            )
            raw[key] = collected
            pagination_payloads[label] = collected
        schema_limited: Dict[str, str] = {}
        for key, label in SCHEMA_LIMITED_DETAIL.items():
            payload = raw.get(key)
            total = _safe_total(payload)
            rows = _first_list(payload)
            if total is not None and total > len(rows):
                schema_limited[label] = (
                    f"{label}工具参数不含分页（仅 keyword），上游 total={total}、"
                    f"实际取得 {len(rows)} 条，其余 {total - len(rows)} 条无法遍历，采集不完整。"
                )
    raw["_resolved"] = resolved
    if pagination_payloads:
        raw["_pagination_payloads"] = pagination_payloads
    if schema_limited:
        raw["_schema_limited"] = schema_limited
    raw["_detail_max_pages"] = detail_max_pages
    raw["_call_usage"] = {
        "executed_requests": executed,
        "reused_requests": reused,
        "scope": "current_task_client_lifecycle",
    }
    return normalize_mcp(raw)


# --------------------------------------------------------------------------- #
# Cache collection: read pre-existing atomic report JSONs (dry-run)
# --------------------------------------------------------------------------- #
def _metric_value(report: Mapping[str, Any], label: str) -> Optional[str]:
    for m in report.get("metrics", []):
        if isinstance(m, dict) and label in str(m.get("label", "")):
            return str(m.get("value", ""))
    return None


def _metric_int(report: Mapping[str, Any], label: str) -> Optional[int]:
    v = _metric_value(report, label)
    return _int(v.replace(",", "").replace("万", "").replace("%", "")) if v else None


def _build_dry_run_fixture(enterprise: str) -> Dict[str, Any]:
    """Synthetic self-contained dry-run fixture exercising all 8 domains + dual-track risk."""
    name = (enterprise or "").strip() or "示例科技有限公司"
    short = name[:6] if len(name) > 6 else name
    resolved_meta = {
        "keyword": name,
        "enterprise": name,
        "resolved": True,
        "reason": "离线样例演练（dry-run）",
    }
    base = {
        "企业名称": name,
        "统一社会信用代码": "91440300MA5SAMPLE0",
        "法定代表人": "张明（样例）",
        "企业类型": "股份有限公司(上市)",
        "行业": "专业技术服务业 / 科技推广和应用服务业",
        "注册资本": "人民币 5.00亿",
        "实缴资本": "人民币 5.00亿",
        "资本实缴率": "100%",
        "成立日期": "2012-06-18",
        "经营状态": "存续（在营、开业、在册）",
        "注册地址": "广东省深圳市南山区科技园示例大厦1-8层",
        "经营范围": "医疗与工业智能仪器设备研发、生产、销售及软件技术服务（离线样例数据）。",
    }
    holders = [
        {"name": f"{short}控股投资有限公司", "ratio": "51.25%", "subscriptionDetail": {"coinType": "人民币", "amount": 256250000}, "payAmount": {"coinType": "人民币", "value": 256250000}, "holderType": "企业法人"},
        {"name": "深圳创新成长产业基金合伙企业", "ratio": "28.75%", "subscriptionDetail": {"coinType": "人民币", "amount": 143750000}, "payAmount": {"coinType": "人民币", "value": 143750000}, "holderType": "合伙企业"},
        {"name": "核心管理团队持股平台（有限合伙）", "ratio": "20%", "subscriptionDetail": {"coinType": "人民币", "amount": 100000000}, "payAmount": {"coinType": "人民币", "value": 100000000}, "holderType": "合伙企业"},
    ]
    investments = [
        {"name": f"{short}华东智能科技有限公司", "ratio": "100%", "operStatus": "存续", "foundTime": "2019-04-12", "regCapital": {"coinType": "人民币", "value": 50000000}},
        {"name": f"{short}大数据研究院有限公司", "ratio": "70%", "operStatus": "存续", "foundTime": "2021-08-03", "regCapital": {"coinType": "人民币", "value": 20000000}},
        {"name": f"{short}医疗器械制造有限公司", "ratio": "100%", "operStatus": "存续", "foundTime": "2022-03-19", "regCapital": {"coinType": "人民币", "value": 30000000}},
    ]
    hearings = [
        {"relatedCaseNumber": "(2026)粤0305民初1024号", "caseReason": "买卖合同纠纷", "publishUnit": "深圳市南山区人民法院", "caseRelatedPerson": [{"name": "某合作渠道商有限公司"}], "publishDate": "2026-09-12", "caseType": "开庭公告"},
        {"relatedCaseNumber": "(2023)粤03民终318号", "caseReason": "侵害发明专利权纠纷", "publishUnit": "深圳市中级人民法院", "caseRelatedPerson": [{"name": "某同行科技有限公司"}], "publishDate": "2023-07-18", "caseType": "开庭公告"},
    ]
    litigation_profile = {
        "edTotal": 0,
        "limitedTotal": 0,
        "enforcementTotal": 2,
        "enforcementList": [
            {"efCaseNumberDetail": "(2022)粤0305执991号", "efCaseCreateTime": "2022-05-14"},
            {"efCaseNumberDetail": "(2021)粤0305执412号", "efCaseCreateTime": "2021-11-08"},
        ],
        "jdTotal": 14,
        "jdList": [
            {"jdCaseNumber": "(2026)粤03民终88号", "jdPublishDate": "2026-06-15"},
            {"jdCaseNumber": "(2023)粤03民初512号", "jdPublishDate": "2023-08-20"},
        ],
        "caTotal": 5,
        "caList": [
            {"caPublishDate": "2023-04-10", "caType": "开庭传票"},
        ],
        "caKaitingTotal": 12,
    }
    risk = {
        "_evidence_known": True,
        "score": 96,
        "level": "低风险",
        "risk_reason": ["行业标杆样例"],
        "credit_level": None,
        "oper_level": None,
        "litigation_level": None,
        "litigation": {
            "case_count": 12,
            "hearings_count": 12,
            "开庭公告数": 12,
            "被执行人记录数": 2,
            "失信被执行人数": 0,
            "裁判文书数": 14,
            "法院公告数": 5,
        },
        "litigation_profile": litigation_profile,
        "court_hearings": hearings,
        "court_hearings_total": 12,
        "penalties": [
            {"punishId": "SAMPLE-PEN-2022", "punishDecisionDate": "2022-04-06", "punishReason": "历史广告用语瑕疵（已整改）"},
        ],
        "penalties_total": 1,
        "anomalies": [
            {"createDate": "2021-07-05", "removeDate": "2021-07-22", "createReason": "历史地址联络变更（已移出）", "removeReason": "已完成住所变更登记"},
        ],
        "anomalies_total": 1,
        "serious_violations": [],
        "serious_violations_total": 0,
        "tax_arrears": [],
        "tax_arrears_total": 0,
        "bankruptcy": [],
        "bankruptcy_total": 0,
        "restrictions": [],
        "restrictions_total": 0,
        "mortgages": [],
        "mortgages_total": 0,
        "investments_total": len(investments),
    }
    operation = {
        "scale": {"staff": "5000-9999人", "turnover": "10亿以上"},
        "financing_count": 4,
        "financing_list": [
            {"financingSeries": "定向增发", "financingTime": "2024-05-10", "financingAmount": "12亿元", "investorList": ["某产业资本"]},
            {"financingSeries": "IPO上市", "financingTime": "2020-09-18", "financingAmount": "28亿元", "investorList": ["公开发行"]},
            {"financingSeries": "C轮", "financingTime": "2018-06-01", "financingAmount": "5亿元", "investorList": ["创新成长基金"]},
            {"financingSeries": "B轮", "financingTime": "2016-03-15", "financingAmount": "1.5亿元", "investorList": ["启明创投(样例)"]},
        ],
        "trends": {
            "isStaffExpandIn6Month": 1,
            "isDiffAreaWinBidIn12Month": 1,
            "qualificationIn12MonthList": ["企业技术中心", "绿色工厂"],
        },
        "rankings": [
            {"rankingListName": "2025年中国科技创新500强（样例）", "rankingListYear": 2025, "rankingListLevel": "中国500强", "rankingListInstitution": "行业榜单机构", "rank": 168},
            {"rankingListName": "2024年专精特新标杆企业（样例）", "rankingListYear": 2024, "rankingListLevel": "国家级", "rankingListInstitution": "工信评定", "rank": 42},
        ],
        "rankings_total": 2,
    }
    patent = {
        "patentCount": 420,
        "inventionAppPatentCount": 180,
        "inventionLicPatentCount": 120,
        "utilityModelPatentCount": 85,
        "appearanceDesignPatentCount": 35,
        "patentTypeStat": {
            "inventionAppPatentCount": 180,
            "inventionLicPatentCount": 120,
            "utilityModelPatentCount": 85,
            "appearanceDesignPatentCount": 35,
        },
    }
    trademark = {
        "tmCount": 146,
        "tmValidNumber": 118,
        "tmInvalidNumber": 28,
        "tmNumberThisYear": 9,
        "tmTypeList": ["9-科学仪器", "10-医疗器械", "35-广告销售", "42-设计研究", "44-医疗园艺"],
        "tmStatusStat": {"商标已注册": 118, "商标无效": 28},
    }
    bidding = {
        "winbidAmountStatList": [
            {"range": "10万以下", "count": 12, "percent": 15.0},
            {"range": "10万~50万", "count": 20, "percent": 25.0},
            {"range": "50万~100万", "count": 16, "percent": 20.0},
            {"range": "100万~500万", "count": 24, "percent": 30.0},
            {"range": "500万及以上", "count": 8, "percent": 10.0},
        ],
        "winbidAreaStat": [
            {"area": "广东省", "count": 28},
            {"area": "江苏省", "count": 18},
            {"area": "浙江省", "count": 15},
            {"area": "北京市", "count": 11},
            {"area": "上海市", "count": 8},
        ],
        "winbidStatList": [{"name": "智能监测设备", "count": 80}],
        "winbidTrend": [],
        "winbidCount": 80,
        "bidding_info": [
            {"biddingId": "DRY-BID-1", "title": "三甲医院生命信息监测系统采购项目（样例）", "publishTime": "2026-10-15"},
            {"biddingId": "DRY-BID-2", "title": "区域医疗中心检验设备升级项目中标公告（样例）", "publishTime": "2026-08-22"},
        ],
        "bidding_total": 128,
    }
    news = {
        "newsSentimentStats": {"positive": 210, "neutral": 165, "negative": 12, "unknown": 3},
        "sentimentLabelList": [],
        "newsSentimentTrend": [],
    }
    recruitment = {
        "current": 148,
        "last_3m": 148,
        "last_3m_jobs": 112,
        "avg_salary": 14500.0,
        "welfare": ["五险一金", "14薪", "专业培训", "住房补贴", "年度体检", "带薪年假"],
        "position_keywords": ["研发工程师", "算法工程师", "产品经理"],
        "business_keywords": ["研发", "销售", "医疗器械"],
        "recruiting_types": ["全职", "实习"],
    }
    return _wrap(
        resolved_meta,
        {},
        "cache",
        enterprise=name,
        base=base,
        holders=holders,
        investments=investments,
        persons=[],
        risk=risk,
        operation=operation,
        patent=patent,
        trademark=trademark,
        bidding=bidding,
        news=news,
        recruitment=recruitment,
    )


def _collect_cache(skills_root: str, enterprise: str) -> Dict[str, Any]:
    """Load atomic report JSONs from reports_探迹/ or build a clean self-contained dry-run fixture."""
    root = pathlib.Path(skills_root)
    reports_dir = root / "reports_探迹"
    if not reports_dir.exists():
        return _build_dry_run_fixture(enterprise)
    reports: Dict[str, Any] = {}
    for p in sorted(reports_dir.glob("*.json")):
        try:
            reports[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    if not reports:
        return _build_dry_run_fixture(enterprise)
    return normalize_reports(reports, enterprise)


# --------------------------------------------------------------------------- #
# Normalization — both modes produce THIS structure
# --------------------------------------------------------------------------- #
def normalize_mcp(raw: Mapping[str, Any]) -> Dict[str, Any]:
    """Normalize live MCP results into the unified cross-analysis structure."""
    resolved = raw.get("_resolved") or {}
    errors = _tool_errors(raw)
    pending_sources = sorted(
        str(key) for key, value in raw.items()
        if not str(key).startswith("_") and billing_unconfirmed(value)
    )

    # --- enterprise ---
    base_raw = raw.get("ent_base") or {}
    bi = base_raw.get("base_info") if isinstance(base_raw, dict) else {}
    if not isinstance(bi, dict):
        bi = {}
    base = {
        "企业名称": bi.get("name") or "-",
        "统一社会信用代码": bi.get("socialCreditCode") or bi.get("orgCode") or "-",
        "法定代表人": bi.get("legalRepresentative") or "-",
        "企业类型": bi.get("enterpriseType") or "-",
        "行业": _industry_text(bi.get("industry")),
        "注册资本": _amount(bi.get("regCapital")),
        "实缴资本": _amount(bi.get("realCapital") or bi.get("payAmountCount")),
        "成立日期": str(bi.get("foundTime") or "-"),
        "经营状态": bi.get("operStatus") or "-",
        "注册地址": bi.get("address") or _kv_addr(bi.get("addressValue")) or "-",
        "经营范围": _text(bi.get("business") or bi.get("businessScope"), limit=400)
        or "-",
    }
    # 实缴率：若实缴与注册资本都可量化则计算
    reg_v = _amount_num(bi.get("regCapital"))
    paid_v = _amount_num(bi.get("realCapital") or bi.get("payAmountCount"))
    if reg_v and paid_v is not None and reg_v > 0:
        base["资本实缴率"] = f"{paid_v / reg_v * 100:.1f}%"
    # Prefer stockHolderList for listed enterprises when holderList only contains aggregate 流通股 buckets
    ent_holder_raw = raw.get("ent_holder")
    holders: List[Any] = []
    if isinstance(ent_holder_raw, dict) and not _is_api_error(ent_holder_raw):
        hl = ent_holder_raw.get("holderList") if isinstance(ent_holder_raw.get("holderList"), list) else []
        shl = ent_holder_raw.get("stockHolderList") if isinstance(ent_holder_raw.get("stockHolderList"), list) else []
        hl_only_float = bool(hl) and all(
            isinstance(x, dict) and "流通股" in str(x.get("name") or "") for x in hl
        )
        if shl and (not hl or hl_only_float):
            holders = shl
        elif hl:
            holders = hl
        else:
            holders = _first_list(ent_holder_raw)
    else:
        holders = _first_list(ent_holder_raw)
    investments = _first_list(raw.get("ent_invest"))
    investments_total = _safe_total(raw.get("ent_invest")) or len(investments)
    persons = _first_list(raw.get("ent_person"))

    # --- risk ---
    rs = raw.get("risk_score") or {}
    if _is_api_error(rs):
        rs = {}
    rl = raw.get("risk_litigation") or {}
    rl = rl if (isinstance(rl, dict) and not _is_api_error(rl)) else {}
    # litigation: live MCP returns caKaitingList/caLiAnList/enforcementList/jdList/caList + summary counts
    hearings_raw = raw.get("risk_hearings")
    hearings_list = _first_list(hearings_raw)
    hearings_total = _safe_total(hearings_raw) or _int(rl.get("caKaitingTotal")) or len(hearings_list)
    hearing_paging = hearings_raw.get("_pagination") if isinstance(hearings_raw, dict) else None
    # penalties: MCP wraps records in {punishmentCount, punishmentList:[...]}
    penalties_raw = raw.get("risk_penalties") or {}
    if _is_api_error(penalties_raw) or (isinstance(penalties_raw, dict) and penalties_raw.get("text") == "查询数据为空"):
        penalties_list = []
        penalties_total = 0
    elif isinstance(penalties_raw, dict) and isinstance(penalties_raw.get("punishmentList"), list):
        penalties_count = _int(penalties_raw.get("punishmentCount"))
        penalties_list = [
            r for r in penalties_raw["punishmentList"]
            if isinstance(r, dict) and r.get("text") != "查询数据为空"
        ]
        penalties_total = penalties_count or len(penalties_list)
    else:
        penalties_list = [
            r for r in _first_list(penalties_raw)
            if isinstance(r, dict) and r.get("text") != "查询数据为空"
        ]
        penalties_total = _safe_total(penalties_raw) or len(penalties_list)
    # anomalies: MCP may nest {anomalyList:[...], anomalyCount} OR return {text:"查询数据为空"}
    anomalies_raw_raw = raw.get("risk_anomalies") or {}
    if _is_api_error(anomalies_raw_raw) or (
        isinstance(anomalies_raw_raw, dict) and anomalies_raw_raw.get("text") == "查询数据为空"
    ):
        anomalies_list = []
    elif isinstance(anomalies_raw_raw, dict) and isinstance(anomalies_raw_raw.get("anomalyList"), list):
        anomalies_list = [a for a in anomalies_raw_raw["anomalyList"] if isinstance(a, dict)]
    else:
        anomalies_list = [
            a for a in _first_list(anomalies_raw_raw)
            if isinstance(a, dict) and a.get("text") != "查询数据为空"
        ]
    # serious_violations
    sv_raw = raw.get("risk_serious_violations") or {}
    if _is_api_error(sv_raw) or (isinstance(sv_raw, dict) and sv_raw.get("text") == "查询数据为空"):
        sv_list: List[Any] = []
        sv_total = 0
    elif isinstance(sv_raw, dict) and isinstance(sv_raw.get("violationList"), list):
        sv_list = [v for v in sv_raw["violationList"] if isinstance(v, dict)]
        sv_total = _safe_total(sv_raw) or len(sv_list)
    else:
        sv_list = [v for v in _first_list(sv_raw) if isinstance(v, dict) and v.get("text") != "查询数据为空"]
        sv_total = _safe_total(sv_raw) or len(sv_list)
    # tax_arrears
    tax_raw = raw.get("risk_tax_arrears") or {}
    if _is_api_error(tax_raw) or (isinstance(tax_raw, dict) and tax_raw.get("text") == "查询数据为空"):
        tax_list: List[Any] = []
        tax_total = 0
    else:
        tax_list = [t for t in _first_list(tax_raw) if isinstance(t, dict) and t.get("text") != "查询数据为空"]
        tax_total = _safe_total(tax_raw) or len(tax_list)
    # bankruptcy
    bk_raw = raw.get("risk_bankruptcy") or {}
    if _is_api_error(bk_raw) or (isinstance(bk_raw, dict) and bk_raw.get("text") == "查询数据为空"):
        bk_list: List[Any] = []
        bk_total = 0
    elif isinstance(bk_raw, dict) and isinstance(bk_raw.get("brDetailList"), list):
        bk_list = [b for b in bk_raw["brDetailList"] if isinstance(b, dict)]
        bk_total = _int(bk_raw.get("brCount")) or len(bk_list)
    else:
        bk_list = [b for b in _first_list(bk_raw) if isinstance(b, dict) and b.get("text") != "查询数据为空"]
        bk_total = _safe_total(bk_raw) or len(bk_list)
    # restrictions: filter "查询数据为空"
    restrictions_raw = raw.get("risk_restrictions") or {}
    if _is_api_error(restrictions_raw) or (
        isinstance(restrictions_raw, dict) and restrictions_raw.get("text") == "查询数据为空"
    ):
        restrictions_list = []
        restrictions_total = _int(rl.get("limitedTotal")) or 0
    else:
        restrictions_list = [
            r for r in _first_list(restrictions_raw)
            if isinstance(r, dict) and r.get("text") != "查询数据为空"
        ]
        restrictions_total = max(_safe_total(restrictions_raw) or len(restrictions_list), _int(rl.get("limitedTotal")) or 0)
    # mortgages: filter "查询数据为空"
    mortgages_raw = raw.get("risk_mortgage") or {}
    if _is_api_error(mortgages_raw) or (isinstance(mortgages_raw, dict) and mortgages_raw.get("text") == "查询数据为空"):
        mortgages_list = []
        mortgages_total = 0
    else:
        mortgages_list = [
            r for r in _first_list(mortgages_raw)
            if isinstance(r, dict) and r.get("text") != "查询数据为空"
        ]
        mortgages_total = _safe_total(mortgages_raw) or len(mortgages_list)
    # litigation summary: read authoritative totals from risk_litigation + hearings
    hearings_n = hearings_total
    ed_total = _int(rl.get("edTotal") or rl.get("dishonestCount")) or 0
    enf_total = _int(rl.get("enforcementTotal") or rl.get("zhixingCount")) or 0
    jd_total = _int(rl.get("jdTotal")) or 0
    ca_total = _int(rl.get("caTotal")) or 0
    litigation = {
        "case_count": hearings_n or None,
        "as_defendant": _int(rl.get("asDefendantCount")),
        "as_plaintiff": _int(rl.get("asPlaintiffCount")),
        "recent_count": _int(rl.get("recentCaseCount")),
        "total_amount": _float(rl.get("totalAmount")),
        "hearings_count": hearings_n or None,
        "开庭公告数": hearings_n,
        "被执行人记录数": enf_total,
        "失信被执行人数": ed_total,
        "限制高消费数": restrictions_total,
        "裁判文书数": jd_total,
        "法院公告数": ca_total,
    }
    risk = {
        "_evidence_known": any(
            (
                (
                    isinstance(rs, dict)
                    and any(
                        rs.get(key) is not None
                        for key in ("risk_score", "riskScore", "risk_level", "riskLevel")
                    )
                ),
                bool(rl),
                _safe_total(raw.get("risk_hearings")) is not None,
                bool(hearings_list),
                _int(penalties_raw.get("punishmentCount")) is not None
                if isinstance(penalties_raw, dict)
                else False,
                bool(penalties_list),
                _int(anomalies_raw_raw.get("anomalyCount")) is not None
                if isinstance(anomalies_raw_raw, dict)
                else False,
                bool(anomalies_list),
                _safe_total(restrictions_raw) is not None,
                bool(restrictions_list),
            )
        ),
        "score": _int(rs["risk_score"])
        if isinstance(rs, dict) and rs.get("risk_score") is not None
        else (_int(rs.get("riskScore")) if isinstance(rs, dict) else None),
        "level": (
            rs["risk_level"]
            if isinstance(rs, dict) and rs.get("risk_level")
            else (rs.get("riskLevel") if isinstance(rs, dict) else None)
        ),
        "risk_reason": list(rs.get("risk_reason") or []) if isinstance(rs, dict) and isinstance(rs.get("risk_reason"), list) else [],
        "credit_level": None,
        "oper_level": None,
        "litigation_level": None,
        "litigation": litigation,
        "litigation_profile": rl,
        "court_hearings": hearings_list,
        "court_hearings_total": hearings_total,
        "penalties": penalties_list,
        "penalties_total": penalties_total,
        "anomalies": anomalies_list,
        "anomalies_total": len(anomalies_list),
        "serious_violations": sv_list,
        "serious_violations_total": sv_total,
        "tax_arrears": tax_list,
        "tax_arrears_total": tax_total,
        "bankruptcy": bk_list,
        "bankruptcy_total": bk_total,
        "restrictions": restrictions_list,
        "restrictions_total": restrictions_total,
        "mortgages": mortgages_list,
        "mortgages_total": mortgages_total,
        "investments_total": investments_total,
    }

    if hearing_paging and hearing_paging.get("collection_mode") == "stratified_page_position":
        risk["hearing_timing_count"] = hearing_paging["page_size"]

    # --- operation ---
    os_ = raw.get("op_scale") or {}
    of = raw.get("op_financing") or {}
    ot = raw.get("op_trends") or {}
    op_rk_raw = raw.get("op_rankings")
    op_rk_list = _first_list(op_rk_raw)
    operation = {
        "scale": {
            "staff": os_.get("enterpriseScale") if isinstance(os_, dict) else None,
            "turnover": os_.get("annualTurnover") if isinstance(os_, dict) else None,
        },
        "financing_count": _int(of.get("fpFinancingCount"))
        if isinstance(of, dict)
        else None,
        "financing_list": _first_list(of.get("fpFinancingList"))
        if isinstance(of, dict)
        else [],
        "trends": ot if (isinstance(ot, dict) and not _is_api_error(ot)) else {},
        "rankings": op_rk_list,
        "rankings_total": _safe_total(op_rk_raw) or len(op_rk_list),
    }

    # --- patent (专利统计) ---
    patent_raw = raw.get("patent_stats") or {}
    if isinstance(patent_raw, dict) and patent_raw.get("text") == "查询数据为空":
        patent = {}
    else:
        patent_raw = patent_raw if isinstance(patent_raw, dict) else {}
        type_stat = (
            patent_raw.get("patentTypeStat")
            if isinstance(patent_raw.get("patentTypeStat"), dict)
            else {}
        )
        patent = {
            "patentCount": _int(
                patent_raw.get("patentCount") or type_stat.get("patentCount")
            ),
            "inventionAppPatentCount": _int(
                patent_raw.get("inventionAppPatentCount")
                or type_stat.get("inventionAppPatentCount")
            ),
            "inventionLicPatentCount": _int(
                patent_raw.get("inventionLicPatentCount")
                or type_stat.get("inventionLicPatentCount")
            ),
            "utilityModelPatentCount": _int(
                patent_raw.get("utilityModelPatentCount")
                or type_stat.get("utilityModelPatentCount")
            ),
            "appearanceDesignPatentCount": _int(
                patent_raw.get("appearanceDesignPatentCount")
                or type_stat.get("appearanceDesignPatentCount")
            ),
            "patentTypeAppTimeStat": _first_list(
                patent_raw.get("patentTypeAppTimeStat")
            ),
            "patentTypePubTimeStat": _first_list(
                patent_raw.get("patentTypePubTimeStat")
            ),
            "patentDivAppLegalStat": _first_list(
                patent_raw.get("patentDivAppLegalStat")
            ),
            "patentTypeStat": patent_raw.get("patentTypeStat") or {},
        }
        if patent["patentCount"] is None:
            known = [
                patent[k]
                for k in (
                    "inventionAppPatentCount",
                    "inventionLicPatentCount",
                    "utilityModelPatentCount",
                    "appearanceDesignPatentCount",
                )
                if patent[k] is not None
            ]
            patent["patentCount"] = sum(known) if known else None

    # --- trademark (商标概况/统计) ---
    tm_profile_raw = raw.get("tm_profile") or {}
    tm_stats_raw = raw.get("tm_stats") or {}
    if (
        isinstance(tm_profile_raw, dict)
        and tm_profile_raw.get("text") == "查询数据为空"
    ):
        trademark = {}
    else:
        tm_profile_raw = tm_profile_raw if isinstance(tm_profile_raw, dict) else {}
        tm_stats_raw = tm_stats_raw if isinstance(tm_stats_raw, dict) else {}
        trademark = {
            "tmCount": _int(tm_profile_raw.get("tmCount")),
            "tmValidNumber": _int(tm_profile_raw.get("tmValidNumber")),
            "tmInvalidNumber": _int(tm_profile_raw.get("tmInvalidNumber")),
            "tmNumberThisYear": _int(tm_profile_raw.get("tmNumberThisYear")),
            "tmTypeList": _first_list(tm_profile_raw.get("tmTypeList")),
            "tmStatusList": _first_list(tm_profile_raw.get("tmStatusList")),
            "tmStatusStat": tm_profile_raw.get("tmStatusStat") or {},
            "tmAppTimeStat": _first_list(tm_stats_raw.get("tmAppTimeStat")),
            "tmRegTimeStat": _first_list(tm_stats_raw.get("tmRegTimeStat")),
            "tmTypeStats": _first_list(tm_stats_raw.get("tmTypeStats")),
        }

    # --- bidding (招投标) ---
    bid_stats_raw = raw.get("bid_win_stats") or {}
    bid_info_raw = raw.get("bid_info") or {}
    bidding_info_list = [
        b
        for b in _first_list(bid_info_raw)
        if isinstance(b, dict) and b.get("text") != "查询数据为空"
    ]
    stats_empty = _is_api_error(bid_stats_raw) or (isinstance(bid_stats_raw, dict) and bid_stats_raw.get("text") == "查询数据为空")
    if stats_empty and not bidding_info_list:
        bidding = {}
    else:
        bid_stats_raw = {} if stats_empty else (bid_stats_raw if isinstance(bid_stats_raw, dict) else {})
        winning = _first_list(bid_stats_raw.get("winbidStatList"))
        bid_win_count = sum(
            _int(item.get("count")) or 0
            for item in winning
            if isinstance(item, dict)
        )
        bidding = {
            "winbidAmountStatList": _first_list(
                bid_stats_raw.get("winbidAmountStatList")
            ),
            "winbidAreaStat": _first_list(bid_stats_raw.get("winbidAreaStat")),
            "winbidStatList": winning,
            "winbidTrend": _first_list(bid_stats_raw.get("winbidTrend")),
            "winbidCount": bid_win_count or None,
            "bidding_info": bidding_info_list,
            "bidding_total": _safe_total(bid_info_raw) or len(bidding_info_list),
        }

    # --- news (舆情) ---
    news_raw = raw.get("news_stats") or {}
    if _is_api_error(news_raw) or (isinstance(news_raw, dict) and news_raw.get("text") == "查询数据为空"):
        news = {}
    else:
        news_raw = news_raw if isinstance(news_raw, dict) else {}
        news = {
            "newsSentimentStats": news_raw.get("newsSentimentStats") or {},
            "sentimentLabelList": _first_list(news_raw.get("sentimentLabelList")),
            "newsSentimentTrend": _first_list(news_raw.get("newsSentimentTrend")),
        }

    # --- recruitment (gracefully tolerate optional recruitment_* errors) ---
    rp = raw.get("rec_profile") or {}
    if _is_api_error(rp) or not isinstance(rp, dict):
        rp = {}
    recruitment = {
        "current": _int(rp.get("recruitingCurrentCount")),
        "last_3m": _int(rp.get("recruitingLastThreeMonthCount")),
        "last_3m_jobs": _int(rp.get("recruitingLastThreeMonthNo")),
        "avg_salary": rp.get("recruitingAvgWorkingSalary"),
        "welfare": _first_list(
            rp.get("benefitList") or rp.get("recruitingWelfareList") or rp.get("welfareList")
        ),
        "position_keywords": _first_list(rp.get("recruitingPositionKeyWords")),
        "business_keywords": _first_list(rp.get("recruitingBusinessKeyWords")),
        "recruiting_types": _first_list(rp.get("recruitingTypes")),
        "recruiting_cities": _first_list(rp.get("recruitingCities")),
        "business_tags": _first_list(rp.get("businessTags")),
    }

    return _wrap(
        resolved,
        errors,
        "live",
        enterprise=resolved.get("enterprise", ""),
        base=base,
        holders=holders,
        investments=investments,
        persons=persons,
        risk=risk,
        operation=operation,
        patent=patent,
        trademark=trademark,
        bidding=bidding,
        news=news,
        recruitment=recruitment,
        pagination_payloads=raw.get("_pagination_payloads") or {},
        schema_limited=raw.get("_schema_limited") or {},
        detail_max_pages=raw.get("_detail_max_pages"),
        billing_unconfirmed_sources=pending_sources,
        call_usage=raw.get("_call_usage") or {},
    )


def normalize_reports(
    reports: Mapping[str, Any], enterprise: str, *, resolved: bool = True
) -> Dict[str, Any]:
    """Normalize cached atomic report JSONs into the unified structure (dry-run)."""
    er = reports.get("enterprise-report", {}) if isinstance(reports, dict) else {}
    rr = reports.get("enterprise-risk-report", {}) if isinstance(reports, dict) else {}
    opr = (
        reports.get("enterprise-operation-report", {})
        if isinstance(reports, dict)
        else {}
    )
    pr = reports.get("patent-report", {}) if isinstance(reports, dict) else {}
    tr = reports.get("trademark-report", {}) if isinstance(reports, dict) else {}
    br = reports.get("bidding-report", {}) if isinstance(reports, dict) else {}
    nr = reports.get("news-report", {}) if isinstance(reports, dict) else {}
    recr = reports.get("recruitment-report", {}) if isinstance(reports, dict) else {}

    def _ca(report: Mapping[str, Any]) -> Mapping[str, Any]:
        return report.get("core_analysis", {}) if isinstance(report, dict) else {}

    # enterprise
    ec = _ca(er)
    base = (
        _kv_to_dict(ec.get("enterprise_base"))
        if isinstance(ec.get("enterprise_base"), list)
        else (ec.get("enterprise_base") or {})
    )
    for mlabel, bkey in [
        ("资本实缴率", "资本实缴率"),
        ("注册资本", "注册资本"),
        ("实缴资本", "实缴资本"),
    ]:
        mv = _metric_value(er, mlabel)
        if mv and not base.get(bkey):
            base[bkey] = mv
    holders = ec.get("holders") or []
    investments = ec.get("investments") or []
    persons = ec.get("key_persons") or []

    # risk
    rc = _ca(rr)
    risk = {
        "score": _metric_int(rr, "风险评分"),
        "level": _metric_value(rr, "风险等级"),
        "credit_level": None,
        "oper_level": None,
        "litigation_level": None,
        "litigation": _kv_to_dict(rc.get("litigation_overview")),
        "court_hearings": rc.get("court_hearings") or [],
        "penalties": rc.get("penalties") or [],
        "anomalies": rc.get("business_anomalies") or [],
        "restrictions": rc.get("consumption_restrictions") or [],
        "mortgages": rc.get("chattel_mortgage") or [],
        "investments_total": len(investments),
    }

    # operation
    opc = _ca(opr)
    operation = {
        "scale": _kv_to_dict(opc.get("business_scale")),
        "financing_count": _metric_int(opr, "融资次数"),
        "financing_list": opc.get("financing_info") or [],
        "trends": _kv_to_dict(opc.get("company_trends")),
        "rankings": opc.get("enterprise_rankings") or [],
    }

    # patent
    pc = _ca(pr)
    patent = {
        "patentCount": _metric_int(pr, "专利数量"),
        "inventionAppPatentCount": None,
        "inventionLicPatentCount": None,
        "utilityModelPatentCount": None,
        "appearanceDesignPatentCount": None,
        "patentTypeAppTimeStat": _first_list(pc.get("patentTypeAppTimeStat")),
        "patentTypePubTimeStat": _first_list(pc.get("patentTypePubTimeStat")),
        "patentDivAppLegalStat": _first_list(pc.get("patentDivAppLegalStat")),
        "patentTypeStat": pc.get("patentTypeStat") or {},
    }

    # trademark
    tc = _ca(tr)
    trademark = {
        "tmCount": _metric_int(tr, "商标数量"),
        "tmValidNumber": _metric_int(tr, "有效商标数"),
        "tmInvalidNumber": None,
        "tmNumberThisYear": None,
        "tmTypeList": _first_list(tc.get("tmTypeList")),
        "tmStatusList": _first_list(tc.get("tmStatusList")),
        "tmStatusStat": _kv_to_dict(tc.get("tmStatusStat")),
        "tmAppTimeStat": _first_list(tc.get("tmAppTimeStat")),
        "tmRegTimeStat": _first_list(tc.get("tmRegTimeStat")),
        "tmTypeStats": _first_list(tc.get("tmTypeStats")),
    }

    # bidding
    bc = _ca(br)
    winning = _first_list(bc.get("winbidStatList"))
    bidding = {
        "winbidAmountStatList": _first_list(bc.get("winbidAmountStatList")),
        "winbidAreaStat": _first_list(bc.get("winbidAreaStat")),
        "winbidStatList": winning,
        "winbidTrend": _first_list(bc.get("winbidTrend")),
        "winbidCount": sum(
            _int(item.get("count")) or 0 for item in winning if isinstance(item, dict)
        )
        or None,
        "bidding_info": bc.get("bidding_info") or [],
        "bidding_total": _metric_int(br, "招投标参与数"),
    }

    # news
    nc = _ca(nr)
    news = {
        "newsSentimentStats": _kv_to_dict(nc.get("newsSentimentStats")),
        "sentimentLabelList": _first_list(nc.get("sentimentLabelList")),
        "newsSentimentTrend": _first_list(nc.get("newsSentimentTrend")),
    }

    # recruitment
    recc = _ca(recr)
    recruitment = {
        "current": _metric_int(recr, "当前招聘人数"),
        "last_3m": _metric_int(recr, "近三月招聘人数"),
        "avg_salary": _metric_value(recr, "平均薪酬"),
        "welfare": recc.get("benefit_tags") or [],
    }

    resolved_meta = {
        "keyword": enterprise,
        "enterprise": enterprise,
        "resolved": resolved,
        "reason": "缓存报告（dry-run）" if not resolved else "已有报告",
    }
    return _wrap(
        resolved_meta,
        {},
        "cache",
        enterprise=enterprise,
        base=base,
        holders=holders,
        investments=investments,
        persons=persons,
        risk=risk,
        operation=operation,
        patent=patent,
        trademark=trademark,
        bidding=bidding,
        news=news,
        recruitment=recruitment,
    )


def _kv_to_dict(value: Any) -> Dict[str, Any]:
    """Convert a [{字段/名称, 内容/值}] KV list (report style) to a plain dict."""
    out: Dict[str, Any] = {}
    if isinstance(value, list):
        for row in value:
            if isinstance(row, dict):
                k = (
                    row.get("字段")
                    or row.get("名称")
                    or row.get("指标")
                    or row.get("维度")
                    or ""
                )
                v = (
                    row.get("内容")
                    or row.get("值")
                    or row.get("数量")
                    or row.get("占比")
                    or row.get("值/说明")
                    or ""
                )
                if k:
                    out[str(k)] = v
    elif isinstance(value, dict):
        out = dict(value)
    return out


def _pick(d: Any, *keys: str) -> Any:
    """Tolerant field extractor."""
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if v not in (None, "", "-", []):
            return v
    return None


def _wrap(
    resolved: Mapping[str, Any], errors: Mapping[str, Any], source: str, **domain: Any
) -> Dict[str, Any]:
    enterprise = domain.pop("enterprise", resolved.get("enterprise", ""))
    pagination_payloads = domain.pop("pagination_payloads", {})
    schema_limited = domain.pop("schema_limited", {})
    detail_max_pages = domain.pop("detail_max_pages", None)
    call_usage = domain.pop("call_usage", {})
    pending_sources = domain.pop("billing_unconfirmed_sources", [])
    return {
        "_meta": {
            "enterprise": enterprise,
            "resolved": dict(resolved),
            "source": source,  # "live" | "cache"
            "errors": dict(errors),
            "pagination_payloads": dict(pagination_payloads),
            "schema_limited": dict(schema_limited),
            "detail_max_pages": detail_max_pages,
            "call_usage": dict(call_usage),
            **({"billing_unconfirmed_sources": list(pending_sources)} if pending_sources else {}),
        },
        "enterprise": {
            "base": domain.get("base", {}),
            "holders": domain.get("holders", []),
            "investments": domain.get("investments", []),
            "persons": domain.get("persons", []),
        },
        "risk": domain.get("risk", {}),
        "operation": domain.get("operation", {}),
        "patent": domain.get("patent", {}),
        "trademark": domain.get("trademark", {}),
        "bidding": domain.get("bidding", {}),
        "news": domain.get("news", {}),
        "recruitment": domain.get("recruitment", {}),
    }


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def collect_direct(
    enterprise: str, keyword_type: str, *, dry_run: bool, skills_root: str,
    detail_max_pages: Optional[int] = None,
) -> Dict[str, Any]:
    """Collect multi-source data: live MCP (default) or cached reports (dry-run).

    An explicit detail_max_pages caps each paginated interface in live mode.
    An omitted cap allows extra pages when the source can be covered within the configured budget.
    """
    if dry_run:
        return _collect_cache(skills_root, enterprise)
    try:
        return asyncio.run(_collect_live(enterprise, keyword_type, detail_max_pages=detail_max_pages))
    except MultiMcpError as exc:
        # No MCP connection available — gracefully degrade to cached reports.
        print(
            f"⚠️  MCP 连接不可用 ({exc})，回退到缓存报告模式",
            file=__import__("sys").stderr,
        )
        return _collect_cache(skills_root, enterprise)
