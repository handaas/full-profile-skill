#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into final V3 deliverables.

Final V3 deliverables for ALL scenarios of `full-profile-skill` (UNIFORM):
  1. Single Flagship Interactive HTML Board (`.html`, directly expanded `#v2-appendix` with
     `口径与边界` + `指标口径与专业术语注释` only, `#v2-data-insights`, offline SVG + `@media print`)
  2. Executive 16:9 PowerPoint Deck (`.pptx`, with one-sentence highlighted `数据洞察` + 2x Retina charts)
  3. Multi-Sheet Verification Workbook (`.xlsx`)
  4. Clean structured `data.json`

Retired formats (`.md` IM brief, standalone `.pdf`, `.docx`, legacy `report.html`/`report.md`)
are NEVER emitted and any stale retired files in `output_dir` are purged on compile.
CLI `--pdf` is accepted as a harmless no-op for caller compatibility.
Automatically executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import runpy
import sys
from typing import Any, Dict, List, Mapping, Optional

from common import json_dumps, print_json
from v2_visual_kit import (
    enhance_flagship_html,
    sanitize_scope_copy,
)
from verify_gate import verify_directory


repair_fusion_caliber = runpy.run_path(str(pathlib.Path(__file__).with_name("fusion_evidence.py")))["repair_fusion_caliber"]

_RETIRED_SUFFIXES = (".md", ".pdf", ".docx")
_ALL_DELIV_EXTS = ("*.html", "*.htm", "*.pptx", "*.xlsx", "*.md", "*.pdf", "*.docx")


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _purge_stale_outputs(out_dir: pathlib.Path, keep_paths: set[pathlib.Path]) -> None:
    resolved_keep = {p.resolve() for p in keep_paths}
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    for pat in _ALL_DELIV_EXTS:
        for fp in out_dir.glob(pat):
            if fp.is_file() and fp.resolve() not in resolved_keep:
                fp.unlink()


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_REPORT_COPY_FIELDS = {
    "abstract", "banner", "caliber", "data_insights", "executive_highlights",
    "executive_summary", "insights", "metrics", "risk_dual_track", "sections",
    "summary", "synthesized_conclusions", "title", "verdict",
}
_REPORT_COPY_MODELS = ('full_profile', 'fullprof_forensics')
_PREVIOUS_REPORT_WORDING = {
    "行业龙头背书强：累计": "累计",
    "（存在司法暴露，需人工核验；不作低风险背书）": "，另有司法记录需要核实",
    "将核查聚焦于近12个月新增记录的结案状态与标的额，避免以历史累计涉诉掩盖当前正常经营底盘": "核查近12个月新增记录的结案状态与涉案金额",
    "立即阻断常规信用授信或前置担保安排，核查破产重整与限高失信对履约隔离的实质影响": "暂停常规授信，核实破产重整、限制高消费和失信记录对履约的影响，再评估是否需要担保",
    "负面舆情原值单列，同步交叉校验招聘脉搏、专利结构、招投标、榜单融资与风险双轨": "列示舆情条数，并对照招聘、专利、招投标、融资、榜单和司法记录",
    "健康招聘脉搏 · 零硬性红线（核验个别近期执行）": "招聘活跃，仍需核查近期执行记录",
    "司法暴露触发人工核验门禁，不能评价为健康扩张": "司法记录需逐项核实，现有就业和融资数据不足以判断经营是否稳健",
    "媒体舆情极性 × 当前/历史司法底盘": "媒体报道倾向与司法记录",
    "资本背书、权威榜单与品牌焕新协同领先": "融资、公开榜单与商标情况",
    "高壁垒发明专利 × 商业招采强共振": "发明专利占比较高，中标记录较多",
    "融资与权威榜单 × 品牌商标护城河": "融资、公开榜单与商标情况",
    "负面声量需抽核 · 当前无硬性红线": "负面舆情需核对，未发现当前重大司法风险",
    "主体核验、双轨风险与画像裁决边界": "主体信息、司法风险与评价依据",
    "高负面舆情与当前司法红线同向共振": "负面舆情与当前重大司法风险并存",
    "舆情声誉与多维成长健康度交叉印证": "舆情、经营与司法记录对照",
    "集团关联主体传导 × 商业协同": "关联企业司法风险与招投标",
    "高危红线警示（不予综合评级）": "当前存在重大风险（暂不作综合评级）",
    "风险时效分层（当前存续红线）": "当前重大风险与历史记录",
    "正向声誉主导与低风险底盘一致": "正面报道占比较高，未发现重大司法风险",
    "集团商业协同：穿透关联方中有": "关联企业招投标：已查企业中有",
    "扩张信号与高危红线严重背离": "招聘扩张与当前重大风险并存",
    "招聘/扩张与当前红线背离：": "近期招聘与扩张迹象包括",
    "扩张动能与清洁风控底盘共振": "招聘扩张，当前未发现重大司法风险",
    "招聘脉搏 × 风险时效分层": "招聘情况与司法风险",
    "风险时效双轨分层与司法核验": "近期风险与历史记录核查",
    "风险时效双轨与数据覆盖质检": "近期风险、历史记录及数据覆盖范围",
    "核心关联主体：司法传导关注": "关联企业，其中司法风险待核查",
    "当前存续高危红线集中暴露": "已查到以下仍然存续的重大风险",
    "零失信/限高/破产红线": "公开记录中未见失信、限高或破产",
    "零失信/限高/处罚红线": "公开记录中未见失信、限高或处罚",
    "舆情与风控双红灯共振：": "负面舆情与司法风险并存：",
    "当前存续高危司法红线": "当前存续重大司法风险",
    "风险时效双轨摘要": "近期风险与历史记录摘要",
    "暂未见司法红线": "公开记录中未见重大司法风险",
    "集团级传导警示": "需核查关联企业风险",
    "画像裁决口径": "综合评价依据",
    "招聘脉搏活跃": "招聘活跃",
    "暂无司法红线": "未发现重大司法风险记录",
    "局部传导关注": "个别关联企业存在司法风险",
    "阻断红线：": "重大风险事项：",
    "风险双轨：": "司法记录：",
    "裁决口径": "评价依据",
    "当前红线": "当前重大风险",
    "高危红线": "重大风险",
    "已穿透 ": "已核查 ",
    "穿透 ": "核查 ",
}


def _refresh_report_copy(text: str) -> str:
    for before, after in _PREVIOUS_REPORT_WORDING.items():
        text = text.replace(before, after)
    return text


def _scrub_user_copy(obj: Any, *, key: str = "", report_copy: bool = False) -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url", "scenario_mode",
        "priority", "priority_tier", "severity",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x, report_copy=report_copy) for x in obj]
    if isinstance(obj, str):
        text = _refresh_report_copy(obj) if report_copy or key == "关键记录" else obj
        return sanitize_scope_copy(text)
    if isinstance(obj, list):
        return [_scrub_user_copy(x, report_copy=report_copy) for x in obj]
    if isinstance(obj, dict):
        return {
            k: _scrub_user_copy(
                v,
                key=str(k),
                report_copy=(
                    (not key and k in _REPORT_COPY_FIELDS)
                    or (key == "core_analysis" and k in _REPORT_COPY_MODELS + ("sections",))
                    or report_copy
                ),
            )
            for k, v in obj.items()
        }
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v3"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    ds.setdefault("scenario_mode", "enterprise")
    core = out.get("core_analysis") if isinstance(out.get("core_analysis"), dict) else {}
    en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    ff = core.get("fullprof_forensics") if isinstance(core.get("fullprof_forensics"), dict) else None
    deep_on = bool(
        en.get("deep_probe_enabled")
        if "deep_probe_enabled" in en
        else (ff.get("deep_probe_enabled", True) if ff is not None else True)
    )
    if not deep_on:
        _aff_kws = ("关联企业", "关联主体", "集团子公司", "集团传导", "集团商业协同", "集团关联主体", "关联方风险传导")
        if ff is not None:
            ff["deep_probe_enabled"] = False
            ff["group_probe"] = {"probed_affiliates": 0, "contagion_alerts": 0, "synergy_active": 0, "affiliate_rows": [], "errors": []}
            if isinstance(ff.get("summary_kpis"), dict):
                ff["summary_kpis"]["probed_affiliates"] = 0
                ff["summary_kpis"]["contagion_alerts"] = 0
                ff["summary_kpis"]["synergy_active"] = 0
            for lk in ("consistency_checks", "key_highlights", "watch_alerts", "synthesized_conclusions"):
                if isinstance(ff.get(lk), list):
                    ff[lk] = [x for x in ff[lk] if not any(kw in str(x) for kw in _aff_kws)]
        for rr in (out.get("representative_records") or []):
            if isinstance(rr, dict) and isinstance(rr.get("关键记录"), str) and "关联企业" in rr["关键记录"]:
                rr["关键记录"] = rr["关键记录"].replace("关联企业", "被投企业")
        fp = core.get("full_profile") if isinstance(core.get("full_profile"), dict) else None
        if fp is not None and isinstance(fp.get("rep_records"), list):
            for rr in fp["rep_records"]:
                if isinstance(rr, dict) and isinstance(rr.get("关键记录"), str) and "关联企业" in rr["关键记录"]:
                    rr["关键记录"] = rr["关键记录"].replace("关联企业", "被投企业")
        if isinstance(out.get("executive_summary"), list):
            out["executive_summary"] = [x for x in out["executive_summary"] if not any(kw in str(x) for kw in _aff_kws)]
        if isinstance(out.get("insights"), list):
            out["insights"] = [x for x in out["insights"] if not any(kw in str(x) for kw in _aff_kws)]
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    _ = emit_pdf  # V3 compatibility no-op: standalone .pdf is retired
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="full-profile-skill", domain_label="企业多维综合画像")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _purge_stale_outputs(out_dir, set())

    bundle = _clean_v2_bundle(payload)
    repair_fusion_caliber(bundle)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, _scrub_user_copy(ai_insights))

    from report_evidence import enrich_report
    enrich_report(bundle, "full-profile")

    if bundle.get("data_insights_source") != "ai_override":
        from data_insights_engine import build_data_insights as _build_di
        bundle["data_insights"] = _build_di(bundle)

    import compose_fusion_report as _domain_entry
    raw_delivs = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])

    deliverables: List[Dict[str, str]] = []
    keep_paths: set[pathlib.Path] = set()
    for item in raw_delivs:
        p = pathlib.Path(str(item.get("path") or ""))
        sfx = p.suffix.lower()
        if sfx in _RETIRED_SUFFIXES or sfx not in (".html", ".pptx", ".xlsx"):
            continue
        if p.is_file() and sfx == ".html":
            raw_html = p.read_text(encoding="utf-8")
            p.write_text(enhance_flagship_html(raw_html, bundle), encoding="utf-8")
        if p.is_file():
            deliverables.append(dict(item))
            keep_paths.add(p)

    # Final purge guarantee: zero retired (.md/.pdf/.docx) or stale files remain
    _purge_stale_outputs(out_dir, keep_paths)

    data_path = out_dir / "data.json"
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})
    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "scenario_mode": "enterprise",
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into HTML + PPTX + Excel + data.json deliverables."
    )
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
