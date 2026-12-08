#!/usr/bin/env python3
"""9/10-slide 16:9 PowerPoint Enterprise 360 Panorama Deck generator with 2x Retina charts for full-profile-skill."""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
import struct
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from deliver_full_cockpit import render_full_cockpit_html
from full_profile_model import build_full_profile_model
from fullprof_forensics import build_fullprof_forensics

NAVY = RGBColor(0x0B, 0x25, 0x45)
SKY = RGBColor(0x02, 0x84, 0xC7)
SLATE = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
BG_LIGHT = RGBColor(0xF8, 0xFA, 0xFC)
CARD_BG = RGBColor(0xFF, 0xFF, 0xFF)
BORDER_CLR = RGBColor(0xCB, 0xD5, 0xE1)
ZEBRA = RGBColor(0xF1, 0xF5, 0xF9)
AMBER_BG = RGBColor(0xFF, 0xFB, 0xEB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

_CHART_SVG_RE = re.compile(
    r'<div class="panel-title">(?P<title>.*?)</div>\s*'
    r'<div class="chart-frame"[^>]*>\s*'
    r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>',
    re.S,
)
_FALLBACK_SVG_RE = re.compile(r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>', re.S)


def _clip(val: Any, limit: int = 80) -> str:
    s = str(val if val is not None else "-").strip()
    if len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _extract_static_svgs(html_text: str) -> List[Tuple[str, str, str, int]]:
    """Extract (key, title, svg_str, css_width_px) from pre-rendered HTML static charts."""
    results: List[Tuple[str, str, str, int]] = []
    seen_svgs: set[int] = set()
    for idx, m in enumerate(_CHART_SVG_RE.finditer(html_text or "")):
        title = _html.unescape(re.sub(r"<[^>]+>", "", m.group("title")).strip())
        svg = m.group("svg")
        width_px = 520 if 'width="360"' in svg[:220] else 984
        results.append((f"chart_{idx}", title, svg, width_px))
        seen_svgs.add(hash(svg[:200]))
    if not results:
        for idx, m in enumerate(_FALLBACK_SVG_RE.finditer(html_text or "")):
            svg = m.group("svg")
            if hash(svg[:200]) in seen_svgs:
                continue
            width_px = 520 if 'width="360"' in svg[:220] else 984
            results.append((f"chart_{idx}", f"核心数据图表 {idx + 1}", svg, width_px))
    return results


def _rasterize_svgs_to_png_bytes(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    """Batch-render (key, svg_str, css_width_px) into 2x retina PNG bytes in ONE Playwright page."""
    if not items:
        return {}
    blocks: List[str] = []
    for idx, (key, svg, width_px) in enumerate(items):
        wrap_style = (
            f"display:inline-block;background:#ffffff;padding:8px 10px;width:{int(width_px)}px;box-sizing:border-box;"
        )
        blocks.append(
            f'<div class="svg-wrap" id="svg_{idx}" data-key="{_html.escape(key, quote=True)}" style="{wrap_style}">'
            f'{svg}</div>'
        )
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#ffffff;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;}"
        ".svg-wrap{margin-bottom:16px;}"
        ".svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise RuntimeError(f"PPTX 图表栅格化需要 Playwright + Chromium：{exc}") from exc

    png_map: Dict[str, bytes] = {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(viewport={"width": 1120, "height": 1800}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            for idx, (key, _, _) in enumerate(items):
                png_bytes = page.locator(f"#svg_{idx}").screenshot(type="png")
                if not png_bytes:
                    raise RuntimeError(f"图表 {key} 栅格化返回空图片")
                png_map[key] = png_bytes
        finally:
            browser.close()
    return png_map


def _png_size(png_bytes: bytes) -> Tuple[int, int]:
    """Read (width, height) from PNG IHDR chunk without extra imaging dependencies."""
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", png_bytes[16:24])
        if w > 0 and h > 0:
            return w, h
    return 984, 300


def _add_chart_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    png_bytes: bytes,
) -> None:
    """Draw a clean card frame and embed a 2x Retina chart PNG preserving aspect ratio with zero overlap."""
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    card.fill.solid()
    card.fill.fore_color.rgb = CARD_BG
    card.line.color.rgb = BORDER_CLR
    card.line.width = Pt(1)

    title_tb = slide.shapes.add_textbox(Inches(left + 0.16), Inches(top + 0.08), Inches(width - 0.32), Inches(0.32))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    ttf.margin_left = Inches(0)
    ttf.margin_top = Inches(0)
    ttf.margin_right = Inches(0)
    ttf.margin_bottom = Inches(0)
    tp = ttf.paragraphs[0]
    tp.text = _clip(title, 46)
    tp.font.name = "Microsoft YaHei"
    tp.font.size = Pt(11.5)
    tp.font.bold = True
    tp.font.color.rgb = NAVY

    inner_l = left + 0.14
    inner_t = top + 0.42
    inner_w = max(0.5, width - 0.28)
    inner_h = max(0.5, height - 0.52)

    px_w, px_h = _png_size(png_bytes)
    scale = min(inner_w / px_w, inner_h / px_h)
    draw_w = px_w * scale
    draw_h = px_h * scale
    draw_l = inner_l + (inner_w - draw_w) / 2.0
    draw_t = inner_t + (inner_h - draw_h) / 2.0

    slide.shapes.add_picture(
        io.BytesIO(png_bytes),
        Inches(draw_l),
        Inches(draw_t),
        width=Inches(draw_w),
        height=Inches(draw_h),
    )


def _add_header(slide, title: str, subtitle: str, slide_num: int, total_slides: int = 9) -> None:
    bg = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = BG_LIGHT
    bg.line.fill.background()

    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.95))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.55), Inches(0.14), Inches(11.4), Inches(0.42))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = _clip(title, 48)
    p.font.name = "Microsoft YaHei"
    p.font.size = Pt(20)
    p.font.bold = True
    p.font.color.rgb = WHITE

    sub_tb = slide.shapes.add_textbox(Inches(0.55), Inches(0.56), Inches(11.4), Inches(0.28))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sp = stf.paragraphs[0]
    sp.text = _clip(subtitle, 96)
    sp.font.name = "Microsoft YaHei"
    sp.font.size = Pt(11)
    sp.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)

    num_tb = slide.shapes.add_textbox(Inches(12.2), Inches(7.12), Inches(0.7), Inches(0.28))
    ntf = num_tb.text_frame
    np = ntf.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = f"{slide_num} / {total_slides}"
    np.font.size = Pt(9)
    np.font.color.rgb = MUTED


def _add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str,
    lines: List[str],
    *,
    fill_color: RGBColor = CARD_BG,
    max_lines: int = 7,
    font_pt: float = 10.5,
) -> None:
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.color.rgb = BORDER_CLR
    shape.line.width = Pt(1)

    tf = shape.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.16)
    tf.margin_right = Inches(0.16)
    tf.margin_top = Inches(0.10)
    tf.margin_bottom = Inches(0.08)

    p0 = tf.paragraphs[0]
    p0.text = _clip(title, 38)
    p0.font.name = "Microsoft YaHei"
    p0.font.size = Pt(12.5)
    p0.font.bold = True
    p0.font.color.rgb = NAVY

    for item in lines[:max_lines]:
        p = tf.add_paragraph()
        p.text = "• " + _clip(item, 100)
        p.font.name = "Microsoft YaHei"
        p.font.size = Pt(font_pt)
        p.font.color.rgb = SLATE
        p.space_before = Pt(3.5)


def _add_table(slide, left: float, top: float, width: float, headers: List[str], rows: List[List[str]], row_h: float = 0.4) -> None:
    if not rows:
        rows = [["当前维度未返回可展示明细"] + ["-"] * (len(headers) - 1)]
    n_rows = len(rows) + 1
    n_cols = len(headers)
    shape = slide.shapes.add_table(n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(row_h * n_rows))
    table = shape.table
    col_w = width / max(1, n_cols)
    for idx in range(n_cols):
        table.columns[idx].width = Inches(col_w)

    for c_i, h in enumerate(headers):
        cell = table.cell(0, c_i)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        tf = cell.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = _clip(h, 24)
        p.font.name = "Microsoft YaHei"
        p.font.size = Pt(9.5)
        p.font.bold = True
        p.font.color.rgb = WHITE
        p.alignment = PP_ALIGN.CENTER

    for r_i, r_vals in enumerate(rows, start=1):
        bg = ZEBRA if r_i % 2 == 0 else CARD_BG
        for c_i in range(n_cols):
            val = r_vals[c_i] if c_i < len(r_vals) else "-"
            cell = table.cell(r_i, c_i)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = _clip(val, 36)
            p.font.name = "Microsoft YaHei"
            p.font.size = Pt(9)
            p.font.color.rgb = SLATE
            p.alignment = PP_ALIGN.LEFT if c_i == 0 else PP_ALIGN.CENTER


def _pick_chart(
    charts: List[Tuple[str, str, bytes]],
    used: set[str],
    keywords: Sequence[str],
    *,
    allow_fallback: bool = True,
) -> Optional[Tuple[str, str, bytes]]:
    for key, title, data in charts:
        if key in used:
            continue
        if any(kw in title for kw in keywords):
            used.add(key)
            return key, title, data
    if allow_fallback:
        for key, title, data in charts:
            if key not in used:
                used.add(key)
                return key, title, data
    return None


def build_full_deck(
    payload: Mapping[str, Any],
    output_path: str | pathlib.Path,
    *,
    html_text: Optional[str] = None,
) -> pathlib.Path:
    """Build 9/10-slide 16:9 Executive Enterprise Panorama Deck (.pptx) with embedded 2x Retina charts."""
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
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
    total_slides = 10 if deep_on else 9

    # Extract pre-rendered static SVGs from HTML dashboard and batch-rasterize in ONE Playwright call (2x Retina)
    src_html = html_text if (isinstance(html_text, str) and "<svg" in html_text) else render_full_cockpit_html(payload)
    svg_entries = _extract_static_svgs(src_html)
    png_map = _rasterize_svgs_to_png_bytes([(k, svg, w) for k, _, svg, w in svg_entries])
    charts: List[Tuple[str, str, bytes]] = [
        (k, title, png_map[k]) for k, title, _, _ in svg_entries if k in png_map
    ]
    used_charts: set[str] = set()

    subject_name = str(model.get("subject_name") or "目标企业")
    verdict = model.get("verdict") or {}
    status_tag = "样例演练" if model.get("dry_run") else "实时多域采集"

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    cov_bg = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
    cov_bg.fill.solid()
    cov_bg.fill.fore_color.rgb = NAVY
    cov_bg.line.fill.background()
    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(1.7), Inches(0.14), Inches(3.4))
    accent.fill.solid()
    accent.fill.fore_color.rgb = SKY
    accent.line.fill.background()

    title_tb = s1.shapes.add_textbox(Inches(1.2), Inches(1.8), Inches(11.0), Inches(1.6))
    ttf = title_tb.text_frame
    ttf.word_wrap = True
    tp = ttf.paragraphs[0]
    tp.text = f"{_clip(subject_name, 30)}\n企业全维度客观画像汇报"
    tp.font.name = "Microsoft YaHei"
    tp.font.size = Pt(34)
    tp.font.bold = True
    tp.font.color.rgb = WHITE

    sub_tb = s1.shapes.add_textbox(Inches(1.2), Inches(3.85), Inches(10.8), Inches(1.5))
    stf = sub_tb.text_frame
    stf.word_wrap = True
    sp1 = stf.paragraphs[0]
    sp1.text = "涵盖 8 大数据源事实梳理：工商登记 / 风险司法 / 经营规模 / 专利商标 / 招投标 / 舆情 / 招聘"
    sp1.font.name = "Microsoft YaHei"
    sp1.font.size = Pt(15)
    sp1.font.color.rgb = RGBColor(0x93, 0xC5, 0xFD)
    sp2 = stf.add_paragraph()
    sp2.text = f"生成时间：{str(model.get('generated_at', '-'))[:19]}  |  状态：{status_tag}  |  裁决口径：{_clip(verdict.get('level'), 30)}"
    sp2.font.name = "Microsoft YaHei"
    sp2.font.size = Pt(11.5)
    sp2.font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)
    sp2.space_before = Pt(12)

    # Slide 2: Verdict & Boundaries
    s2 = prs.slides.add_slide(blank)
    _add_header(s2, "主体确认结论、首步质检与证据边界", "严格区分可核验工商身份与公开数据缺口，不生成无同行分母的主观评分", 2, total_slides)
    disc_lines = ([f"首步质检：{hygiene_text}"] if hygiene_text else []) + list(model.get("disclosures") or ["-"])
    _add_card(
        s2, 0.55, 1.25, 12.23, 1.85, "主体核验与画像裁决边界",
        disc_lines,
        fill_color=AMBER_BG,
        max_lines=4,
        font_pt=10.0,
    )
    metric_lines = [f"{m.get('label')}: {m.get('value')}（{m.get('hint', '-')}）" for m in (model.get("metrics") or [])[:6]]
    _add_card(s2, 0.55, 3.35, 6.0, 3.55, "核心客观事实指标", metric_lines or ["当前未返回非空核心指标。"])
    concern_lines = (
        [f"阻断线索：{b}" for b in (verdict.get("blockers") or [])]
        + [f"跨域预警：{a}" for a in (forensics.get("watch_alerts") or [])[:3]]
        + [f"关注事项：{c}" for c in (verdict.get("key_concerns") or [])]
    )
    _add_card(s2, 6.78, 3.35, 6.0, 3.55, "关键风险提示与跨域警报", concern_lines or ["未发现前置阻断条目，仍需逐项人工核验明细正文。"])

    # Slide 3: Base Registration & Ownership
    s3 = prs.slides.add_slide(blank)
    _add_header(s3, "工商登记基线与股东 / 投资结构", "工商名称与统一社会信用代码是所有外部记录归属的唯一准入锚点", 3, total_slides)
    base_rows = [[kv["label"], kv["value"]] for kv in (model.get("base_kv") or [])[:10]]
    _add_table(s3, 0.55, 1.2, 6.0, ["工商登记字段", "披露值"], base_rows, row_h=0.45)
    sh_rows = [
        [str(r.get("股东名称") or r.get("name") or "-"), str(r.get("持股比例") or r.get("ratio") or "-"), str(r.get("认缴出资") or r.get("amount") or "-")]
        for r in (model.get("shareholders") or [])[:8]
    ]
    _add_table(s3, 6.78, 1.2, 6.0, ["股东/投资方", "持股比例", "出资额"], sh_rows, row_h=0.45)

    # Slide 4: Objective Factual Counts Chart (2x Retina Chart #1)
    s4 = prs.slides.add_slide(blank)
    _add_header(s4, "各维度公开记录数量事实对比", "仅统计接口真实返回的记录条数（不可等价为强弱排名或综合评分）", 4, total_slides)
    ch1 = _pick_chart(charts, used_charts, ("公开记录数量", "覆盖度"))
    if ch1:
        _add_chart_card(s4, 0.55, 1.15, 12.23, 3.95, ch1[1], ch1[2])
    else:
        _add_card(s4, 0.55, 1.15, 12.23, 3.95, "当前无可用记录计数图表", ["主体未确认或各维度未返回数值计数，图表位置留空披露。"])
    _add_card(
        s4, 0.55, 5.25, 12.23, 1.70, "计数解读口径说明",
        [
            "对外投资、专利、商标、招投标与开庭记录量纲各异，不可加权合成为单一得分。",
            "司法暴露数量采用独立计数器分别呈现，严禁相加以防跨口径重复计数。",
            "完整细节字段请查阅同目录 Excel《企业全维度画像核查台账》。",
        ],
        fill_color=AMBER_BG,
        max_lines=3,
        font_pt=10.0,
    )

    # Slide 5: Operation & Recruitment Scale
    s5 = prs.slides.add_slide(blank)
    _add_header(s5, "经营体量、资本运作与公开招聘画像", "人员与营业额区间属于公开汇总口径，招聘数据仅作当前/近期窗口事实展示", 5, total_slides)
    op_rows = [[kv["label"], kv["value"]] for kv in (model.get("operation_kv") or [])[:10]]
    _add_table(s5, 0.55, 1.25, 5.95, ["经营/资本维度", "披露值"], op_rows, row_h=0.48)
    rec_rows = [[kv["label"], kv["value"]] for kv in (model.get("recruitment_kv") or [])[:10]]
    _add_table(s5, 6.75, 1.25, 6.03, ["招聘公开维度", "披露值"], rec_rows, row_h=0.48)

    # Slide 6: Innovation & Bidding
    s6 = prs.slides.add_slide(blank)
    _add_header(s6, "专利商标知识产权与招投标参与概况", "创新指标未核验质量与有效期前不做技术壁垒结论；标讯数不等同履约中标总额", 6, total_slides)
    inn_rows = [[kv["label"], kv["value"]] for kv in (model.get("innovation_kv") or [])[:10]]
    _add_table(s6, 0.55, 1.25, 5.95, ["知产统计维度", "披露值"], inn_rows, row_h=0.48)
    bid_rows = [[kv["label"], kv["value"]] for kv in (model.get("bidding_kv") or [])[:10]]
    _add_table(s6, 6.75, 1.25, 6.03, ["招投标统计维度", "披露值"], bid_rows, row_h=0.48)

    # Slide 7: Risk & Judicial Exposure (2x Retina Chart #2 + Risk Table + Hearings Table)
    s7 = prs.slides.add_slide(blank)
    _add_header(s7, "企业风险与司法暴露独立统计", "即使存在上游风险等级字段，若与开庭/限高等司法暴露矛盾亦不作低风险背书", 7, total_slides)
    ch2 = _pick_chart(charts, used_charts, ("司法与风险", "覆盖概览", "覆盖度"))
    rdim_rows = [[str(r.get("风险维度") or "-"), str(r.get("记录数") or "-")] for r in (model.get("risk_dims") or [])[:6]]
    if ch2:
        _add_chart_card(s7, 0.55, 1.15, 8.15, 2.95, ch2[1], ch2[2])
        _add_table(s7, 8.90, 1.15, 3.88, ["独立风险维度", "记录数"], rdim_rows, row_h=0.38)
        hear_rows = [
            [str(h.get("案号") or "-"), str(h.get("案由") or "-"), str(h.get("法院") or "-"), str(h.get("开庭/发布日期") or "-")]
            for h in (model.get("hearings") or [])[:5]
        ]
        _add_table(s7, 0.55, 4.26, 12.23, ["案号", "案由", "法院", "日期"], hear_rows, row_h=0.42)
    else:
        _add_table(s7, 0.55, 1.25, 5.0, ["独立风险维度", "记录数"], rdim_rows, row_h=0.46)
        hear_rows = [
            [str(h.get("案号") or "-"), str(h.get("案由") or "-"), str(h.get("法院") or "-"), str(h.get("开庭/发布日期") or "-")]
            for h in (model.get("hearings") or [])[:8]
        ]
        _add_table(s7, 5.78, 1.25, 7.0, ["案号", "案由", "法院", "日期"], hear_rows, row_h=0.48)

    # Slide 8: News Sentiment & Cross-Consistency Health Check (2x Retina Chart #3)
    s8 = prs.slides.add_slide(blank)
    _add_header(s8, "舆情声誉与十域交叉一致性体检", "舆情负面原值单列，同步交叉检验扩张/风控/知产/标讯一致性", 8, total_slides)
    news_rows = [[kv["label"], kv["value"]] for kv in (model.get("news_kv") or [])[:5]]
    chk_lines = [f"【{c['status']}】{c['check_pair']}：{c['evidence']}" for c in (forensics.get("consistency_checks") or [])[:5]]
    ins_lines = chk_lines + [f"{i.get('feature', '-')}: {i.get('interpretation', '-')}" for i in (model.get("insights") or [])[:2]]
    ch3 = _pick_chart(charts, used_charts, ("舆情情感", "覆盖度"), allow_fallback=False)
    if ch3:
        _add_chart_card(s8, 0.55, 1.15, 8.20, 2.82, ch3[1], ch3[2])
        _add_table(s8, 8.95, 1.15, 3.83, ["舆情维度", "披露值"], news_rows, row_h=0.42)
        _add_card(
            s8, 0.55, 4.12, 12.23, 2.82, "跨维度一致性体检与核心洞察",
            ins_lines or ["当前未产出有效交叉洞察，请检查缺失数据源。"],
            max_lines=6,
            font_pt=9.5,
        )
    else:
        _add_table(s8, 0.55, 1.25, 4.4, ["舆情维度", "披露值"], news_rows, row_h=0.48)
        _add_card(s8, 5.2, 1.25, 7.58, 5.6, "跨维度一致性体检与核心洞察", ins_lines or ["当前未产出有效交叉洞察，请检查缺失数据源。"])

    # Slide 9 (Opt-in): Group Subsidiary Risk Contagion & Commercial Synergy (2x Retina Chart #4)
    if deep_on:
        s9_gp = prs.slides.add_slide(blank)
        gp = forensics.get("group_probe") or {}
        _add_header(
            s9_gp,
            "集团子公司风险传导与商业招采协同",
            f"集团风险与招投标深度穿透 {int(gp.get('probed_affiliates') or 0)} 家关联主体：传导关注 {int(gp.get('contagion_alerts') or 0)} 家、招采活跃 {int(gp.get('synergy_active') or 0)} 家",
            9,
            total_slides,
        )
        ch4 = _pick_chart(charts, used_charts, ("集团关联主体", "标讯分布"), allow_fallback=False)
        max_aff_rows = 5 if ch4 else 8
        aff_t = [
            [
                str(a.get("enterprise") or "-"),
                str(a.get("relation") or "-"),
                str(a.get("contagion_level") or "-"),
                str(a.get("risk_flags") or "-"),
                f"{a.get('bidding_total', 0)} ({a.get('synergy_tag', '-')})",
            ]
            for a in (gp.get("affiliate_rows") or [])[:max_aff_rows]
        ]
        if ch4:
            _add_table(s9_gp, 0.55, 1.15, 12.23, ["关联主体名称", "关系", "传导判定", "司法暴露明细", "招采协同"], aff_t, row_h=0.38)
            y_ch4 = min(3.85, 1.15 + (len(aff_t) + 1) * 0.38 + 0.22)
            _add_chart_card(s9_gp, 0.55, y_ch4, 12.23, max(2.85, 6.95 - y_ch4), ch4[1], ch4[2])
        else:
            _add_table(s9_gp, 0.55, 1.25, 12.23, ["关联主体名称", "关系", "传导判定", "司法暴露明细", "招采协同"], aff_t, row_h=0.52)

    # Final Slide: Verification & Action Plan
    s_last = prs.slides.add_slide(blank)
    _add_header(s_last, "交付物清单与下一步尽调核验建议", "配套交付多 Sheet Excel 底稿与全维度交互看板 HTML，支持管理层进一步深挖", total_slides, total_slides)
    sheet_desc = "7 个工作表（含集团子公司穿透）" if deep_on else "6 个工作表"
    _add_card(
        s_last, 0.55, 1.3, 5.9, 5.5, "本套件交付文件矩阵",
        [
            f"汇报 PPT（本文件）：{total_slides} 页管理层汇报简报，严格遵循客观事实口径。",
            f"核查台账 Excel（.xlsx）：{sheet_desc}覆盖全维度明细与交叉一致性体检。",
            "全维度画像看板（.html）：核心经营指标可视化与跨维度交叉核验。",
            "PDF 归档与决策速报（.pdf / .md）：支持管理层审阅归档与即时流转。",
        ],
    )
    _add_card(
        s_last, 6.8, 1.3, 5.98, 5.5, "人工尽调与跟进优先事项",
        [
            "确认主体统一社会信用代码与实际业务主体是否一致，再引用关联记录。",
            "对开庭公告、行政处罚或消极舆情条目，在核查台账第 5 张表核对文书号与日期。",
            "如涉大额合作或投资，建议进一步开展专项司法与股权穿透尽调。",
        ],
        fill_color=AMBER_BG,
    )

    prs.save(out)
    return out
