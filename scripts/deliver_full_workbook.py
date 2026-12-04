#!/usr/bin/env python3
"""Generate 6-Sheet Full Enterprise Panorama Verification Workbook (.xlsx) for full-profile-skill."""
from __future__ import annotations

import math
import pathlib
import unicodedata
from typing import Any, Mapping, Sequence

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from full_profile_model import build_full_profile_model
from fullprof_forensics import build_fullprof_forensics


_NAVY_FILL = PatternFill("solid", fgColor="FF0B3768")
_WHITE_FILL = PatternFill("solid", fgColor="FFFFFFFF")
_ZEBRA_FILL = PatternFill("solid", fgColor="FFF8FBFF")
_AMBER_FILL = PatternFill("solid", fgColor="FFFEF3C7")

_HEADER_FONT = Font(name="PingFang SC", size=10, bold=True, color="FFFFFFFF")
_TITLE_FONT = Font(name="PingFang SC", size=13, bold=True, color="FF0B3768")
_SEC_FONT = Font(name="PingFang SC", size=11, bold=True, color="FF0B3768")
_BODY_FONT = Font(name="PingFang SC", size=10, color="FF1E293B")
_BOLD_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF0F172A")
_MUTED_FONT = Font(name="PingFang SC", size=9, color="FF64748B")
_WARN_FONT = Font(name="PingFang SC", size=10, bold=True, color="FF92400E")

_THIN = Side(style="thin", color="FFCBD5E1")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _vw(text: str) -> float:
    return sum(2.05 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.0 for ch in text)


def _lines(text: str, width: float) -> int:
    if not text:
        return 1
    usable = max(8.0, width - 2.5)
    return max(1, sum(max(1, math.ceil((_vw(ln) * 1.08) / usable)) for ln in str(text).split("\n")))


def _banner(ws, max_col: int, title: str, subtitle: str) -> int:
    ws.views.sheetView[0].showGridLines = True
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    ws.cell(1, 1, title).font = _TITLE_FONT
    ws.cell(2, 1, subtitle).font = _MUTED_FONT
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 24
    return 4


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, empty_msg: str = "当前维度未返回可展示明细记录。") -> int:
    wrap_cols = wrap_cols or set()
    ws.row_dimensions[start_row].height = 26
    for idx, (h, w) in enumerate(zip(headers, widths), start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
        c = ws.cell(start_row, idx, h)
        c.fill = _NAVY_FILL
        c.font = _HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = _BORDER
    if not rows:
        ws.merge_cells(start_row=start_row + 1, start_column=1, end_row=start_row + 1, end_column=len(headers))
        c = ws.cell(start_row + 1, 1, empty_msg)
        c.fill = _ZEBRA_FILL
        c.font = _MUTED_FONT
        for idx in range(1, len(headers) + 1):
            ws.cell(start_row + 1, idx).border = _BORDER
        ws.row_dimensions[start_row + 1].height = 24
        return start_row + 3
    cur = start_row + 1
    for r_i, row in enumerate(rows):
        zebra = r_i % 2 == 1
        max_ln = 1
        for c_i, val in enumerate(row, start=1):
            cell = ws.cell(cur, c_i, val if val not in (None, "") else "-")
            cell.fill = _ZEBRA_FILL if zebra else _WHITE_FILL
            cell.font = _BOLD_FONT if c_i == 1 else _BODY_FONT
            cell.alignment = Alignment(horizontal="right" if isinstance(val, (int, float)) else "left", vertical="top" if c_i in wrap_cols else "center", wrap_text=(c_i in wrap_cols))
            cell.border = _BORDER
            if c_i in wrap_cols:
                max_ln = max(max_ln, _lines(str(cell.value), widths[c_i - 1]))
        ws.row_dimensions[cur].height = max(22, min(115, max_ln * 15 + 8))
        cur += 1
    return cur + 1


def _dict_table(ws, start_row: int, title: str, rows: Sequence[Mapping[str, Any]], max_cols: int = 5) -> int:
    ws.cell(start_row, 1, title).font = _SEC_FONT
    if not rows:
        return _table(ws, start_row + 1, ["字段/条目", "说明"], [], [28, 64])
    raw_cols = list(rows[0].keys())[:max_cols]
    # Auto-prune detail columns whose empty/"-" rate >= 60% (always retain first identifier column)
    if len(rows) >= 3 and len(raw_cols) > 2:
        pruned = [raw_cols[0]]
        for c in raw_cols[1:]:
            empty_n = sum(1 for r in rows if str(r.get(c) if r.get(c) is not None else "").strip() in ("", "-", "—", "暂无", "None"))
            if empty_n / len(rows) < 0.60:
                pruned.append(c)
        cols = pruned if len(pruned) >= 2 else raw_cols
    else:
        cols = raw_cols
    widths = [24] * len(cols)
    if len(widths) >= 2:
        widths[-1] = 38
    return _table(ws, start_row + 1, cols, [[r.get(c, "-") for c in cols] for r in rows], widths, wrap_cols=set(range(1, len(cols) + 1)))


def build_full_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write Enterprise 360 Verification Workbook (.xlsx) with L3 Cross-Consistency & Opt-In L4 Group Sheet."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    en = ds.get("enabled_modules") or {}
    dry_run = bool(ds.get("dry_run"))
    model = core.get("full_profile") or build_full_profile_model(payload, dry_run=dry_run)
    forensics = core.get("fullprof_forensics")
    deep_on = bool(
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, Mapping) and "deep_probe_enabled" in forensics
        else en.get("deep_probe_enabled", True)
    )
    if not isinstance(forensics, Mapping):
        forensics = build_fullprof_forensics(payload, model=model, dry_run=dry_run, deep_probe_enabled=deep_on)
    hygiene_text = str((ds.get("data_hygiene") or {}).get("summary_text") or "")
    wb = openpyxl.Workbook()

    # Sheet 1: 全维度总览与边界
    ws1 = wb.active
    ws1.title = "全维度总览与边界"
    sub1 = f"生成时间：{model['generated_at']} | 章节覆盖率：{model['coverage_pct']}% | 裁决：{model['verdict']['level']}" + (f" | 质检：{hygiene_text}" if hygiene_text else "")
    r = _banner(ws1, 3, f"{model['subject_name']} · 企业全维度画像与裁决边界", sub1)
    ws1.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    c_warn = ws1.cell(r, 1, f"⚠️ 口径声明：{model['verdict']['summary']}")
    c_warn.fill = _AMBER_FILL
    c_warn.font = _WARN_FONT
    ws1.row_dimensions[r].height = 24
    r += 2
    ws1.cell(r, 1, "一、核心客观事实指标").font = _SEC_FONT
    m_rows = [[m.get("label"), m.get("value"), m.get("hint", "-")] for m in model["metrics"]]
    if deep_on:
        fk = forensics.get("summary_kpis") or {}
        m_rows.append([
            "L4 集团子公司穿透",
            f"穿透 {fk.get('probed_affiliates', 0)} 家（风险传导 {fk.get('contagion_alerts', 0)} / 招采协同 {fk.get('synergy_active', 0)}）",
            "跨风险与招投标 MCP 集团级穿透核验",
        ])
    r = _table(ws1, r + 1, ["指标名称", "当前值", "口径边界说明"], m_rows, [24, 30, 54], wrap_cols={3})
    ws1.cell(r, 1, "二、L3 十域交叉一致性体检").font = _SEC_FONT
    r = _table(
        ws1, r + 1,
        ["交叉体检维度", "客观比对事实", "健康度判定"],
        [[c["check_pair"], c["evidence"], c["status"]] for c in (forensics.get("consistency_checks") or [])],
        [24, 56, 26],
        wrap_cols={2, 3},
    )
    ws1.cell(r, 1, "三、跨维度交叉洞察").font = _SEC_FONT
    _table(ws1, r + 1, ["洞察维度", "事实依据", "解读与边界"], [[i.get("feature"), i.get("evidence"), i.get("interpretation")] for i in model["insights"]], [22, 42, 50], wrap_cols={2, 3})
    ws1.freeze_panes = "A8"

    # Sheet 2: 工商与股权投资
    ws2 = wb.create_sheet("工商与股权投资")
    r2 = _banner(ws2, 4, f"{model['subject_name']} · 工商登记、股东与对外投资", "工商与信用代码是数据归属准入核心")
    ws2.cell(r2, 1, "工商登记基线").font = _SEC_FONT
    r2 = _table(ws2, r2 + 1, ["登记字段", "披露值"], [[kv["label"], kv["value"]] for kv in model["base_kv"]], [26, 68], wrap_cols={2})
    r2 = _dict_table(ws2, r2, "主要股东列表", model["shareholders"], max_cols=4)
    _dict_table(ws2, r2, "对外投资明细", model["investments"], max_cols=4)
    ws2.freeze_panes = "A5"

    # Sheet 3: 知识产权与创新
    ws3 = wb.create_sheet("知识产权与创新")
    r3 = _banner(ws3, 2, f"{model['subject_name']} · 专利与商标公开统计", "仅汇总上游返回计数；未核验权属及有效性前不作技术壁垒定级")
    _table(ws3, r3, ["知产统计维度", "披露值"], [[kv["label"], kv["value"]] for kv in model["innovation_kv"]], [28, 66], wrap_cols={2})
    ws3.freeze_panes = "A5"

    # Sheet 4: 经营招投标与舆情
    ws4 = wb.create_sheet("经营招投标与舆情")
    r4 = _banner(ws4, 3, f"{model['subject_name']} · 经营体量、招投标、舆情与招聘统计", "不同数据来源统计窗口相互独立")
    _table(
        ws4,
        r4,
        ["所属领域", "指标/字段名", "披露值"],
        (
            [["经营资本", kv["label"], kv["value"]] for kv in model["operation_kv"]]
            + [["招投标", kv["label"], kv["value"]] for kv in model["bidding_kv"]]
            + [["舆情统计", kv["label"], kv["value"]] for kv in model["news_kv"]]
            + [["招聘统计", kv["label"], kv["value"]] for kv in model["recruitment_kv"]]
        ),
        [18, 28, 62],
        wrap_cols={3},
    )
    ws4.freeze_panes = "A5"

    # Sheet 5: 风险与司法核验
    ws5 = wb.create_sheet("风险与司法核验")
    r5 = _banner(ws5, 6, f"{model['subject_name']} · 7类独立风险维度与开庭公告", "严格保留各类风险事件独立计数，不跨类加总")
    ws5.cell(r5, 1, "风险维度独立计数").font = _SEC_FONT
    r5 = _table(ws5, r5 + 1, ["风险维度", "记录数"], [[r.get("风险维度"), r.get("记录数")] for r in model["risk_dims"]], [30, 20])
    _dict_table(ws5, r5, "开庭公告样本明细", model["hearings"], max_cols=6)
    ws5.freeze_panes = "A5"

    # Sheet 6: 证据缺口与人工核查清单
    ws6 = wb.create_sheet("证据缺口与核查清单")
    r6 = _banner(ws6, 3, f"{model['subject_name']} · 人工复核清单、十域覆盖与警报", "建议商务/风控评审逐条完成下表核查后再做决策")
    check_rows = [[f"口径#{i+1}", d, "待复核"] for i, d in enumerate(model["disclosures"])]
    check_rows += [[f"跨域预警#{i+1}", a, "重点关注"] for i, a in enumerate(forensics.get("watch_alerts") or [])]
    check_rows += [[f"亮点#{i+1}", h, "正向事实"] for i, h in enumerate(forensics.get("key_highlights") or [])]
    check_rows += [[f"关注#{i+1}", c, "需人工核验原文"] for i, c in enumerate(model["verdict"]["key_concerns"])]
    check_rows += [[d["domain"], "全维度全景检查项", d["status"]] for d in (forensics.get("domain_10") or [])]
    check_rows += [[f"关键记录#{i+1}", f"{r.get('维度', '-')}: {r.get('关键记录', '-')}", "已记录"] for i, r in enumerate(model["rep_records"])]
    _table(ws6, r6, ["核查项", "核验内容与证据边界", "核验状态"], check_rows, [20, 66, 22], wrap_cols={2})
    ws6.freeze_panes = "A5"

    # Sheet 7 (Opt-in): L4 集团子公司风险传导与商业协同 — skipped completely when --no-deep-probe
    if deep_on:
        ws7 = wb.create_sheet("集团子公司传导与协同")
        gp = forensics.get("group_probe") or {}
        probed_n = int(gp.get("probed_affiliates") or 0)
        r7 = _banner(
            ws7,
            8,
            f"{model['subject_name']} · L4 集团子公司/关联方风险传导与商业招采协同",
            f"已穿透 {probed_n} 家核心关联主体：检出司法传导关注 {int(gp.get('contagion_alerts') or 0)} 家、招采商业协同 {int(gp.get('synergy_active') or 0)} 家。",
        )
        aff_rows = [
            [
                a.get("enterprise"),
                a.get("relation"),
                a.get("ratio"),
                a.get("risk_score"),
                a.get("contagion_level"),
                a.get("risk_flags"),
                a.get("bidding_total"),
                f"{a.get('synergy_tag', '-')}｜{a.get('latest_bid', '-')}",
            ]
            for a in (gp.get("affiliate_rows") or [])
        ]
        empty_l4 = f"已穿透 {probed_n} 家关联主体，暂未检出司法传导或招采协同记录。" if probed_n else "当前目标企业暂无可穿透的企业类对外投资或机构关联方。"
        _table(
            ws7,
            r7,
            ["关联主体名称", "关联关系", "持股/投资比例", "风险分", "传导判定", "司法暴露明细", "招投标数", "商业招采协同线索"],
            aff_rows,
            [30, 16, 14, 10, 16, 26, 12, 38],
            wrap_cols={1, 6, 8},
            empty_msg=empty_l4,
        )
        ws7.freeze_panes = "A5"

    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
