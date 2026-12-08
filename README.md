# 企业多维度综合画像（`full-profile-skill`）

面向客户准入初筛、商业背调与管理层汇报场景，聚合目标企业的工商资本、股权投资、知识产权、经营与招投标、舆情分布及司法合规数据，自动产出交互网页看板、A4 PDF 报告、核查 Excel 台账、16:9 图文汇报 PPTX、文字速报与 `data.json`。

## 一句话安装

```bash
pip install -r full-profile-skill/requirements.txt

# （可选）配置远端各业务域 MCP 服务地址与令牌；未配置时自动连接本地 handaas-mcp-server
export ENTERPRISE_MCP_URL="https://mcp.handaas.com/enterprise/enterprise_bigdata"
export ENTERPRISE_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `*_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。

## 使用方法

### 1. 离线样例快速验证（不消耗接口额度）

```bash
python3 full-profile-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir full-profile-skill/output/v2/dry_demo \
  --build
```

### 2. 真实企业全景画像（含 PDF 与 PPTX）

```bash
python3 full-profile-skill/scripts/collect_data.py \
  --enterprise "<企业全称>" \
  --max-pages 1 \
  --output-dir full-profile-skill/output/v2/full_case \
  --build --pdf
```

### 3. 交付质量检查

```bash
python3 full-profile-skill/scripts/verify_gate.py \
  --dir full-profile-skill/output/v2/full_case
```

## 输出文件

- `企业全维度画像看板_<企业>.html` / `.pdf`：含多维概况、舆情分布、风险结构与子公司协同图表。
- `企业全维度画像核查台账_<企业>.xlsx`：分主题工作表与证据缺口核查清单。
- `企业全维度画像汇报_<企业>.pptx`：9–10 页 16:9 图文汇报文稿（内嵌高清统计图表）。
- `全景画像速报_<企业>.md`：核心结论与量化指标速览。
- `data.json`：结构化分析数据包。
