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
        forensics.get("deep_probe_enabled")
        if isinstance(forensics, Mapping) and "deep_probe_enabled" in forensics
        else en.get("deep_probe_enabled", True)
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
                "各维度公开记录数量事实对比（非综合评分）",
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
            _chart_block("独立司法与风险事件计数", "bar", {"type": "bar", "orient": "h", "names": names, "values": vals})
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
            _chart_block("公开舆情情感结构分布（负面单列不抵消）", "pie", {"type": "pie", "donut": True, "data": sent_items})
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
    charts_html = f'<div class="chart-grid">{"".join(charts)}</div>'

    kpi_cards = list((model.get("metrics") or [])[:8])
    if deep_on:
        fk = forensics.get("summary_kpis") or {}
        kpi_cards.append({
            "label": "集团子公司穿透",
            "value": f"{fk.get('probed_affiliates', 0)} 家",
            "hint": f"传导警示 {fk.get('contagion_alerts', 0)} 家 / 招采协同 {fk.get('synergy_active', 0)} 家",
        })
    kpi_html = "".join(
        f'<div class="kpi"><div class="kl">{_esc(m.get("label"))}</div>'
        f'<div class="kv">{_esc(m.get("value"))}</div>'
        f'<div class="kh">{_esc(m.get("hint", ""))}</div></div>'
        for m in kpi_cards
    )
    disc_html = '<div class="notice">' + "".join(f'<div>• {_esc(d)}</div>' for d in model.get("disclosures") or []) + "</div>"
    hygiene_bar = f'<div class="hygiene-bar"><strong>十域数据核查与完整性审计：</strong>{_esc(hygiene_text)}</div>' if hygiene_text else ""

    # 10-Domain Cross-Consistency Health Check
    chk_trs = "".join(
        f'<tr><td><strong>{_esc(c["check_pair"])}</strong></td>'
        f'<td>{_esc(c["evidence"])}</td>'
        f'<td><span class="badge">{_esc(c["status"])}</span></td></tr>'
        for c in (forensics.get("consistency_checks") or [])
    )
    alert_items = "".join(f'<div style="color:#92400e;font-size:12.5px;margin-top:4px;">⚠️ {_esc(a)}</div>' for a in (forensics.get("watch_alerts") or []))
    hl_items = "".join(f'<div style="color:#065f46;font-size:12.5px;margin-top:4px;">✓ {_esc(h)}</div>' for h in (forensics.get("key_highlights") or []))
    l3_html = (
        '<div class="card">'
        '<div class="panel-title">十域交叉一致性体检与重点关注警报</div>'
        f'{hl_items}{alert_items}'
        '<table class="data-tbl" style="margin-top:10px;"><thead><tr><th>交叉体检维度</th><th>客观比对事实</th><th>健康度判定</th></tr></thead>'
        f'<tbody>{chk_trs}</tbody></table></div>'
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
        ) or f'<tr><td colspan="6" style="color:#64748b;">{"已穿透 " + str(probed_n) + " 家关联主体，暂未检出司法传导或招采记录。" if probed_n else "当前目标主体暂无可穿透的企业类对外投资或机构股东。"}</td></tr>'
        l4_html = (
            '<div class="card">'
            f'<div class="panel-title">集团子公司风险传导与招采协同穿透（已穿透 {probed_n} 家 ｜ 传导警示 {int(gp.get("contagion_alerts") or 0)} 家 ｜ 商业协同 {int(gp.get("synergy_active") or 0)} 家）</div>'
            '<table class="data-tbl"><thead><tr><th>关联主体</th><th>关系/比例</th><th>风险分</th><th>传导判定</th><th>司法暴露</th><th>招采协同</th></tr></thead>'
            f'<tbody>{aff_trs}</tbody></table></div>'
        )
    ins_html = "".join(
        f'<div class="ins-card"><strong>{_esc(i.get("feature"))}</strong><div class="ev">{_esc(i.get("evidence"))}</div><div class="interp">{_esc(i.get("interpretation"))}</div></div>'
        for i in model.get("insights") or []
    ) or '<div class="empty">当前未产生交叉洞察。</div>'

    hear_rows = "".join(
        f'<tr><td>{_esc(h.get("案号"))}</td><td>{_esc(h.get("案由"))}</td><td>{_esc(h.get("法院"))}</td><td>{_esc(h.get("开庭/发布日期"))}</td></tr>'
        for h in model.get("hearings") or []
    ) or '<tr><td colspan="4" style="color:#64748b;">当前未返回开庭公告明细。</td></tr>'

    verdict = model.get("verdict") or {}
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(model.get('subject_name'))} · 企业全维度画像看板</title>
<style>
:root{{--bg:#f4f7fb;--card:#fff;--ink:#0f172a;--muted:#475569;--navy:#0b3768;--accent:#0284c7;--border:#dbe3ef;--amber-bg:#fef3c7;--amber-fg:#92400e;--badge:#e8f1fa;--badge-fg:#0b3768;}}
body.theme-dark{{--bg:#0b1220;--card:#111a2e;--ink:#e2e8f0;--muted:#94a3b8;--navy:#1e3a5f;--accent:#38bdf8;--border:#24324d;--amber-bg:#3b2d12;--amber-fg:#fcd34d;--badge:#1b2c48;--badge-fg:#93c5fd;}}
*{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.55;}}
.topbar{{background:var(--navy);color:#fff;padding:18px 28px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;}}
.topbar h1{{margin:0;font-size:20px;}}.topbar .sub{{font-size:12px;opacity:.85;margin-top:4px;}}
.actions{{display:flex;gap:8px;}}.btn{{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.wrap{{max-width:1280px;margin:0 auto;padding:20px;display:flex;flex-direction:column;gap:16px;}}
.notice{{background:var(--amber-bg);color:var(--amber-fg);border-left:4px solid #d97706;padding:10px 14px;border-radius:8px;font-size:12.5px;}}
.hygiene-bar{{background:#ecfdf5;color:#065f46;border-left:4px solid #10b981;padding:9px 14px;border-radius:8px;font-size:12.5px;}}
body.theme-dark .hygiene-bar{{background:#0d2f24;color:#6ee7b7;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11.5px;font-weight:600;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.kl{{font-size:12px;color:var(--muted);}}.kv{{font-size:21px;font-weight:700;color:var(--navy);margin:4px 0;}}body.theme-dark .kv{{color:var(--accent);}}.kh{{font-size:11.5px;color:var(--muted);}}
.chart-grid,.two-col{{display:grid;grid-template-columns:repeat(auto-fit,minmax(390px,1fr));gap:16px;}}
.chart-card,.card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:15px;}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:10px;border-bottom:2px solid var(--border);padding-bottom:6px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-canvas{{width:100%;height:280px;}}
.kv-tbl,.data-tbl{{width:100%;border-collapse:collapse;font-size:13px;}}
.kv-tbl th{{width:140px;text-align:left;padding:6px 8px;color:var(--muted);border-bottom:1px solid var(--border);}}
.kv-tbl td{{padding:6px 8px;border-bottom:1px solid var(--border);}}
.data-tbl th{{background:var(--navy);color:#fff;padding:8px 10px;text-align:left;}}.data-tbl td{{padding:8px 10px;border-bottom:1px solid var(--border);}}
.ins-card{{border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin-bottom:8px;}}
.ev{{font-size:12.5px;color:var(--navy);margin-top:4px;}}body.theme-dark .ev{{color:var(--accent);}}.interp{{font-size:12.5px;color:var(--muted);margin-top:3px;}}
.empty{{color:var(--muted);font-size:13px;}}
@media print{{.actions{{display:none !important;}}}}
</style>
</head>
<body>
<div class="topbar">
  <div>
    <h1>{_esc(model.get('subject_name'))} · 企业全维度画像看板</h1>
    <div class="sub">裁决口径：{_esc(verdict.get('level'))} | 建议：{_esc(verdict.get('recommendation'))} | 章节覆盖率：{_esc(model.get('coverage_pct'))}% | 离线自包含</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn" onclick="window.print()">打印/导出 PDF</button>
  </div>
</div>
<div class="wrap">
  {disc_html}
  {hygiene_bar}
  <div class="kpi-grid">{kpi_html}</div>
  {charts_html}
  {l3_html}
  {l4_html}
  <div class="two-col">
    <div class="card"><div class="panel-title">工商登记基线</div>{_kv_table_html(model.get('base_kv') or [])}</div>
    <div class="card"><div class="panel-title">经营规模与资本运作</div>{_kv_table_html(model.get('operation_kv') or [])}</div>
    <div class="card"><div class="panel-title">专利与商标公开统计</div>{_kv_table_html(model.get('innovation_kv') or [])}</div>
    <div class="card"><div class="panel-title">招投标、舆情与招聘统计</div>{_kv_table_html((model.get('bidding_kv') or []) + (model.get('news_kv') or []) + (model.get('recruitment_kv') or []))}</div>
  </div>
  <div class="card"><div class="panel-title">跨维度交叉洞察（事实绑定）</div>{ins_html}</div>
  <div class="card"><div class="panel-title">司法风险 · 开庭公告样本</div><table class="data-tbl"><thead><tr><th>案号</th><th>案由</th><th>法院</th><th>日期</th></tr></thead><tbody>{hear_rows}</tbody></table></div>
</div>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function')return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var c=frame.querySelector('.chart-canvas');if(!c)return;
    try{{
      var opt=handaasChartOption(JSON.parse(c.getAttribute('data-spec')||'null'));
      if(!opt)return;c.style.display='block';
      var ch=echarts.init(c);ch.setOption(opt);
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-static');if(st)st.style.display='none';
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
