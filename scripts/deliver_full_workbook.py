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


def _table(ws, start_row: int, headers: Sequence[str], rows: Sequence[Sequence[Any]], widths: Sequence[float], *, wrap_cols: set[int] | None = None, empty_msg: str = "本次查询未取得该项明细。") -> int:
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


def _review_copy(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    for old, new in (
        ("上游风险评分", "数据来源提供的风险评分"),
        ("招聘平台公开数量；不代表经营动能或扩张结果", "按招聘平台公开的岗位统计，实际新增人数需向企业确认。"),
        ("上游原始评分；接口未返回阈值/方向说明，存在司法暴露时不得解读为低风险", "来源未说明分数方向或评级阈值，请结合司法记录核对。"),
        (
            "上游当前值与近三月值相同，两个时间窗口不可区分；不能视为两次独立招聘信号",
            "公开资料显示，当前与近3个月的招聘数量相同，两段记录是否重合有待核实。",
        ),
        ("关联方数量（风险传导面）", "对外投资被投企业数量"),
        ("（时效分层见风险双轨）", "（近期和历史记录见风险与司法核验表）"),
        ("当前失信被执行人红线记录数", "当前失信被执行人记录数"),
        ("实质红线风险", "重点司法风险"),
        ("；报告严格基于公开事实与多维交叉印证呈现，不生成主观加权评分。", "。"),
        ("风险时效分层显示", "司法记录按时间统计，"),
        ("（涉诉以历史常态记录为主，聚焦核验近期进展）", "，需核查近期进展"),
        ("发现当前存续高危司法/合规线索：", "当前存续或近期司法记录："),
        ("，需人工司法核验、风险等级「高风险」；建议优先启动专项司法与履约核验。", "。风险关注程度较高，建议核对案件进展与履约情况。"),
        ("专利研发结构 × 商业招投标落地", "专利与招投标记录"),
        ("投资版图 × 主体存续质量", "被投资企业经营状态"),
        ("对外投资主体存续质量平稳", "样本中未见被投资企业注销或吊销"),
        ("招聘扩张与当前重大风险并存", "在招岗位与当前司法风险并存"),
        ("人才与扩张：", "招聘情况："),
        ("研发与商业化双强印证：", "专利与招投标记录："),
        ("，技术研发与 B2B/政企商业落地高度匹配。", "。"),
        ("外部声誉健康度高：", "媒体报道分布："),
        ("，与当前存续 当前失信", "。另有当前失信"),
        (" 同向验证，风险传导确定性高。", "。"),
        ("品牌维护动能走弱：", "商标有效状态："),
        ("集团传导提示：", "关联企业司法记录："),
        ("家存在司法传导关注信号", "家的司法情况待核"),
        ("，可开展集团级联合客户挖掘。", "。"),
        ("近期招聘与扩张迹象包括", "近期招聘记录包括"),
        ("，须重点核查履约与资金链真实压力。", "。建议核对案件进展和履约情况。"),
        ("已确认 — 工商基础信息中的企业名称和统一社会信用代码已返回", "已取得登记名称和统一社会信用代码"),
        ("（低风险，另有司法记录需要核实）", "（另有司法记录需要核实）"),
    ):
        value = value.replace(old, new)
    return value


def build_full_workbook(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    """Write Enterprise 360 Verification Workbook (.xlsx) with Cross-Consistency & Opt-In Group Sheet."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    en = ds.get("enabled_modules") or {}
    dry_run = bool(ds.get("dry_run"))
    model = core.get("full_profile") or build_full_profile_model(payload, dry_run=dry_run)
    forensics = core.get("fullprof_forensics")
    deep_on = bool(
        en.get("deep_probe_enabled")
        if "deep_probe_enabled" in en
        else (forensics.get("deep_probe_enabled", True) if isinstance(forensics, Mapping) else True)
    )
    if not isinstance(forensics, Mapping):
        forensics = build_fullprof_forensics(payload, model=model, dry_run=dry_run, deep_probe_enabled=deep_on)
    hygiene_text = str((ds.get("data_hygiene") or {}).get("summary_text") or "")
    hygiene_text = (
        hygiene_text.replace("8 大直连域完整度", "已覆盖数据类别")
        .replace("核查跨域明细原始记录", "原始明细")
        .replace("清洗后有效", "整理后保留")
        .replace("跨表归一化去重剔除", "删除重复记录")
    )
    wb = openpyxl.Workbook()

    # Sheet 1: 经营与风险概况
    ws1 = wb.active
    ws1.title = "经营与风险概况"
    sub1 = f"生成时间：{model['generated_at']} | 章节覆盖率：{model['coverage_pct']}% | 核查结果：{model['verdict']['level']}" + (f" | 记录整理：{hygiene_text}" if hygiene_text else "")
    r = _banner(ws1, 3, f"{model['subject_name']} · 企业经营与风险概况", sub1)
    ws1.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
    c_warn = ws1.cell(r, 1, f"核查摘要：{_review_copy(model['verdict']['summary'])}")
    c_warn.fill = _AMBER_FILL
    c_warn.font = _WARN_FONT
    ws1.row_dimensions[r].height = 24
    r += 2
    ws1.cell(r, 1, "一、主要指标").font = _SEC_FONT
    m_rows = [[_review_copy(m.get("label")), m.get("value"), _review_copy(m.get("hint", "-"))] for m in model["metrics"]]
    dual = model.get("risk_dual_track") if isinstance(model.get("risk_dual_track"), Mapping) else {}
    if dual and (dual.get("current_items") or dual.get("historical_items")):
        m_rows.append([
            "近期风险与历史记录",
            f"存续或近12个月 {int(dual.get('current_count') or 0)} 项 ｜ 12个月前 {int(dual.get('historical_count') or 0)} 项",
            f"日期分界 {dual.get('cutoff_date', '-')}；{_review_copy(dual.get('verdict', '-'))}",
        ])
    if deep_on:
        fk = forensics.get("summary_kpis") or {}
        m_rows.append([
            "集团子公司核查",
            f"核查 {fk.get('probed_affiliates', 0)} 家（司法风险待核 {fk.get('contagion_alerts', 0)}，有招投标记录 {fk.get('synergy_active', 0)}）",
            "关联企业司法与招投标记录",
        ])
    r = _table(ws1, r + 1, ["指标名称", "当前值", "统计说明"], m_rows, [26, 34, 54], wrap_cols={3})
    ws1.cell(r, 1, "二、分项对照").font = _SEC_FONT
    r = _table(
        ws1, r + 1,
        ["对照项目", "对照依据", "对照结果"],
        [[_review_copy(c["check_pair"]), _review_copy(c["evidence"]), _review_copy(c["status"])] for c in (forensics.get("consistency_checks") or [])],
        [26, 58, 28],
        wrap_cols={2, 3},
    )
    ws1.cell(r, 1, "三、其他值得关注的记录").font = _SEC_FONT
    _table(ws1, r + 1, ["事项", "事实依据", "核查说明"], [[i.get("feature"), _review_copy(i.get("evidence")), _review_copy(i.get("interpretation"))] for i in model["insights"]], [22, 42, 50], wrap_cols={2, 3})
    ws1.freeze_panes = "A8"

    # Sheet 2: 工商与股权投资
    ws2 = wb.create_sheet("工商与股权投资")
    r2 = _banner(ws2, 4, f"{model['subject_name']} · 工商登记、股东与对外投资", "按企业名称及统一社会信用代码核对登记主体。")
    ws2.cell(r2, 1, "工商登记信息").font = _SEC_FONT
    r2 = _table(ws2, r2 + 1, ["登记字段", "披露值"], [[kv["label"], kv["value"]] for kv in model["base_kv"]], [26, 68], wrap_cols={2})
    r2 = _dict_table(ws2, r2, "主要股东列表", model["shareholders"], max_cols=4)
    _dict_table(ws2, r2, "对外投资明细", model["investments"], max_cols=4)
    ws2.freeze_panes = "A5"

    # Sheet 3: 专利与商标
    ws3 = wb.create_sheet("专利与商标")
    r3 = _banner(ws3, 2, f"{model['subject_name']} · 专利与商标公开统计", "以下为公开记录数量。专利和商标的权属、有效性需逐项核实。")
    _table(ws3, r3, ["统计项目", "披露值"], [[kv["label"], kv["value"]] for kv in model["innovation_kv"]], [28, 66], wrap_cols={2})
    ws3.freeze_panes = "A5"

    # Sheet 4: 经营招投标与舆情
    ws4 = wb.create_sheet("经营招投标与舆情")
    r4 = _banner(ws4, 5, f"{model['subject_name']} · 经营规模、榜单、融资、招投标、舆情与招聘", "各项统计覆盖的时间范围可能不同。")
    r4 = _table(
        ws4,
        r4,
        ["所属领域", "指标/字段名", "披露值"],
        (
            [["经营资本", kv["label"], kv["value"]] for kv in model["operation_kv"]]
            + [["招投标", kv["label"], kv["value"]] for kv in model["bidding_kv"]]
            + [["舆情统计", kv["label"], kv["value"]] for kv in model["news_kv"]]
            + [
                [
                    "招聘统计",
                    "招聘数据统计期间" if kv["label"] == "窗口口径" else kv["label"],
                    _review_copy(kv["value"]) if kv["label"] == "窗口口径" else kv["value"],
                ]
                for kv in model["recruitment_kv"]
            ]
        ),
        [18, 28, 62],
        wrap_cols={3},
    )
    if model.get("rankings"):
        r4 = _dict_table(ws4, r4, "企业上榜记录", model["rankings"], max_cols=5)
    if model.get("financing"):
        _dict_table(ws4, r4, "历次融资记录", model["financing"], max_cols=4)
    ws4.freeze_panes = "A5"

    # Sheet 5: 风险与司法核验
    ws5 = wb.create_sheet("风险与司法核验")
    dual_verdict = str(_review_copy(dual.get("verdict") or "各类记录分别计数"))
    dual_cut = str(dual.get("cutoff_date") or "-")
    r5 = _banner(ws5, 6, f"{model['subject_name']} · 近期风险与历史记录核查", f"日期分界：{dual_cut} ｜ {dual_verdict} ｜ 各类记录分别计数。")
    ws5.cell(r5, 1, "一、存续、近期及历史记录").font = _SEC_FONT
    dual_rows = [
        ["存续或近12个月", str(x.get("category") or "-"), str(x.get("count") or "-"), str(x.get("latest_date") or "-"), str(x.get("label") or "-").replace("；全量 ", "；累计披露 ")]
        for x in (dual.get("current_items") or [])
        if isinstance(x, Mapping)
    ] + [
        ["已结或12个月前", str(x.get("category") or "-"), str(x.get("count") or "-"), str(x.get("latest_date") or "-"), str(x.get("label") or "-").replace("；全量 ", "；累计披露 ")]
        for x in (dual.get("historical_items") or [])
        if isinstance(x, Mapping)
    ]
    r5 = _table(
        ws5, r5 + 1,
        ["时期", "风险类别", "涉及条数", "最新日期", "记录摘要"],
        dual_rows,
        [22, 24, 14, 16, 52],
        wrap_cols={5},
        empty_msg="本次查询范围内未见存续、近期或历史异常记录。",
    )
    ws5.cell(r5, 1, "二、各类风险记录数量").font = _SEC_FONT
    r5 = _table(
        ws5, r5 + 1,
        ["风险维度", "累计披露条数", "当前存续/近12月", "12个月前", "最新日期"],
        [
            [
                r.get("风险维度"),
                r.get("记录数"),
                r.get("当前存续/近12月", "-"),
                r.get("历史/12月前", "-"),
                r.get("最新日期", "-"),
            ]
            for r in model["risk_dims"]
        ],
        [24, 18, 22, 18, 18],
    )
    _dict_table(ws5, r5, "三、开庭公告样本", model["hearings"], max_cols=6)
    ws5.freeze_panes = "A5"

    # Sheet 6: 证据缺口与人工核查清单
    ws6 = wb.create_sheet("待核事项与数据范围")
    r6 = _banner(ws6, 3, f"{model['subject_name']} · 待核事项与数据范围", "列出待核事项、数据覆盖情况及代表性记录。")
    check_rows = [[f"数据说明 {i+1}", _review_copy(d), "待复核"] for i, d in enumerate(model["disclosures"])]
    check_rows += [[f"风险事项 {i+1}", _review_copy(a), "重点关注"] for i, a in enumerate(forensics.get("watch_alerts") or [])]
    check_rows += [[f"补充事实 {i+1}", _review_copy(h), "补充记录"] for i, h in enumerate(forensics.get("key_highlights") or [])]
    check_rows += [[f"待核事项 {i+1}", _review_copy(c), "待核原文"] for i, c in enumerate(model["verdict"]["key_concerns"])]
    check_rows += [[d["domain"], "数据覆盖情况", d["status"]] for d in (forensics.get("domain_10") or [])]
    check_rows += [[f"代表性记录 {i+1}", f"{r.get('维度', '-')}: {_review_copy(r.get('关键记录', '-'))}", "已记录"] for i, r in enumerate(model["rep_records"])]
    _table(ws6, r6, ["核查项", "核查说明", "核验状态"], check_rows, [20, 66, 22], wrap_cols={2})
    ws6.freeze_panes = "A5"

    # Sheet 7 (Opt-in): 集团子公司风险传导与商业协同 — skipped completely when deep_on=False
    if deep_on:
        ws7 = wb.create_sheet("关联企业司法与招投标")
        gp = forensics.get("group_probe") or {}
        probed_n = int(gp.get("probed_affiliates") or 0)
        r7 = _banner(
            ws7,
            8,
            f"{model['subject_name']} · 关联主体司法及招投标记录",
            f"已核查 {probed_n} 家关联主体，其中 {int(gp.get('contagion_alerts') or 0)} 家的司法风险待核，{int(gp.get('synergy_active') or 0)} 家有招投标记录。",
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
        empty_l4 = f"已核查 {probed_n} 家关联主体，本次查询未见司法风险或招投标记录。" if probed_n else "本次查询未取得企业类对外投资或机构关联方记录。"
        _table(
            ws7,
            r7,
            ["关联主体名称", "关联关系", "持股/投资比例", "风险分", "司法风险", "司法风险明细", "招投标数", "招投标摘要"],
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
