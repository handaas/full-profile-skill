# 客户准入与合作风险研判（`full-profile-skill`）

面向客户准入初筛、商业背调和管理层汇报，整理目标企业的工商、股权、研发、招投标、招聘和司法行政记录。交付**离线 HTML、16:9 汇报 PPTX、Excel 核查台账与 `data.json`**。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 full-profile-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/full-profile-skill
   国内环境：https://gitee.com/handaas/full-profile-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：按本 README「运行环境与接入说明」配置所需多域地址变量（ENTERPRISE_MCP_URL、ENTERPRISE_RISK_MCP_URL、ENTERPRISE_OPERATION_MCP_URL、PATENT_MCP_URL、TRADEMARK_MCP_URL、BIDDING_MCP_URL、NEWS_MCP_URL、RECRUITMENT_MCP_URL；平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 FULL_PROFILE_MCP_TOKEN 仅作为本 Skill 专属环境变量 FULL_PROFILE_MCP_TOKEN 注入运行 Python 的进程（支持各域独立 Token 覆盖），不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 离线交互 HTML 看板、16:9 汇报 PPTX（.pptx）、Excel 台账（.xlsx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

FULL_PROFILE_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 full-profile-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r full-profile-skill/requirements.txt
python3 full-profile-skill/scripts/install_charts.py

# （可选）配置远程多域在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export ENTERPRISE_MCP_URL="https://mcp.handaas.com/enterprise/enterprise_bigdata"
export ENTERPRISE_RISK_MCP_URL="https://mcp.handaas.com/enterprise_risk/enterprise_risk_insight"
export ENTERPRISE_OPERATION_MCP_URL="https://mcp.handaas.com/operation_insight/operation_insight_bigdata"
export PATENT_MCP_URL="https://mcp.handaas.com/patent/patent_bigdata"
export TRADEMARK_MCP_URL="https://mcp.handaas.com/trademark/trademark_bigdata"
export BIDDING_MCP_URL="https://mcp.handaas.com/bidding/bidding_bigdata"
export NEWS_MCP_URL="https://mcp.handaas.com/news/news_bigdata"
export RECRUITMENT_MCP_URL="https://mcp.handaas.com/recruiting/recruiting_bigdata"
export FULL_PROFILE_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `full-profile-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `FULL_PROFILE_MCP_TOKEN`（及按需配置的各域 `*_MCP_TOKEN`）由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；PPTX 汇报依赖 `python-pptx`，图表沿用离线 ECharts 配置并经本地浏览器光栅化嵌入。
- **多域远程在线接入（推荐）**：本融合 Skill 通过 `scripts/multi_mcp_client.py` 并行直连 8 个业务域 MCP 服务：工商与股权（`ENTERPRISE_MCP_URL`）、企业风险（`ENTERPRISE_RISK_MCP_URL`）、企业经营（`ENTERPRISE_OPERATION_MCP_URL`）、专利（`PATENT_MCP_URL`）、商标（`TRADEMARK_MCP_URL`）、招投标（`BIDDING_MCP_URL`）、企业舆情（`NEWS_MCP_URL`）、招聘用工（`RECRUITMENT_MCP_URL`）。统一通过 `FULL_PROFILE_MCP_TOKEN` 提供专属令牌（也支持按域单独设置对应 `*_MCP_TOKEN` 覆盖），且客户端直接读取进程环境变量。
- **本地 STDIO 联调（可选）**：未配置对应域的远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起同级 `handaas-mcp-server` 下对应服务，网关凭据仅留在服务端 `.env` 中；可使用 `MultiMcpClient` 逐域检查 `list_tools` 元数据。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **交付质量强门禁**：每次构建由 `scripts/verify_gate.py` 自动核验文件组合、离线 SVG 与内联 JS 语法（`node --check`）、PPTX 版式与跨文件指标一致性，以及零内部工程术语泄露。

## 使用方法

### 1. 离线样例快速验证（不消耗接口额度）

```bash
python3 full-profile-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir full-profile-skill/output/dry_demo \
  --build
```

### 2. 真实企业全景画像

每项明细默认先采最多 5 页。披露总量稳定且最多再采 2 页可取全时继续采集。可用 `HANDAAS_TAIL_PAGES` 调整补采页数（0 到 10），也可用 `--max-pages` 设置每项明细的严格上限。

设置 `HANDAAS_STRATIFIED_PAGES=1` 后，开庭公告明细达到 100 页、预算至少 3 页且每个位置分段至少 3 页时，采集首页及其余分段的中间位置，供逐案核查。司法时效计数及日期以来源起始连续样本为准，来源披露的总量照常保留。限高明细按原顺序采集。

```bash
python3 full-profile-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --output-dir full-profile-skill/output/full_case \
  --build
```

### 3. 交付质量检查

```bash
python3 full-profile-skill/scripts/verify_gate.py full-profile-skill/output/full_case
# 或使用 --dir 参数：
python3 full-profile-skill/scripts/verify_gate.py --dir full-profile-skill/output/full_case
```

`verify_gate.py` 检查 4 项文件的组合、HTML 离线 SVG 与内联脚本、数据洞察与展开的文末附录、PPTX 页数及正文中的图表数量（封面插图不计）、跨文件核心指标一致性和可见文本。调整 PPTX 时检查两类封面、图表标签、长企业名、完整日期和表格中的数字。文本框保留固定尺寸，表格单元格显式设置居中和边线。

## 核心亮点与最终输出文件

- **企业经营画像**。HTML 首屏列专利、中标和在招岗位等已披露指标，工商与经营资料优先。PPTX 采用深蓝光纤插图和经营数字栏。先讲公开经营记录和待核事项，再展开登记、研发、市场活动与司法资料。
- **司法风险核查**。公开记录支持优先核查当前司法事项时，HTML 首屏标明失信、限高、破产重整等类别的累计披露数，司法明细在经营资料之前。PPTX 采用暖白底和司法建筑线描，列出优先核查的司法类别。正文先呈现核查时段和当前事项，日期单独列示，近12个月的记录与累计数量分别呈现，再展开历史、开庭公告样本及明细范围。
- **累计披露与已取得明细**。分别标明累计披露总量、当前在列或近 12 个月明细及历史明细的统计范围。仅取得部分明细时标注样本范围。各司法类别分别计数，同一案件可能出现在多个类别。负面报道单列。

**交付文件**

- `企业经营与风险概览_<企业>.html` 包含数据洞察、经营与司法资料及离线 SVG。关闭脚本时保留正文与静态图，支持浏览器 A4 打印，文末直接展开口径与术语。
- `企业经营与风险分析报告_<企业>.pptx` 为 16:9 横版汇报，页序与篇幅随司法和关联企业核查范围调整。经营总览以图表为主，股权、案件和覆盖范围使用可编辑的简洁表格。图片沿用 HTML 的图表数据，日期、统计单位和持股比例保留来源口径。
- `企业经营与风险核查台账_<企业>.xlsx` 为 6–7 张分主题工作表，包含融资明细、司法风险和需补查的记录。
- `data.json` 保留结构化分析与范围，含 `data_insights`、`risk_dual_track` 与 `quality_report`。

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 恒大地产集团有限公司 企业综合画像报告 | `enterprise` | [HTML](examples/full_evergrande/企业经营与风险概览_恒大地产集团有限公司.html) · [PPT](examples/full_evergrande/企业经营与风险分析报告_恒大地产集团有限公司.pptx) · [Excel](examples/full_evergrande/企业经营与风险核查台账_恒大地产集团有限公司.xlsx) · [JSON](examples/full_evergrande/data.json) · [说明](examples/full_evergrande/README.md) |
| 深圳迈瑞生物医疗电子股份有限公司 企业综合画像报告 | `enterprise` | [HTML](examples/full_mindray/企业经营与风险概览_深圳迈瑞生物医疗电子股份有限公司.html) · [PPT](examples/full_mindray/企业经营与风险分析报告_深圳迈瑞生物医疗电子股份有限公司.pptx) · [Excel](examples/full_mindray/企业经营与风险核查台账_深圳迈瑞生物医疗电子股份有限公司.xlsx) · [JSON](examples/full_mindray/data.json) · [说明](examples/full_mindray/README.md) |

## 目录结构与延伸阅读

```text
full-profile-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规格说明
│   ├── dimension-matrix.md        # 维度矩阵
│   └── evidence-scoring.md        # 证据评分模型
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── multi_mcp_client.py        # 多域 MCP 并行直连客户端
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [交付物规格说明（`full-profile-skill`）](references/deliverable-spec.md)
- [维度矩阵](references/dimension-matrix.md)
- [证据评分模型](references/evidence-scoring.md)
