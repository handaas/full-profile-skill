---
name: full-profile-report
description: Use for generating a 企业综合画像报告 (企业全维度画像, 全面体检, 360度报告, 综合分析, 全维度评估). Directly connects to 8 MCP servers, confirms the subject, and produces an evidence-bound factual profile without unvalidated custom scores.
---

# 企业综合画像报告

## 定位

企业全面体检 skill。**直接连接 8 个 MCP server**（工商 / 风险 / 经营 / 专利 / 商标 / 标讯 / 舆情 / 招聘），获取全维度原始数据，运行**8 维交叉分析**。

### 执行路径边界

- 默认 direct-mcp 路径仅发布可追溯事实和上游原始评分口径；不发布未经验证的自定义综合分、专项分或由数量直接推导的强弱结论。
- `--reports-dir`、`--skills-dir`、`--no-direct-mcp` 会进入兼容保留的旧 `fusion_engine` 路径。该路径可能包含历史自定义评分，未完成本轮证据门禁验证，**不得用于企业评级、投资或低风险决策**。
- 两条路径不可混同；本说明中的主体确认、去自定义评分和司法冲突门禁仅保证默认 direct-mcp 最终出口。
- 默认 HTML / Markdown / JSON 为 facts-only 输出，不生成雷达图、评分仪表盘或综合画像分；空明细时连同“核心分析”标题和目录项一起跳过。
- 企业风险 MCP 返回的原始风险分只作为明确标注来源的事实字段，不是本报告综合评级；存在司法暴露时不展示正向风险等级。
- **按需关闭的可选模块（如 `--no-deep-probe`）必须在 PPTX 汇报、Excel 核查台账与驾驶舱 HTML 中彻底隐藏，禁止展示“未启用”空壳**。

## 分析前需求澄清（表单点选，内置猜想）

若用户仅给出企业名或宽泛“全面体检/全维度画像”诉求，**在发起计费 MCP 调用前先执行一轮轻量点选表单澄清**（优先调用 `ask_question` 交互表单，每题首项预填基于上下文推导的 `(推荐)` 猜想；若用户已明确全部参数或指示按默认全量执行，则直接采纳 `(推荐)` 跳过）：

1. **画像使用场景（单选）**：`全维度 360° 体检（8 域事实 + 十域交叉一致性体检 + 集团子公司穿透）(推荐)` / `仅目标单体 8 域客观体检（不含集团子公司穿透）` / `偏商机与合作评估（重点关注经营/知产/标讯）`
2. **可选集团穿透模块（多选，未选即在全部交付物彻底隐藏）**：
   - `L4 跨风险与招投标 MCP 穿透核心子公司/关联方风险传导与商业招采协同 (推荐)` → 未选传 `--no-deep-probe`
3. **关联方穿透深度（单选）**：`核心子公司及机构关联方 Top 10 (推荐)` / `Top 20 深度穿透` → 对应 `--probe-top N`

- **采样分页预算（单选，按需控制计费与统计置信度）**：`快速 1 页（默认初筛，--max-pages 1）` / `标准 5 页（推荐，兼顾复购/分布规律与成本，--max-pages 5）` / `深度 20 页（全量深挖，--max-pages 20）`。若单页截断样本 `< 30` 条，结论引擎自动将明细级发现标注为「样本观察」并在摘要提示扩页建议。

## MCP 回数第一步：数据质检与清洗加工（强制）

直连 8 大 MCP 拉回原始多域数据后，**第一步必须调用 `fullprof_hygiene.py` 执行清洗加工**：对股东、对外投资、主要人员、开庭公告、限高、行政处罚、经营异常、招投标、融资等跨域明细执行归一化去重与时间戳规范化、拦截日期越界异常、逐域审计完整度并将结果写入 `data_source.data_hygiene`，再进入交叉分析与交付物渲染。

- MCP 返回的嵌套 JSON 字符串（如金额 `{"coinType":"人民币","value":430000000.0}`、地址 `{"city":"杭州市",...}`）必须解析为可读文本（如"4.30 亿 人民币"、"浙江省杭州市"），绝不在报告正文、表格或指标中输出原始 JSON 字符串。
- 报告所有章节标题、指标卡标签必须用中文；`core_analysis.sections` 的 `title` 字段必须中文，不可显示英文 key（如 `holders`、`investments`）。
- 指标值必须可读化：金额格式为"X 亿/万 + 币种"，地址拼接省市区，比率显示百分号。详见 `references/report-output.md` 的「数据格式约束」。

## 查询成本与分页纪律（必读）

1. **每次调用、每一页都计费。** 想算总页数/总数不是拉全量的授权；没有明确预算时绝不自动翻到 total。
2. **先规划后调用。** 动手前先明确：报告需要哪些结论、每个结论需要哪些数据维度、要调哪些工具和参数、每接口必要页数、最大调用预算。总数未知时，第一页明细既是数据也是 total 发现，**同一页绝不付第二次费**。
3. **优先统计/画像/聚合接口。** 能由统计口径回答的不用明细接口；只取结论、图表、代表性记录或明确"全量/计数"需求所需的明细。只有用户真要求综合报告才跑全管线，绝不"因为工具存在就全调"。
4. **用 schema 允许且合理的大 pageSize，够了就停。** 在明确预算内取到所需证据/样本即停止；追加调用必须来自"缺结论"，而不是"想填满所有章节"。不得用样本分布冒充全量结论来省调用。
5. **同一任务内复用相同请求。** 相同 tool+参数只调一次（含第一页规划数据，一律复用）；渲染只用已落盘 JSON，不重跑 compose/MCP；不自动重试、不重复取统计/明细、不并行取相同数据。补充查询必须先列出具体缺口并复用已有记录。
6. **total_pages/remaining_pages 是按请求 pageSize 的估算。** 预算内短页但上游仍有剩余记录时继续翻页；只有稳定有效的 total 与实际扫描条数相等才算"完整"。错误、提前空页、重复页、total 漂移/缺失、超量都算"不完整"。预算或样本截停是部分采集，**绝不宣称全量**。禁止无关工具/维度调用。

预算不足以支撑关键结论时：先在报告中说明证据缺口与预计需要的额外页数，再请求扩大授权；不得悄悄降级结论，也不得擅自扩大计费范围。

### 分页实现口径

- `compose_fusion_report.py` 新增 `--max-pages N`（正整数，默认 1 页）；每接口的分页明细页数预算，非法值在任何真实调用前被拒绝。
- 直连模式下，分页明细接口走统一的 total 驱动采集：第 1 页同时用于分析与上游 total 发现，不重复计费；后续页仅在预算内按 total 规划翻页。
  - `risk_insight_court_hearings`、`risk_insight_consumption_restrictions`、`bid_bigdata_bidding_info`：schema 单页上限 ≤50 条；`operation_insight_enterprise_rankings`：schema 单页上限 ≤10 条。
- 报告 `data_source.pagination` 与 `data_source.call_usage` 会披露每接口的上游 total、预计页数、实际请求页数、取得/未纳入条数与停止原因；`abstract`/`summary`/`caliber.limit` 同步可见。
- 模糊查询主体确认（`enterprise_get_keyword_search`）不做分页；统计/画像接口（`risk_insight_litigation_risk_profile`、`risk_insight_penalties`、`risk_insight_business_anomalies`、`risk_insight_chattel_mortgage`、`patent_bigdata_patent_stats`、`trademark_bigdata_trademark_profile`/`_stats`、`news_bigdata_news_stats`、`bid_bigdata_bid_win_stats`、`operation_insight_financing_info`、`operation_insight_business_scale`、`operation_insight_company_trends`、`recruitment_trend`、`recruitment_employer_profile` 等）单次调用不翻页；`enterprise_get_enterprise_invest_info` 与 `enterprise_get_enterprise_main_person_info` 返回 resultList+total 但工具参数不含分页，保持单次调用并在报告中披露 total 与未纳入条数。

## 直连的 8 个 MCP

| MCP server | 工具 | 数据用途 |
| --- | --- | --- |
| enterprise-mcp-server | base_info / holders / invest / main_person | 工商基础、股权、关联方 |
| enterprise-risk-mcp-server | score / litigation / hearings / penalties / anomalies / restrictions / mortgage | 风险全景、诉讼结构 |
| enterprise-operation-mcp-server | business_scale / financing / trends / rankings | 经营规模、资本运作 |
| patent-mcp-server | patent_stats | 专利储备、创新实力 |
| trademark-mcp-server | trademark_profile / trademark_stats | 商标布局、品牌保护 |
| bidding-mcp-server | bid_win_stats / bidding_info | 中标能力、市场活跃度 |
| news-mcp-server | news_stats | 舆情健康、情感分布 |
| recruitment-mcp-server | trend / employer_profile | 招聘活跃度、人才储备 |

## 交叉分析产出

| 产出 | 说明 |
| --- | --- |
| 事实指标 | 工商、司法、经营、专利、商标、标讯、舆情和招聘的可追溯公开字段 |
| 综合边界 | 主体确认状态、人工司法核验项、行业适用性和数据缺口；不生成自定义评级 |
| 跨维度洞察 | 创新×市场 / 风险×规模 / 品牌×创新 / 扩张×风险 |

## 内容整理与语义审校（生成前必读）

按“原始值 → 规范标签/分类 → 证据位置”逐项整理，八个维度分别给证据与缺口：

1. **舆情必须含负面。** 同时展示正面、负面、中立、未知及总量；不得只写“舆情总数 + 正面占比”，负面条数是风险线索，不得被正面声量抵消。
2. **招投标分列。** `bidding_total` 是招投标记录总量，`winbidCount` 是中标标的统计合计；两者不得互相替代，也不等同收入或市场份额。
3. **诉讼类别不合并。** 开庭公告是公告记录数，不是去重案件数；明细缺案号/日期/主体时不得声称“保留用于去重”。
4. **风险评分不猜方向。** 上游 `risk_score`/`risk_level` 原值保留并注明接口未说明阈值/方向；司法暴露只写“需人工核验”，不得编造等级冲突。
5. **招聘窗口不重复。** 当前在招与近三月同值时只作一个观察并注明窗口不可区分；不得据此评价经营动能或扩张结果。
6. **专利/商标分列。** 专利类型、商标有效/无效、类别覆盖分别展示；不推断技术壁垒、品牌保护强度或竞争优劣。
7. **主体、时间、冲突限定。** 主体未确认时全部记录只作“同名检索线索”；跨年度、跨接口数据不直接相加；冲突字段并列标“待核验”。
8. **不新增事实、不删除未知风险。** 空维度保留缺口；不生成行业均值、评分或排名；规则脚本只做整理，审校必须按下方门禁实际执行。

### 草稿 → AI 审校 → 最终交付

1. **采集一次，只出草稿**：本 Skill 的采集脚本（`compose_report.py` 或 `compose_fusion_report.py`，以脚本速查为准）在正常生成和 `--dry-run` 时都于写盘前标记 `data_source.semantic_review.status=pending`，产出 `output/draft.json` 与 `output/draft.html`/`draft.md`。后两者只是预览，不能交付；`apply_content_review`、`organize_report` 等确定性整理不等于实际 AI 审校。
2. **实际阅读再判断**：当前 AI 智能体打开 draft，逐项阅读 `subject`、`core_analysis`、`metrics`、`caliber`、`analysis_request`、`data_source`，按含义做标准化归类、3–5 句三层摘要和有证据的洞察；只引用本报告实际存在的 JSON Pointer，数字逐字取自所引 values，保留否定、最高/至少/至多、试用期/转正后、仅限/部分、疑似/待定/已失效等限定；无数据不生成事实或业务判断。
3. **准备审校请求**：`python scripts/review_report.py --input output/draft.json --request output/review-request.json`。该命令只读草稿，不调用 MCP、外部模型 API，也不新增查询。
4. **写回实际判断**：按请求的 `response_fields` 将逐句摘要、标准化和含 evidence 的洞察写入 `output/ai-review.json`；`source_sha256` 必须与请求一致。字段与 JSON Pointer 规则见 `references/report-output.md`。
5. **应用并核对成品**：`python scripts/review_report.py --input output/draft.json --review output/ai-review.json --output output/final/report.json --report-output output/final/report.html`；核对最终 JSON、HTML、Markdown（目录、图表、空章节）后才交付。不得停在审校请求文件，也不得另存手工润色件冒充最终报告。
6. **展示纪律**：空板块连标题和目录一起隐藏；真实 `0`/`False` 原样保留；失败或未查询只在口径限制中简述，不补 0、不推断“无风险”或“无数据”。空维度只影响展示，不从 `quality_report` 分母抹去未覆盖维度；AI 标准化/摘要是解释视图，不新增数据来源或源数据覆盖率。

- **渲染前置检查**：执行会产出含图表 HTML / PDF 的报告命令前，先验证 `node --version` 与本 skill 自带 `assets/vendor/echarts.min.js` 存在；内嵌静态 SVG 的生成需要 Node.js（推荐当前 LTS，无需 npm 包），缺失时报告生成明确报错。查看已生成的 HTML 与 Markdown 输出不需要 Node。

## 脚本速查
以下采集示例只生成待审校草稿（`data_source.semantic_review.status=pending`）；最终报告须按上方门禁用 `review_report.py` 生成。

```bash
# 默认：直连多 MCP（8 个 server，串行建连避免并发崩溃；明细接口按默认 1 页预算采集并披露 total）
python scripts/compose_fusion_report.py --enterprise "某公司" --output output/全维度.json --report-output output/全维度.html
# 明确扩大明细页数预算（每页计费，先规划结论与维度再定）
python scripts/compose_fusion_report.py --enterprise "某公司" --max-pages 3 --output output/全维度.json --report-output output/全维度.html
# dry-run
python scripts/compose_fusion_report.py --enterprise "某公司" --dry-run --output output/全维度.json --report-output output/全维度.html
```

## 输出字段

- `verdict` — 主体确认、司法人工核验项和数据缺口，不提供自定义综合评级。
- `specialty_scores` — 默认 direct-mcp 路径固定为空。
- `metrics` — 可追溯事实指标；上游原始风险分不等于本报告综合评分。
- `core_analysis.sections` — 按有效数据动态生成，不含 gauge；空时 HTML/Markdown 与目录不显示“核心分析”。
- `data_source` — MCP 来源、调用错误、生成时间与质量覆盖情况。

### 付费主体校验与批次

- 主体模糊查询也是付费请求，计入本任务调用次数并进入同一请求复用范围；存在多个候选或无法确认时立即停止其他维度查询，返回候选名称供选择，不能为不确定主体继续购买数据。显式企业标识不额外做名称模糊查询。
- 可分页标讯、开庭、限高和渠道明细采用接口允许的 50 条批次；企业上榜保持 schema 上限 10 条，减少相同采集范围的分页调用。预算仍为每数据源最多页数，不是全报告总调用次数。
- 招聘画像已包含趋势汇总所需字段，只购买一次同主体统计结果，在本地复用，不再另查招聘趋势工具。

<!-- DOMAIN_DELIVERABLES_SKILL_DOC -->
### 领域原生高价值交付物（Deliverables）

当传入 `--output` 或 `--report-output` 时，采集草稿与 `review_report.py` 终稿会在同目录自动生成下列领域原生交付物（写入 `payload["deliverables"]`）：

- `企业全维度画像汇报_<主体>.pptx`（``pptx``）：9–10 页 16:9 汇报 PPT（含 L3 十域交叉一致性体检与按需 L4 集团子公司穿透页），修复 UInt32 `axId` 通过 OOXML 校验
- `企业全维度画像核查台账_<主体>.xlsx`（``xlsx``）：6–7 Sheet 核查台账（全维度总览与 L3 体检 / 工商股权 / 知产创新 / 经营标讯舆情 / 风险司法 / 证据缺口与十域清单 / 集团子公司传导与协同[按需]）
- `企业全维度画像驾驶舱_<主体>.html`（``cockpit_html``）：纯离线交互全维度驾驶舱（质检条 + 十域交叉体检 + 按需 L4 集团子公司面板 + `<svg>` 保底），零外部 CDN

- **控制参数**：`--no-deliverables` 可跳过上述扩展交付物生成；`--no-deep-probe` 关闭 L4 集团子公司风险传导与招采协同穿透并彻底隐藏对应 PPT 页、Excel Sheet 与 HTML 面板；`--probe-top N`（默认 10）控制穿透主体数量。
- **反幻觉边界**：不合成主观综合总分；7 类司法风险独立计次；缺失维度如实保留边界说明，不将低覆盖推断为低风险。
