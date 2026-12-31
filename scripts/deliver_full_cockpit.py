#!/usr/bin/env python3
"""Offline 360 Enterprise Panorama Cockpit HTML generator for full-profile-skill."""
from __future__ import annotations

import html
import json
import pathlib
from typing import Any, Dict, List, Mapping

from full_profile_model import build_full_profile_model
from fullprof_forensics import build_fullprof_forensics
from static_charts import embed_static_charts


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _short_label(name: Any, limit: int = 9) -> str:
    s = str(name or "-").strip()
    for suf in ("股份有限公司", "有限责任公司", "有限公司"):
        if s.endswith(suf) and len(s) > len(suf) + 2:
            s = s[: -len(suf)]
            break
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _kv_table_html(items: List[Dict[str, str]]) -> str:
    if not items:
        return '<div class="empty">当前维度未返回字段</div>'
    rows = "".join(f'<tr><th>{_esc(kv["label"])}</th><td>{_esc(kv["value"])}</td></tr>' for kv in items)
    return f'<table class="kv-tbl"><tbody>{rows}</tbody></table>'


def render_full_cockpit_html(payload: Mapping[str, Any]) -> str:
    """Render standalone offline 360 Enterprise Panorama Board HTML with Cross-Consistency & Opt-In Group Panel."""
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
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    charts: List[str] = []
    f_counts = model.get("factual_counts") or []
    if f_counts:
        charts.append(
            _chart_block(
                "各类公开记录数量",
                "bar",
                {"type": "bar", "orient": "v", "names": [c["label"] for c in f_counts[:10]], "values": [c["value"] for c in f_counts[:10]]},
            )
        )
    r_dims = model.get("risk_dims") or []
    if r_dims:
        names = [str(r.get("风险维度") or "-") for r in r_dims[:8]][::-1]
        vals = []
        for r in r_dims[:8][::-1]:
            try:
                vals.append(float(str(r.get("记录数") or 0).replace(",", "")))
            except ValueError:
                vals.append(0.0)
        charts.append(
            _chart_block("司法与行政公开记录数量", "bar", {"type": "bar", "orient": "h", "names": names, "values": vals})
        )
    news_map = {str(kv.get("label") or ""): str(kv.get("value") or "") for kv in (model.get("news_kv") or [])}
    sent_items: List[Dict[str, Any]] = []
    for k_src, k_lbl in (("正面舆情", "正面舆情"), ("中立舆情", "中立舆情"), ("负面舆情", "负面舆情(单列核验)")):
        raw_s = news_map.get(k_src, "").replace(",", "").strip()
        if raw_s.isdigit():
            v_int = int(raw_s)
            if v_int >= 0:
                sent_items.append({"name": k_lbl, "value": v_int})
    if sent_items and any(x["value"] > 0 for x in sent_items):
        charts.append(
            _chart_block("正面、中立与负面报道分布", "pie", {"type": "pie", "donut": True, "data": sent_items})
        )
    pat_brk = [p for p in (model.get("patent_breakdown") or []) if isinstance(p, Mapping) and int(p.get("value") or 0) > 0]
    if len(pat_brk) >= 2:
        charts.append(
            _chart_block("公开专利类型（件）", "pie", {"type": "pie", "donut": True, "data": pat_brk})
        )
    if deep_on:
        aff_rows = [
            a for a in ((forensics.get("group_probe") or {}).get("affiliate_rows") or [])
            if isinstance(a, Mapping) and isinstance(a.get("bidding_total"), (int, float)) and float(a.get("bidding_total") or 0) > 0
        ]
        if aff_rows:
            top_aff = sorted(aff_rows, key=lambda x: float(x.get("bidding_total") or 0), reverse=True)[:8][::-1]
            charts.append(
                _chart_block(
                    "集团关联主体公开标讯分布（条）",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "names": [_short_label(a.get("enterprise"), 9) for a in top_aff],
                        "values": [float(a.get("bidding_total") or 0) for a in top_aff],
                    },
                )
            )
    if len(charts) < 2:
        charts.append(
            _chart_block(
                "章节事实覆盖度（非主观评分）",
                "gauge",
                {"type": "gauge", "value": int(model.get("coverage_pct") or 0), "max": 100, "level": str((model.get("verdict") or {}).get("level") or "待核验")},
            )
        )
    if len(charts) < 2:
        dom_rows = list(forensics.get("domain_10") or [])[:8][::-1]
        if dom_rows:
            charts.append(
                _chart_block(
                    "多业务域数据覆盖概览（1=已覆盖）",
                    "bar",
                    {
                        "type": "bar",
                        "orient": "h",
                        "names": [str(d.get("domain") or "-")[:10] for d in dom_rows],
                        "values": [1.0 if "已覆盖" in str(d.get("status") or "") else 0.0 for d in dom_rows],
                    },
                )
            )
    charts_html = f'<section id="profile-charts" class="chart-grid" aria-label="统计图表">{"".join(charts)}</section>'

    kpi_cards = list((model.get("metrics") or [])[:8])
    if deep_on:
        fk = forensics.get("summary_kpis") or {}
        kpi_cards.append({
            "label": "集团子公司核查",
            "value": f"{fk.get('probed_affiliates', 0)} 家",
            "hint": f"发现风险记录 {fk.get('contagion_alerts', 0)} 家 / 招投标情况 {fk.get('synergy_active', 0)} 家",
        })
    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(m.get("label"))}</div>'
        f'<div class="kv">{_esc(m.get("value"))}</div>'
        f'<div class="kh">{_esc(m.get("hint", ""))}</div></div>'
        for m in kpi_cards
    )
    disclosures = model.get("disclosures") or []
    scope_notes = [
        str(note).replace("；报告严格基于公开事实与多维交叉印证呈现，不生成主观加权评分。", "。")
        for note in disclosures if not str(note).startswith("综合评价依据：")
    ]
    disc_html = (
        '<details class="notice"><summary>企业身份与风险核查说明</summary><ul>'
        + "".join(f'<li>{_esc(note)}</li>' for note in scope_notes) + "</ul></details>"
    ) if scope_notes else ""
    hygiene_bar = f'<div class="hygiene-bar"><strong>数据问题及处理：</strong>{_esc(hygiene_text)}</div>' if hygiene_text else ""

    # Cross-Domain Growth & Health Cross-Validation Matrix
    chk_trs = "".join(
        f'<tr><td><strong>{_esc(c["check_pair"])}</strong></td>'
        f'<td>{_esc(c["evidence"])}</td>'
        f'<td><span class="badge">{_esc(c["status"])}</span></td></tr>'
        for c in (forensics.get("consistency_checks") or [])
    )
    alert_items = "".join(f'<div class="check-note check-caution"> {_esc(a)}</div>' for a in (forensics.get("watch_alerts") or []))
    hl_items = "".join(f'<div class="check-note"> {_esc(h)}</div>' for h in (forensics.get("key_highlights") or []))
    l3_html = (
        '<div class="card">'
        '<div class="panel-title">经营与风险记录交叉核对</div>'
        f'{hl_items}{alert_items}'
        + (
            '<table class="data-tbl" style="margin-top:10px;"><thead><tr><th>核对项目</th><th>公开记录</th><th>核对结果</th></tr></thead>'
            f'<tbody>{chk_trs}</tbody></table>'
            if chk_trs
            else '<div class="empty" style="margin-top:8px;">本次范围暂缺可相互核对的记录。</div>'
        )
        + '</div>'
    )

    # Group-level Subsidiary Risk Contagion & Commercial Synergy — STRICTLY omitted when deep_on=False
    l4_html = ""
    if deep_on:
        gp = forensics.get("group_probe") or {}
        probed_n = int(gp.get("probed_affiliates") or 0)
        aff_trs = "".join(
            f'<tr><td><strong>{_esc(a.get("enterprise"))}</strong></td>'
            f'<td>{_esc(a.get("relation"))} ({_esc(a.get("ratio"))})</td>'
            f'<td>{_esc(a.get("risk_score"))}</td>'
            f'<td><span class="badge">{_esc(a.get("contagion_level"))}</span></td>'
            f'<td>{_esc(a.get("risk_flags"))}</td>'
            f'<td>{_esc(a.get("bidding_total"))} ｜ {_esc(a.get("synergy_tag"))}</td></tr>'
            for a in (gp.get("affiliate_rows") or [])
        ) or f'<tr><td colspan="6" style="color:#64748b;">{"已核查 " + str(probed_n) + " 家关联主体，暂未检出司法传导或招采记录。" if probed_n else "当前目标主体暂无可核查的企业类对外投资或机构股东。"}</td></tr>'
        l4_html = (
            '<div class="card">'
            f'<div class="panel-title">关联企业司法风险及招投标情况（已核查 {probed_n} 家 ｜ 发现风险记录 {int(gp.get("contagion_alerts") or 0)} 家 ｜ 商业协同 {int(gp.get("synergy_active") or 0)} 家）</div>'
            '<table class="data-tbl"><thead><tr><th>关联主体</th><th>关系/比例</th><th>风险分</th><th>司法风险</th><th>司法暴露</th><th>招投标情况</th></tr></thead>'
            f'<tbody>{aff_trs}</tbody></table></div>'
        )
    ins_html = "".join(
        f'<div class="ins-card"><strong>{_esc(i.get("feature"))}</strong><div class="ev">{_esc(i.get("evidence"))}</div><div class="interp">{_esc(i.get("interpretation"))}</div></div>'
        for i in model.get("insights") or []
    ) or '<div class="empty">当前未产生交叉洞察。</div>'

    # Optional Shareholder, Rankings & Financing structured cards (strictly omit empty tables)
    extra_cards: List[str] = []
    sh_list = model.get("shareholders") or []
    if sh_list:
        sh_trs = "".join(
            f'<tr><td><strong>{_esc(r.get("股东名称") or r.get("name") or "-")}</strong></td>'
            f'<td>{_esc(r.get("持股比例") or r.get("ratio") or "-")}</td>'
            f'<td>{_esc(r.get("认缴金额") or "-")}</td>'
            f'<td>{_esc(r.get("股东类型") or "-")}</td></tr>'
            for r in sh_list[:12]
        )
        extra_cards.append(
            '<div class="card"><div class="panel-title">主要股东与持股结构（保留原始精度）</div>'
            '<table class="data-tbl"><thead><tr><th>股东名称</th><th>持股比例</th><th>认缴/持股数</th><th>股东类型</th></tr></thead>'
            f'<tbody>{sh_trs}</tbody></table></div>'
        )
    rk_list = model.get("rankings") or []
    if rk_list:
        rk_trs = "".join(
            f'<tr><td><strong>{_esc(r.get("榜单名称") or "-")}</strong></td>'
            f'<td>{_esc(r.get("年份") or "-")}</td>'
            f'<td>{_esc(r.get("排名") or "-")}</td>'
            f'<td>{_esc(r.get("发布机构") or "-")}</td></tr>'
            for r in rk_list[:12]
        )
        extra_cards.append(
            f'<div class="card"><div class="panel-title">权威企业上榜记录（共 {len(rk_list)} 条，展示前 {min(12, len(rk_list))} 条）</div>'
            '<table class="data-tbl"><thead><tr><th>榜单名称</th><th>年份</th><th>排名</th><th>发布机构</th></tr></thead>'
            f'<tbody>{rk_trs}</tbody></table></div>'
        )
    fin_list = model.get("financing") or []
    if fin_list:
        fin_trs = "".join(
            f'<tr><td>{_esc(r.get("融资日期") or "-")}</td>'
            f'<td><strong>{_esc(r.get("融资轮次") or "-")}</strong></td>'
            f'<td>{_esc(r.get("融资金额") or "-")}</td>'
            f'<td>{_esc(r.get("投资方") or "-")}</td></tr>'
            for r in fin_list[:12]
        )
        extra_cards.append(
            f'<div class="card"><div class="panel-title">历史融资记录（共 {len(fin_list)} 轮）</div>'
            '<table class="data-tbl"><thead><tr><th>融资日期</th><th>融资轮次</th><th>融资金额</th><th>投资方</th></tr></thead>'
            f'<tbody>{fin_trs}</tbody></table></div>'
        )
    risk_table = ""
    if r_dims:
        rd_trs = "".join(
            f'<tr><td><strong>{_esc(r.get("风险维度") or "-")}</strong></td>'
            f'<td>{_esc(r.get("记录数", "-"))}</td>'
            f'<td>{_esc(r.get("当前存续/近12月", "-"))}</td>'
            f'<td>{_esc(r.get("历史/12月前", "-"))}</td>'
            f'<td>{_esc(r.get("最新日期") or "-")}</td></tr>'
            for r in r_dims
        )
        risk_table = (
            '<div class="card"><h3 class="panel-title">司法与行政记录</h3>'
            '<p class="check-note">累计披露数与现有明细的统计范围可能不同。近12个月及历史列沿用明细中的时间口径。</p>'
            '<table class="data-tbl"><thead><tr><th>记录类别</th><th>累计披露数</th><th>当前存续或近12个月</th><th>历史或12个月前</th><th>最新日期</th></tr></thead>'
            f'<tbody>{rd_trs}</tbody></table></div>'
        )
    extra_cards_html = f'<div class="two-col">{"".join(extra_cards)}</div>' if extra_cards else ""

    hear_rows = "".join(
        f'<tr><td>{_esc(h.get("案号"))}</td><td>{_esc(h.get("案由"))}</td><td>{_esc(h.get("法院"))}</td><td>{_esc(h.get("相关主体"))}</td><td>{_esc(h.get("开庭/发布日期"))}</td></tr>'
        for h in model.get("hearings") or []
    ) or '<tr><td colspan="5" style="color:#64748b;">当前未返回开庭公告明细。</td></tr>'

    verdict = model.get("verdict") or {}
    risk_first = bool(verdict.get("blockers"))
    presentation = "risk" if risk_first else "profile"
    page_title = "司法风险核查" if risk_first else "企业经营画像"
    if risk_first:
        risk_counts = {row.get("风险维度"): row.get("记录数") for row in r_dims}
        highlights = [
            (label, risk_counts[label], "累计披露（条）")
            for label in ("失信被执行人", "限制高消费", "破产重整", "被执行人")
            if risk_counts.get(label) not in (None, "", "-", "0", 0)
        ][:3]
        opening = "先核对失信、限高等司法记录，区分累计披露、近期明细与历史记录。"
    else:
        counts = {metric.get("label"): metric.get("value") for metric in model.get("metrics") or []}
        current_jobs = next(
            (entry.get("value") for entry in model.get("recruitment_kv") or [] if entry.get("label") == "当前在招"),
            None,
        )
        counts["在招岗位"] = counts.get("在招岗位", counts.get("在招岗位数", current_jobs))
        candidates = (("专利数量", "件"), ("中标记录", "条"), ("在招岗位", "个"), ("商标数量", "件"))
        highlights = [
            (label, counts[label], f"公开统计（{unit}）")
            for label, unit in candidates
            if counts.get(label) not in (None, "", "-")
        ][:3]
        opening = "从工商登记、专利和公开中标记录了解经营情况，并核对近期司法动态。"
    highlight_html = "".join(
        f'<div><dt>{_esc(label)}<small>{_esc(scope)}</small></dt><dd>{_esc(value)}</dd></div>'
        for label, value, scope in highlights
    )
    risk_section = (
        '<section id="profile-risk"><h2 class="section-title">司法风险核查</h2>'
        f'{risk_table}<div class="card"><h3 class="panel-title">开庭公告样本</h3>'
        '<table class="data-tbl"><thead><tr><th>案号</th><th>案由</th><th>法院</th><th>相关主体</th><th>日期</th></tr></thead>'
        f'<tbody>{hear_rows}</tbody></table></div></section>'
    )
    overview_links = (
        '<a href="#profile-risk">司法记录</a><a href="#profile-operation">经营资料</a>'
        if risk_first else
        '<a href="#profile-operation">经营资料</a><a href="#profile-risk">司法记录</a>'
    )
    report_date = str(ds.get("generated_at") or "").split("T", 1)[0]
    report_meta = " · ".join(part for part in (f"数据整理于 {report_date}" if report_date else "", "示例数据" if dry_run else "") if part)
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · {page_title}</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(220px,1fr);gap:24px 40px;
  max-width:1280px;margin:0 auto;padding:30px 28px 22px;border-bottom:1px solid var(--border);}}
body[data-presentation="risk"]{{--navy:#733c2b;--accent:#8b4230;--border:#e5d7d1;--bg:#f8f5f1;}}
body[data-presentation="profile"]{{--navy:#174941;--accent:#18564d;--border:#d6e1dc;--bg:#f4f7f4;}}
body.theme-dark[data-presentation]{{--navy:#b8d3ca;--accent:#83d8c5;--border:#43594f;--bg:#111a1a;}}
body[data-presentation="risk"] .topbar{{background:var(--card);border-top:5px solid var(--accent);}}
.topbar h1{{margin:3px 0 10px;font:700 clamp(25px,4vw,43px)/1.26 'Songti SC','SimSun',serif;overflow-wrap:anywhere;letter-spacing:-.02em;}}
.topbar .report-kind{{font-size:13px;font-weight:700;letter-spacing:.1em;color:var(--accent);margin:0;}}
.topbar .sub{{margin:0;color:var(--muted);font-size:14px;max-width:36em;}}
.topbar .sample{{margin:.55em 0 0;font-size:13px;color:var(--muted);}}
.first-facts{{margin:0;align-self:center;display:grid;gap:6px;font-variant-numeric:tabular-nums;}}
.first-facts div{{display:flex;align-items:baseline;justify-content:space-between;gap:12px;border-bottom:1px solid var(--border);padding:6px 0;}}
.first-facts dt{{font-size:14px;font-weight:650;}}.first-facts small{{display:block;color:var(--muted);font-weight:400;}}
.first-facts dd{{margin:0;color:var(--navy);font-size:26px;font-weight:700;}}
body[data-presentation="risk"] .first-facts{{align-self:center;grid-template-columns:repeat(auto-fit,minmax(85px,1fr));gap:12px;}}
body[data-presentation="risk"] .first-facts div{{flex-direction:column-reverse;gap:0;justify-content:flex-end;border-bottom:0;border-top:1px solid var(--border);}}
.report-links,.actions{{display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;}}
.report-links a{{color:var(--accent);text-underline-offset:3px;font-size:13px;font-weight:650;}}
.actions{{justify-content:flex-end;}}
.btn{{border:1px solid var(--border);background:var(--card);color:var(--ink);padding:6px 12px;border-radius:3px;cursor:pointer;font-size:12px;}}
.btn:focus-visible,a:focus-visible{{outline:2px solid var(--accent);outline-offset:3px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:22px 28px 40px;display:flex;flex-direction:column;gap:22px;}}
section[id]{{scroll-margin-top:75px;}}
.section-title{{color:var(--navy);font-size:19px;margin:0 0 .6em;}}
#profile-risk>.card+.card{{margin-top:12px;}}
body[data-presentation] #v2-data-insights{{width:100%;margin:0;max-width:none;padding:15px;
  background:var(--card);border:0;border-top:2px solid var(--accent);border-radius:0;box-shadow:none;}}
body[data-presentation] #v2-data-insights .v2-ins-title{{color:var(--navy);}}
body[data-presentation] #v2-data-insights .v2-ins-item{{border-radius:0;}}
body[data-presentation] .v2-quicknav{{box-shadow:none;background:var(--card);}}
body[data-presentation] .v2-qlink{{color:var(--ink);border-color:var(--border);border-radius:3px;}}
@media(max-width:700px){{body[data-presentation] .v2-quicknav{{position:static;}}}}
.notice,.hygiene-bar{{color:var(--muted);border-left:2px solid var(--accent);padding:4px 12px;font-size:13px;}}
.badge{{font-size:12px;font-weight:650;color:var(--ink);}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:18px;}}
.kpi{{border-top:1px solid var(--border);padding-top:9px;}}
.kl{{font-size:13px;color:var(--muted);}}.kv{{font-size:20px;font-weight:700;color:var(--navy);margin:3px 0;}}.kh{{font-size:12px;color:var(--muted);}}
.chart-grid,.two-col{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:18px;}}
.chart-card,.card{{min-width:0;background:var(--card);border-top:1px solid var(--border);padding:15px;}}
.card{{overflow-x:auto;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:15px;margin:0 0 10px;}}
.chart-canvas{{width:100%;height:280px;}}
.kv-tbl,.data-tbl{{width:100%;border-collapse:collapse;font-size:13px;}}
.kv-tbl th{{width:140px;text-align:left;color:var(--muted);}}
.kv-tbl th,.kv-tbl td,.data-tbl th,.data-tbl td{{padding:7px 8px;border-bottom:1px solid var(--border);overflow-wrap:anywhere;vertical-align:top;}}
.data-tbl th{{color:var(--navy);background:var(--bg);text-align:left;}}
.ins-card{{border-top:1px solid var(--border);padding:9px 0;margin-bottom:8px;}}
.ev{{font-size:13px;color:var(--navy);margin-top:4px;}}.interp,.check-note,.empty{{font-size:13px;color:var(--muted);}}
.check-note{{margin:0 0 5px;}}.check-caution{{color:var(--accent);}}
@media(max-width:700px){{
  .topbar{{grid-template-columns:minmax(0,1fr);padding:22px 16px;gap:15px;}}
  .wrap{{padding:16px 12px 28px;gap:16px;}}.actions{{justify-content:flex-start;}}.kv-tbl th{{width:auto;}}
  section[id]{{scroll-margin-top:12px;}}
}}
@media print{{
  .actions,.report-links{{display:none !important;}}
  .topbar,.wrap{{max-width:none;padding:0;}}.topbar{{break-inside:avoid;margin-bottom:7mm;}}
  .card{{overflow:visible;}}.section-title{{break-after:avoid;}}.data-tbl th{{white-space:normal;}}
}}
</style>
</head>
<body data-presentation="{presentation}">
<header class="topbar" id="profile-overview">
  <div>
    <p class="report-kind">{page_title}</p>
    <h1>{_esc(model.get('subject_name'))}</h1>
    <p class="sub">{opening}</p>
    {f'<p class="sample">{_esc(report_meta)}</p>' if report_meta else ''}
  </div>
  {f'<dl class="first-facts" aria-label="摘要统计">{highlight_html}</dl>' if highlight_html else ''}
  <nav aria-label="报告章节" class="report-links">{overview_links}<a href="#profile-charts">统计图表</a></nav>
  <div class="actions">
    <button class="btn" type="button" onclick="document.body.classList.toggle('theme-dark')">切换深浅主题</button>
    <button class="btn" type="button" onclick="window.print()">打印或另存 PDF</button>
  </div>
</header>
<div class="wrap">
  {risk_section if risk_first else ''}
  {disc_html}
  {hygiene_bar}
  <section id="profile-operation">
    <h2 class="section-title">工商与经营资料</h2>
    <div class="two-col">
      <div class="card"><div class="panel-title">工商登记</div>{_kv_table_html(model.get('base_kv') or [])}</div>
      <div class="card"><div class="panel-title">经营规模与资本运作</div>{_kv_table_html(model.get('operation_kv') or [])}</div>
      <div class="card"><div class="panel-title">专利与商标公开统计</div>{_kv_table_html(model.get('innovation_kv') or [])}</div>
      <div class="card"><div class="panel-title">招投标、报道与招聘统计</div>{_kv_table_html((model.get('bidding_kv') or []) + (model.get('news_kv') or []) + (model.get('recruitment_kv') or []))}</div>
    </div>
  </section>
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {risk_section if not risk_first else ''}
  {l3_html}
  {l4_html}
  {extra_cards_html}
  <div class="card"><div class="panel-title">已核对的事实</div>{ins_html}</div>
</div>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function')return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var c=frame.querySelector('.chart-canvas');if(!c)return;
    try{{
      var opt=handaasChartOption(JSON.parse(c.getAttribute('data-spec')||'null'));
      if(!opt)return;
      var ch=echarts.init(c);ch.setOption(opt);
      frame.setAttribute('data-chart-state','ready');
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    if 'class="chart-canvas"' in html_doc:
        return embed_static_charts(html_doc, vendor_path)
    return html_doc


def write_full_cockpit_html(payload: Mapping[str, Any], output_path: str | pathlib.Path) -> pathlib.Path:
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_full_cockpit_html(payload), encoding="utf-8")
    return out
