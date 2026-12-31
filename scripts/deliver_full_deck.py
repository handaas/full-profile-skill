#!/usr/bin/env python3
"""Editable 16:9 operating portraits and judicial review decks."""
from __future__ import annotations

import html as _html
import io
import pathlib
import re
import struct
import unicodedata
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from cross_analysis import format_source_ratio
from deliver_full_cockpit import render_full_cockpit_html
from full_profile_model import build_full_profile_model
from fullprof_forensics import build_fullprof_forensics
from profile_art import cover_svg

_CHART_SVG_RE = re.compile(
    r'<div class="panel-title">(?P<title>.*?)</div>\s*'
    r'<div class="chart-frame"[^>]*>\s*'
    r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>',
    re.S,
)
_FALLBACK_SVG_RE = re.compile(r'<div class="chart-static">(?P<svg><svg\b.*?</svg>)</div>', re.S)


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
        wrap_style = f"display:inline-block;width:{int(width_px)}px;box-sizing:border-box;"
        blocks.append(
            f'<div class="svg-wrap" id="svg_{idx}" data-key="{_html.escape(key, quote=True)}" style="{wrap_style}">'
            f'{svg}</div>'
        )
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;"
        "font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;}"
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
        browser = None
        for _lkw in ({"headless": True}, {"channel": "chrome", "headless": True}, {"channel": "msedge", "headless": True}):
            try:
                browser = p.chromium.launch(**_lkw)
                break
            except Exception:
                continue
        if browser is None:
            browser = p.chromium.launch(headless=True)
        try:
            ctx = browser.new_context(
                viewport={"width": max(1120, max(w for _, _, w in items)), "height": 1800},
                device_scale_factor=2,
            )
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            for idx, (key, _, _) in enumerate(items):
                png_bytes = page.locator(f"#svg_{idx}").screenshot(type="png", omit_background=True)
                if not png_bytes:
                    raise RuntimeError(f"图表 {key} 栅格化返回空图片")
                png_map[key] = png_bytes
        finally:
            browser.close()
    return png_map


def _slide_chart(svg: str, theme: Mapping[str, str]) -> str:
    # Keep the shared data and geometry. Adapt the palette and label sizes for projection.
    # ECharts positions the legend for the smaller web font. A series named
    # directly beside its value needs no second label below the ring.
    legend_path = r'<path\b[^>]*ecmeta_ssr_type="legend"[^>]*></path>'
    svg = re.sub(
        legend_path + r'\s*<text\b[^>]*>([^<]+)</text>',
        lambda m: "" if f">{m[1]}: " in svg else m[0],
        svg,
    )
    svg = svg.replace("负面舆情(单列核验)", "负面舆情")
    palette = {
        "0b5ca8": theme["accent"],
        "0b3768": theme["ink"],
        "0284c7": theme["chart_mid"],
        "57a9e7": theme["chart_light"],
        "e0e6f1": theme["tint"],
        "6e7079": theme["muted"],
        "334155": theme["ink"],
    }
    svg = re.sub(r"#([0-9a-f]{6})\b", lambda m: "#" + palette.get(m[1].lower(), m[1]), svg, flags=re.I)
    svg = re.sub(r"font-size:(\d+)px", lambda m: f"font-size:{max(int(m[1]), 17)}px", svg)
    svg = svg.replace('stroke="rgb(255,255,255)"', f'stroke="#{theme["paper"]}"')
    # The larger axis labels can extend beyond the original viewport.
    def padded_viewbox(match):
        width, height = map(int, match.groups())
        return f'viewBox="-15 -5 {width + 30} {height + 25}"'

    svg = re.sub(r'viewBox="0 0 (\d+) (\d+)"', padded_viewbox, svg, count=1)
    return re.sub(r"<svg\b", f'<svg style="background-color:#{theme["paper"]}"', svg, count=1)


def _png_size(png_bytes: bytes) -> Tuple[int, int]:
    """Read (width, height) from PNG IHDR chunk without extra imaging dependencies."""
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", png_bytes[16:24])
        if w > 0 and h > 0:
            return w, h
    return 984, 300


# Coordinates are inches on a widescreen slide. Body pages use a generous
# bottom margin so table text remains editable in PowerPoint and WPS.
W, H = 13.333, 7.5
LEFT, RIGHT = 0.72, 12.61
CONTENT_W = RIGHT - LEFT
FONT = "Microsoft YaHei"
OPERATING = {
    "ink": "122A46", "muted": "49617A", "accent": "155C9B",
    "paper": "FFFFFF", "tint": "EAF3FC", "cover": "102544",
    "chart_mid": "1678AD", "chart_light": "73AED5",
    "edition": "企业经营画像",
}
JUDICIAL = {
    "ink": "292722", "muted": "645C50", "accent": "8E3B2F",
    "paper": "FBF8F0", "tint": "EFE7D9", "cover": "FBF8F0",
    "chart_mid": "BC765E", "chart_light": "D2AA8D",
    "edition": "司法风险核查",
}
_INTERNAL_WORDS = re.compile(
    r"红灯|黄灯|绿灯|红线|门禁|锚点|赋能|多域交叉体检|交叉印证|"
    r"实锤|共振|双强|传导警示|闭环|跨域一致性|深挖|MCP|Skill",
    re.I,
)


def _visible(value: Any) -> bool:
    return value is not None and str(value).strip() not in ("", "-", "—")


def _value(value: Any) -> str:
    return str(value).strip() if _visible(value) else "-"


def _width(text: str) -> float:
    return sum(1 if unicodedata.east_asian_width(c) in "FWA" else 0.56 for c in text)


def _abbreviate(text: str, limit: float) -> str:
    if _width(text) <= limit:
        return text
    width = 0.0
    for index, char in enumerate(text):
        width += _width(char)
        if width >= limit - 1:
            return text[:index].rstrip() + "…"
    return text


def _business_copy(value: Any) -> str:
    text = re.sub(r"\s+", " ", _value(value))
    return (
        text.replace("上游当前值与近三月值相同，两个时间窗口不可区分；不能视为两次独立招聘信号",
                     "当前与近三个月的披露数值相同，两者按各自口径列示")
        .replace("近12月高频被执行", "近12个月被执行")
        .replace("，需人工司法核验", "")
        .replace("（重大风险）", "")
        .replace("（当前重大风险）", "（在列）")
        .replace("样本总披露", "累计")
        .replace("中传导关注", "需核对关联影响")
        .replace("高传导警示", "优先核对关联影响")
    )


def _color(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def _rect(slide, x, y, w, h, fill):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)
    shape.fill.solid()
    shape.fill.fore_color.rgb = _color(fill)
    shape.line.fill.background()
    shape.shadow.inherit = False


def _configure_text(tf, text, size, color, *, bold=False, align=PP_ALIGN.LEFT, middle=False):
    tf.clear()
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE if middle else MSO_ANCHOR.TOP
    paragraph = tf.paragraphs[0]
    paragraph.alignment = align
    paragraph.space_before = paragraph.space_after = Pt(0)
    paragraph.line_spacing = 1.09
    paragraph.text = text
    for run in paragraph.runs:
        run.font.name = "Arial"
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = _color(color)
        asian = OxmlElement("a:ea")
        asian.set("typeface", FONT)
        props = run._r.get_or_add_rPr()
        props.set("lang", "zh-CN")
        props.append(asian)


def _text(slide, x, y, w, h, text, size, color, *, bold=False, align=PP_ALIGN.LEFT, middle=False):
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    _configure_text(shape.text_frame, text, size, color, bold=bold, align=align, middle=middle)


def _fit(text, width, height, size):
    # Leave room for font and wrapping differences in PowerPoint and WPS.
    for point in range(size, 11, -1):
        characters = width * 69 / point
        lines = sum(1 + int(_width(part) / characters) for part in text.splitlines()) or 1
        if lines * point * 1.35 <= height * 72:
            return point
    return 11


def _large_fact(slide, x, y, w, value, label, ink, muted, *, size=39):
    number = _value(value)
    _text(slide, x, y, w, .73, number, _fit(number, w, .73, size), ink, bold=True)
    _text(slide, x, y + .79, w, .62, label, _fit(label, w, .62, 15), muted)


def _cover_name(company: str, width: float, size: int) -> str:
    if _width(company) * size <= width * 68:
        return company
    suffix = re.fullmatch(r"(.+?)(股份有限公司|有限责任公司|集团有限公司|有限公司)", company)
    if suffix and _width(suffix[1]) * size <= width * 68:
        return "\v".join(suffix.groups())
    return company


def _section(slide, theme, x, y, title, w=CONTENT_W):
    _text(slide, x, y, w, .30, title, 13, theme["accent"], bold=True)


def _attribution(slide, theme, text, *, x=LEFT, y=6.62, w=CONTENT_W):
    _text(slide, x, y, w, .39, _abbreviate(text, w * 6.7), 10, theme["muted"])


def _label_values(items):
    return [[_value(item.get("label")), _business_copy(item.get("value"))] for item in items if isinstance(item, Mapping)]


def _add_table(
    slide, x, y, w, headers, rows, shares=None, *, row_h=.42, size=13, numeric=(),
    preserve_numeric_values=False, number_size=None, theme=OPERATING,
):
    if not rows:
        _text(slide, x, y, w, .40, "本次查询未取得可列示记录。", 13, theme["muted"])
        return
    table = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(x), Inches(y), Inches(w),
                                   Inches(row_h * (len(rows) + 1))).table
    table.first_row = table.horz_banding = False
    for column, share in zip(table.columns, shares or [1 / len(headers)] * len(headers)):
        column.width = Inches(w * share)
    for index, values in enumerate([headers, *rows]):
        table.rows[index].height = Inches(row_h)
        for col, value in enumerate(values):
            cell = table.cell(index, col)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            # Border declarations precede the fill in DrawingML.
            for side in ("lnL", "lnR", "lnT", "lnB"):
                line = OxmlElement(f"a:{side}")
                line.append(OxmlElement("a:noFill"))
                cell._tc.get_or_add_tcPr().append(line)
            cell.fill.solid()
            cell.fill.fore_color.rgb = _color(theme["tint"] if index == 0 else theme["paper"])
            cell.margin_top = Inches(.04)
            cell.margin_bottom = Inches(.04)
            cell.margin_left = cell.margin_right = Inches(.11)
            available = table.columns[col].width / 914400 - .24
            text = _business_copy(value)
            highlight = index > 0 and col in numeric and number_size is not None
            cell_size = number_size if highlight else size
            number = re.fullmatch(r"[+−-]?[\d,.]+(?:[%％]|[年月日万亿元件条次])?", text)
            if index > 0 and (col in numeric or number or (preserve_numeric_values and col == 1)):
                cell_size = min(cell_size, max(8, int(available * 68 / max(1, _width(text)))))
            else:
                text = _abbreviate(text, available * 68 / cell_size)
            _configure_text(cell.text_frame, text, cell_size, theme["accent" if highlight else "ink"],
                            bold=index == 0 or highlight,
                            align=PP_ALIGN.RIGHT if col in numeric else PP_ALIGN.LEFT, middle=True)


def _plot(slide, theme, charts, keys, x, y, w, h, caption):
    data = next((png for title, png in charts if any(key in title for key in keys)), None)
    if data is None:
        return False
    img_w, img_h = _png_size(data)
    scale = min(w / img_w, (h - .37) / img_h)
    draw_w, draw_h = img_w * scale, img_h * scale
    _section(slide, theme, x, y, caption, w)
    shape = slide.shapes.add_picture(io.BytesIO(data), Inches(x + (w - draw_w) / 2), Inches(y + .34),
                                     Inches(draw_w), Inches(draw_h))
    shape.name = caption
    return True


def _findings(payload, *, judicial):
    from data_insights_engine import _compose_one_sentence, build_data_insights

    supplied = payload.get("data_insights")
    findings = []
    for item in supplied or build_data_insights(payload):
        if not isinstance(item, Mapping):
            continue
        evidence = str(item.get("evidence") or "").strip("。！？，、；：,.!?:; ")
        conclusion = str(item.get("conclusion") or "").strip("。！？，、；：,.!?:; ")
        if not evidence or not conclusion or evidence == conclusion:
            continue
        sentence = _compose_one_sentence(evidence, conclusion, 0)
        if _INTERNAL_WORDS.search(sentence):
            continue
        if _width(sentence) <= 165:
            findings.append((item.get("topic", ""), sentence))
    clue = "失信|限高|限制高消费|破产|履约" if judicial else "专利|中标|投标|研发"
    return sorted(findings, key=lambda item: not bool(re.search(clue, item[1])))[:2]


def _prioritize_judicial(current):
    """Place distinct, material judicial matters first and preserve source counts."""
    priority = {"失信被执行人": 0, "限制高消费": 1, "破产重整": 2, "被执行人": 3}
    chosen = {}
    for item in current:
        category = re.split(r"[（(]", str(item.get("category") or item.get("label") or ""), maxsplit=1)[0]
        if category and category not in chosen:
            chosen[category] = item
    return sorted(chosen.items(), key=lambda pair: priority.get(pair[0], len(priority)))


def _coverage_rows(data_source):
    quality = data_source.get("quality_report") or {}
    return [
        [_value(row.get("scope")), _value(row.get("fetched")),
         "未披露" if row.get("total") is None else _value(row.get("total")),
         "仅展示已取得明细" if row.get("status") == "partial" else "总量待核"]
        for row in (quality.get("detail_coverage") or [])
        if isinstance(row, Mapping) and row.get("status") in ("partial", "unknown")
    ]


def build_full_deck(
    payload: Mapping[str, Any],
    output_path: str | pathlib.Path,
    *,
    html_text: Optional[str] = None,
) -> pathlib.Path:
    """Build a PowerPoint with a scene-specific sequence and editable tables."""
    out = pathlib.Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    dry_run = bool(ds.get("dry_run"))
    model = core.get("full_profile") or build_full_profile_model(payload, dry_run=dry_run)
    en = ds.get("enabled_modules") or {}
    forensics = core.get("fullprof_forensics")
    deep = bool(
        en.get("deep_probe_enabled")
        if "deep_probe_enabled" in en
        else (forensics.get("deep_probe_enabled", True) if isinstance(forensics, Mapping) else True)
    )
    if not isinstance(forensics, Mapping):
        forensics = build_fullprof_forensics(payload, model=model, dry_run=dry_run, deep_probe_enabled=deep)
    group = (forensics.get("group_probe") or {}) if deep else {}
    blockers = (model.get("verdict") or {}).get("blockers") or []
    judicial = bool(blockers)
    theme = JUDICIAL if judicial else OPERATING
    dual = model.get("risk_dual_track") or {}
    current = [row for row in (dual.get("current_items") or []) if isinstance(row, Mapping)]
    priority_records = _prioritize_judicial(current)
    risk_rows = [
        [_value(row.get(key)) for key in ("风险维度", "记录数", "当前存续/近12月", "历史/12月前")]
        for row in model.get("risk_dims") or []
    ]
    metrics = {str(row["label"]): row.get("value") for row in
               (payload.get("metrics") or model.get("metrics") or [])
               if isinstance(row, Mapping) and row.get("label")}
    scope_rows = _coverage_rows(ds)
    date = _value(model.get("generated_at"))[:10]
    company = _value(model.get("subject_name"))
    src_html = html_text if isinstance(html_text, str) and "<svg" in html_text else render_full_cockpit_html(payload)
    svg_entries = _extract_static_svgs(src_html)
    chart_items = [(k, _slide_chart(svg, theme), w) for k, _, svg, w in svg_entries]
    png = _rasterize_svgs_to_png_bytes([*chart_items, ("cover", cover_svg(judicial), 1600)])
    charts = [(title, png[k]) for k, title, _, _ in svg_entries if k in png]

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = f"{company} · {theme['edition']}"
    blank = prs.slide_layouts[6]
    length = 10 + int(deep)

    def table(slide, *args, **kwargs):
        _add_table(slide, *args, **kwargs, theme=theme)

    def page(chapter, title, standfirst):
        slide = prs.slides.add_slide(blank)
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = _color(theme["paper"])
        _text(slide, LEFT, .38, CONTENT_W, .27, chapter, 12, theme["accent"], bold=True)
        _text(slide, LEFT, .80, CONTENT_W, .60, title, 31, theme["ink"], bold=True)
        if standfirst:
            _text(slide, LEFT, 1.48, CONTENT_W, .31, standfirst, 13, theme["muted"])
        _text(slide, LEFT, 7.16, 9.5, .23, theme["edition"], 9.5, theme["muted"])
        _text(slide, 11.51, 7.14, 1.10, .24, f"{len(prs.slides):02d} / {length:02d}", 10,
              theme["muted"], align=PP_ALIGN.RIGHT)
        return slide

    cover = prs.slides.add_slide(blank)
    cover.background.fill.solid()
    cover.background.fill.fore_color.rgb = _color(theme["cover"])
    if "cover" in png:
        picture = cover.shapes.add_picture(io.BytesIO(png["cover"]), 0, 0, Inches(W), Inches(H))
        picture.name = "司法核查封面插图" if judicial else "企业经营封面插图"
    demo = " · 演示样本" if dry_run or model.get("dry_run") else ""
    date_label = "报告日期 " + date + demo
    operating_facts = [(label, metrics[label], unit) for label, unit in
                       (("专利数量", "件"), ("中标记录", "次"), ("在招岗位", "岗"))
                       if _visible(metrics.get(label))]
    if judicial:
        _rect(cover, 0, 0, .14, H, theme["accent"])
        _text(cover, LEFT, .80, CONTENT_W, .37, "企业档案　/　公开记录", 15, theme["accent"], bold=True)
        _text(cover, LEFT, 1.68, 6.68, .92, "司法风险核查", 53, theme["ink"], bold=True)
        cover_name = _cover_name(company, 6.68, 33)
        _text(cover, LEFT, 2.82, 6.68, 1.20, cover_name, _fit(cover_name, 6.68, 1.20, 33), theme["ink"], bold=True)
        _text(cover, LEFT, 4.34, 6.68, .40, "当前存续事项、近12个月记录及开庭公告", 17, theme["muted"])
        _rect(cover, LEFT, 5.18, CONTENT_W, .014, theme["accent"])
        _text(cover, LEFT, 5.43, 3.1, .31, date_label, 13, theme["muted"])
        cover_records = priority_records[:3]
        if cover_records:
            card_w = (CONTENT_W - 3.38) / len(cover_records)
            for index, (category, record) in enumerate(cover_records):
                _large_fact(cover, LEFT + 3.38 + card_w * index, 5.43, card_w - .24,
                            record.get("count"), _business_copy(record.get("category") or category),
                            theme["accent"], theme["ink"], size=36)
        else:
            for index, item in enumerate(blockers[:3]):
                _text(cover, LEFT + 3.38, 5.45 + .38 * index, CONTENT_W - 3.38, .34,
                      _abbreviate(_business_copy(item), 33), 16, theme["ink"])
    else:
        _rect(cover, 0, 5.18, W, H - 5.18, "EAF3FC")
        _rect(cover, LEFT, .79, .62, .06, "83C5FD")
        _text(cover, LEFT, 1.12, CONTENT_W, .39, "企业经营画像", 19, "BBDFFF", bold=True)
        cover_name = _cover_name(company, 6.68, 43)
        _text(cover, LEFT, 1.91, 6.68, 1.96, cover_name, _fit(cover_name, 6.68, 1.96, 43), "FFFFFF", bold=True)
        _text(cover, LEFT, 4.22, 6.68, .40, "经营、研发与市场活动的公开记录", 19, "BBDFFF")
        card_w = CONTENT_W / (len(operating_facts) or 1)
        for index, (label, number, unit) in enumerate(operating_facts):
            _large_fact(cover, LEFT + card_w * index, 5.51, card_w - .22,
                        number, f"{label}（{unit}）", theme["accent"], theme["ink"], size=39)
        _text(cover, LEFT, 7.01, CONTENT_W, .30, date_label, 11, theme["muted"])

    if judicial:
        slide = page("司法记录", "当前事项与核查顺序", "逐项核对相关裁定、执行状态及解除记录")
        labels = [_business_copy(row.get("label")) for _, row in priority_records if _visible(row.get("label"))]
        if not labels:
            labels = [_business_copy(item) for item in blockers]
        _rect(slide, LEFT, 2.11, 3.46, 4.14, theme["tint"])
        _section(slide, theme, LEFT + .23, 2.40, "时间范围", 3.0)
        _text(slide, LEFT + .23, 2.96, 3.0, .44, "当前在列", 28, theme["ink"], bold=True)
        _text(slide, LEFT + .23, 3.49, 3.0, .45, "近12个月", 28, theme["ink"], bold=True)
        cutoff = _value(dual.get("cutoff_date"))
        if cutoff != "-":
            _text(slide, LEFT + .23, 4.45, 3.0, .63, f"起算日 {cutoff}", 15, theme["muted"])
        for idx, label in enumerate(labels[:7]):
            y = 2.13 + idx * .60
            _rect(slide, 4.68, y + .13, .07, .07, theme["accent"])
            latest = re.search(r"（最新\s+(\d{4}-\d{2}-\d{2})(?:[；;]\s*([^）]+))?）$", label)
            if latest:
                date_text, rest = latest.groups()
                label = label[:latest.start()] + (f"（{rest}）" if rest else "")
                _text(slide, 10.85, y, 1.76, .51, date_text, 15, theme["muted"], middle=True,
                      align=PP_ALIGN.RIGHT)
            label_w = 5.79 if latest else 7.72
            _text(slide, 4.89, y, label_w, .51, label, _fit(label, label_w, .51, 17), theme["ink"],
                  middle=True)
        _attribution(slide, theme, "当前事项及近12个月记录按公开状态或日期归类。")

    insight_slide = page("数据洞察", "司法记录与履约核查" if judicial else "经营数据与待核事项",
                         "从公开记录出发，列出还需核对的资料")
    findings = _findings(payload, judicial=judicial)
    if findings:
        panel_w = 3.86
        if not judicial and operating_facts:
            _rect(insight_slide, LEFT, 2.12, panel_w, 4.26, theme["cover"])
            for index, (label, number, unit) in enumerate(operating_facts):
                _large_fact(insight_slide, LEFT + .28, 2.29 + index * 1.28, panel_w - .56,
                            number, f"{label}（{unit}）", "BBDFFF", "FFFFFF", size=34)
        else:
            panel_w = 0
        x = LEFT + (panel_w + .52 if panel_w else 0)
        width = RIGHT - x
        for index, (_, sentence) in enumerate(findings):
            y = 2.18 + 1.92 * index
            if index > 0:
                _rect(insight_slide, x, y - .23, width, .012, theme["tint"])
            _text(insight_slide, x, y, width, 1.52, sentence, _fit(sentence, width, 1.52, 22), theme["ink"])
    else:
        from data_insights_engine import INSIGHTS_INSUFFICIENT_NOTICE
        _text(insight_slide, LEFT, 2.15, CONTENT_W, .90, INSIGHTS_INSUFFICIENT_NOTICE, 16, theme["muted"])

    def judicial_counts():
        slide = page("司法记录", "累计披露与近12个月记录", "按类别统计，同一案件可能出现在多个类别")
        plotted = _plot(slide, theme, charts, ("司法与行政", "司法与风险"),
                        6.64, 2.00, 5.97, 3.25, "公开司法记录累计数量")
        widths = (.34, .15, .30, .21) if plotted else (.27, .20, .30, .23)
        table(slide, LEFT, 2.02, 5.48 if plotted else CONTENT_W,
               ["记录类别", "累计", "在列/近12月", "历史"], risk_rows[:9], widths, row_h=.42, size=11.5,
               numeric=(1, 2, 3))
        if plotted and judicial:
            key_recent = [(category, record) for category, record in priority_records
                          if _visible(record.get("latest_date"))][:2]
            if key_recent:
                _section(slide, theme, 6.64, 4.58, "近12个月取得的重点明细", 5.97)
                fact_w = 5.97 / len(key_recent)
                for index, (category, record) in enumerate(key_recent):
                    _large_fact(slide, 6.64 + fact_w * index, 5.06, fact_w - .16, record.get("count"),
                                f"近12个月{category}", theme["accent"], theme["ink"], size=34)
        recent = _value(dual.get("cutoff_date"))
        note = "近期与历史按已取得明细划分。"
        if recent != "-":
            note += f" 近12个月的起算日为 {recent}。"
        _attribution(slide, theme, note)

    def case_records():
        slide = page("司法记录", "开庭公告与明细范围", "按样本中的法院、案号及公告日期核对进展")
        rows = [[_value(row.get(key)) for key in ("案号", "案由", "法院", "开庭/发布日期")]
                for row in (model.get("hearings") or [])[:5]]
        table(slide, LEFT, 1.99, CONTENT_W, ["案号", "案由", "法院", "公告或开庭日"],
               rows, (.31, .31, .22, .16), row_h=.43, size=12, numeric=(0, 3))
        judicial_scopes = [row for row in scope_rows if re.search("限高|限制高消费|开庭|被执行|裁判|法院", row[0])]
        if judicial_scopes:
            _section(slide, theme, LEFT, 4.82, "未取得全部明细的记录")
            table(slide, LEFT, 5.12, CONTENT_W, ["统计范围", "已取明细", "披露总量", "说明"],
                   judicial_scopes[:3], (.30, .16, .16, .38), row_h=.37, size=11)

    if judicial:
        judicial_counts()
        case_records()

    if not judicial:
        slide = page("公开记录", "经营活动的公开记录", "各项记录采用各自的覆盖时段和统计单位")
        plotted = _plot(slide, theme, charts, ("公开记录数量",),
                        LEFT, 1.97, CONTENT_W, 3.34, "各维度公开记录数量")
        selected = [
            [label, _value(metrics[label]), scope] for label, scope in
            (("专利数量", "公开专利记录"), ("商标数量", "公开商标记录"), ("对外投资", "公开对外投资关系"),
             ("招投标参与", "已披露招投标记录"), ("中标记录", "公布的中标记录"), ("在招岗位", "公开在招记录"),
             ("舆情总数", "公开媒体记录"), ("负面舆情", "标记为负面的记录"))
            if _visible(metrics.get(label))
        ]
        if plotted:
            for x, records in ((LEFT, selected[:4]), (6.86, selected[4:])):
                if records:
                    table(slide, x, 5.39, 5.75, ["指标", "披露量", "范围"], records, (.32, .21, .47),
                          row_h=.30, size=12, numeric=(1,))
        else:
            table(slide, LEFT, 2.03, CONTENT_W, ["指标", "披露量", "范围"], selected, (.32, .19, .49),
                  row_h=.46, size=13, numeric=(1,))

    slide = page("企业主体", "登记主体与主要股东", "名称、统一社会信用代码及持股比例按原披露记录列示")
    base = _label_values(model.get("base_kv") or [])
    table(slide, LEFT, 2.03, 5.95, ["登记项目", "披露信息"], base[:10],
           (.28, .72), row_h=.38, size=12)
    holders = [
        [_value(row.get("股东名称", row.get("name"))),
         format_source_ratio(row.get("持股比例", row.get("ratio"))),
         _value(row.get("认缴出资", row.get("认缴金额", row.get("amount"))))]
        for row in (model.get("shareholders") or [])
    ]
    table(slide, 6.93, 2.03, 5.72, ["股东名称", "持股比例", "认缴出资"],
          holders[:7], (.50, .21, .29), row_h=.44, size=12, numeric=(1, 2))
    equity_counts = [
        [label, _value(metrics[label]), description]
        for label, description in (("股东数量", "工商登记数"), ("对外投资", "已披露投资关系数"))
        if _visible(metrics.get(label))
    ]
    if equity_counts:
        table(slide, 6.93, 5.78, 5.72, ["股权与投资", "披露值", "统计范围"],
              equity_counts, (.33, .20, .47), row_h=.37, size=11.5, numeric=(1,))
    _attribution(slide, theme, "来源为企业登记信息。", w=5.95)

    slide = page("经营活动", "经营规模、融资与招聘", "人员和营业额采用披露区间，招聘按各自时间范围列示")
    operations = [
        ["权威上榜" if label == "权威上榜记录" else label,
         _value(metrics.get("权威上榜", value)) if label == "权威上榜记录" else value]
        for label, value in _label_values(model.get("operation_kv") or [])
    ]
    recruitment = _label_values(model.get("recruitment_kv") or [])
    job_window = next((value for label, value in recruitment if label == "窗口口径"), "")
    recruitment = [["在招岗位" if label == "当前在招" else label, value]
                   for label, value in recruitment if label != "窗口口径"]
    hiring = metrics.get("在招岗位")
    financing = metrics.get("融资轮次")
    summary_y = 2.05
    detail_y = 2.12
    if _visible(financing) or _visible(hiring):
        _rect(slide, LEFT, summary_y, CONTENT_W, 1.29, theme["tint"])
        if _visible(financing):
            _large_fact(slide, LEFT + .20, summary_y + .07, 5.20, financing, "融资轮次", theme["accent"], theme["ink"],
                        size=33)
        if _visible(hiring):
            _large_fact(slide, 7.04, summary_y + .07, 5.2, hiring, "在招岗位", theme["accent"], theme["ink"],
                        size=33)
        detail_y = 3.51
    table(slide, LEFT, detail_y, 5.81, ["经营项目", "披露信息"], operations[:9], (.35, .65), row_h=.31, size=11.5)
    table(slide, 6.84, detail_y, 5.77, ["招聘项目", "披露信息"], recruitment[:8], (.35, .65), row_h=.31, size=11.5)
    if job_window:
        _attribution(slide, theme, job_window, x=6.84, w=5.81)

    slide = page("研发与市场", "专利构成与中标项目", "专利按公开申请和授权状态列示，中标以公开公告为准")
    patent_labels = {"专利总数": "专利数量", "商标总数": "商标数量", "发明类专利占比（约）": "发明类专利占比"}
    innovation = []
    for label, value in _label_values(model.get("innovation_kv") or []):
        if label == "发明类专利占比（约）":
            value = value.partition("（发明申请")[0]
        elif label == "覆盖类别" and "、" in value:
            label, value = "商标类别举例", "、".join(value.split("、")[:2])
        innovation.append([patent_labels.get(label, label), value])
    bids = []
    for label, value in _label_values(model.get("bidding_kv") or []):
        if label == "高频中标区域" and value.count("、") >= 2:
            label, value = "中标地区前两位", "、".join(value.split("、")[:2])
        bids.append(["中标记录" if label == "中标次数" else label, value])
    plotted = _plot(slide, theme, charts, ("公开专利类型", "专利研发类型"),
                    6.33, 2.01, 6.28, 2.64, "专利类型分布")
    table(slide, LEFT, 2.03, 5.29, ["专利与商标", "披露值"], innovation[:11], (.49, .51), row_h=.36, size=12)
    table(slide, 6.33, 4.69 if plotted else 2.03, 6.28, ["招投标", "披露值"],
           bids[:5], (.42, .58), row_h=.31 if plotted else .46, size=11.5)
    _attribution(slide, theme, "发明类专利包括发明申请和发明授权。中标记录按标的统计，地区和金额分组各有统计范围，合计数可能不同。")

    if not judicial:
        judicial_counts()
        case_records()

    slide = page("媒体报道", "公开报道的分类分布", "各类占比按已判定情感的报道计算，情感未知的报道只计入总数。")
    news = _label_values(model.get("news_kv") or [])
    if _visible(metrics.get("舆情总数")):
        news.insert(0, ["舆情总数", _value(metrics["舆情总数"])])
    plotted = _plot(slide, theme, charts, ("报道分布", "舆情情感"),
                    LEFT, 2.16, 8.05, 4.55, "公开舆情分类")
    # Keep labels and counts together when users move or sort the figures.
    table(slide, 9.14 if plotted else LEFT, 2.16, 3.47 if plotted else CONTENT_W,
          ["报道分类", "记录数"], news, (.51, .49) if plotted else (.70, .30),
          row_h=min(.68, 4.30 / (len(news) + 1)), size=15, numeric=(1,), number_size=23)

    if deep:
        slide = page("关联企业", "关联企业的司法与招投标记录", "所列企业按公开股东或投资关系识别，各自的记录归属相应企业")
        affiliates = [
            [_value(row.get("enterprise")), _value(row.get("relation")), _value(row.get("risk_flags")),
             _value(row.get("bidding_total"))]
            for row in (group.get("affiliate_rows") or [])
        ]
        plotted = _plot(slide, theme, charts, ("集团关联主体",),
                        7.82, 2.03, 4.83, 3.86, "关联企业公开招投标")
        table(slide, LEFT, 2.02, 6.86 if plotted else CONTENT_W,
               ["关联企业", "关系", "司法记录摘要", "招投标"], affiliates[:8],
               (.42, .20, .27, .11), row_h=.47, size=11, numeric=(3,))
        if _visible(group.get("probed_affiliates")):
            _attribution(slide, theme, f"查询覆盖 {_value(group['probed_affiliates'])} 家关联企业，本页列示 {min(8, len(affiliates))} 家。")

    slide = page("资料说明", "已取得的明细与披露总量", "登记、公告、招投标、招聘及舆情记录分别保留原统计范围")
    if judicial:
        _plot(slide, theme, charts, ("公开记录数量",),
              7.58, 2.01, 5.07, 3.67, "各维度公开记录数量")
    if scope_rows:
        table(slide, LEFT, 2.04, 6.66 if judicial else CONTENT_W, ["明细类别", "已取明细", "披露总量", "说明"],
              scope_rows[:7], (.30, .15, .15, .40), row_h=.44, size=11.5, numeric=(1, 2))
    else:
        _text(slide, LEFT, 2.12, CONTENT_W, .50,
              "查询结果未附按记录类别拆分的明细获取量。", 17, theme["muted"])
    if _visible(metrics.get("上游风险评分")):
        table(slide, LEFT, 5.83, 6.66, ["来源指标", "披露值", "说明"],
              [["上游风险评分", _value(metrics["上游风险评分"]), "按数据提供方原值列示"]],
              (.32, .18, .50), row_h=.34, size=12, numeric=(1,))
    scope_note = (ds.get("quality_report") or {}).get("scope_note")
    if _visible(scope_note):
        _text(slide, LEFT, 6.62, CONTENT_W, .36, _value(scope_note), 9.5, theme["muted"])
    else:
        _attribution(slide, theme, "表中的省略内容可在配套核查台账中查看。")
    prs.save(str(out))
    return out
