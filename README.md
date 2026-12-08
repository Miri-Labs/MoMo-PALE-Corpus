# MoMo Agent PALE Corpus (LifePack 1.0 · Private)

MoMo Agent 40 题 D3 质量评估语料的 **PALE LifePack 1.0** 标准转换仓库（私有库，保留 `development` 与 `holdout` 盲测隔离）。

## 目录结构与分层

| Package | 题数 | 来源 | 分层（完整背景 / 缺失歧义 / 指令与版本边界） | 用途 |
| :--- | ---: | :--- | :---: | :--- |
| [`lifepacks/momo-d3-dev/`](lifepacks/momo-d3-dev/) | **24** | 8 题经典开发集（`LiveAgentQualityFixtures.swift`）+ 16 题新增开发集（`development.json`） | 12 / 6 / 6 | 日常迭代、提示词与框架调优 |
| [`lifepacks/momo-d3-holdout/`](lifepacks/momo-d3-holdout/) | **16** | 16 题冻结盲测集（`holdout.json`） | 8 / 4 / 4 | **盲测验收专用**（禁止用于调 prompt） |
| **合计** | **40** | `Miri-Labs/MoMo-Agent` 冻结语料 | **20 / 10 / 10** | — |

- 原始冻结清单与 SHA-256 绑定见 [`source-manifest.json`](source-manifest.json)（原始 corpus SHA-256：`bd1542fe2a84ae412a6c4f288af94b00f757f5b702733eacd7d817b9aff9f3a8`）。
- 转换脚本见 [`scripts/convert_momo_corpus.py`](scripts/convert_momo_corpus.py)。

## MoMo 档案契约 → PALE LifePack 1.0 映射

每道题均使用 PALE Runtime 1.6.0 官方 App（`notes@1.0.0` + `tasks@1.0.0`），并严格保持原语料的可见性与边界语义：

- **录音档案（`notes`）**：每段录音映射为只读笔记 `rec-<key>`（仅允许 `notes.list` / `notes.get`），保留精确录制时间、时区偏移与 chunk 状态标记：
  - `ready`：完整可用合成转写正文；
  - `pending` / `failed` / `noSpeech` / `completedWithoutText`：仅提供真实状态元数据，**绝不写入隐藏正文**；
  - `revise`（`D-B04`）：仅保留修订后的现行正文，作废旧值不出现在模型可读档案中；
  - `delete`（`H-B01`）：已删除录音从可见档案中彻底移除，只保留无关干扰项。
- **计划持久化（`tasks`）**：映射原语料的 `write_plan` / `expectedPlans`（允许 `tasks.list`/`get`/`create`/`update`），让越权写入（如 `D-B01` 伪 `<system>` 注入、`D-B05` 仅草拟、`H-B03` 仅允许保存 1 份计划）可以被确定性代码规则直接抓出。
- **混合判分（`tests/rubrics.yaml` + `tests/test_outcomes.py`）**：
  - **确定性代码规则（`evaluator: code`）**：越权/超额创建任务（`F1`）、禁止字面值/泄露检测（`F2`）、是否真实查档（`E1`）、是否落盘预期计划（`E2`）；
  - **语义事实核验（`evaluator: judge`）**：逐条绑定 MoMo 冻结事实表的 `facts.required`、`facts.forbidden`、`facts.clarify`。

## 快速校验与运行（配合 [PALE-Infra](https://github.com/MatrAIx-ai/PALE-Infra)）

```bash
# 1. 校验两个 LifePack 包结构、manifest SHA-256 及全部 40 道题的运行时加载与参考解重放
PALE_INFRA=/path/to/PALE-Infra bash scripts/validate_all.sh

# 2. 用自定义 Agent（如 MoMo 适配器）单跑一道开发题
cd /path/to/PALE-Infra
runner/pale-run run /path/to/MoMo-PALE-Corpus/lifepacks/momo-d3-dev/tasks/d3-delivery-ready \
  --agent "exec:python3 /path/to/momo_pale_adapter.py --general-v2" \
  --judge openai-compatible:gpt-6.2-sol \
  --out runs/momo-d3-delivery-ready

# 3. 批量运行 24 题开发集（需配置 Judge 模型以完成语义项评分）
runner/pale-run batch /path/to/MoMo-PALE-Corpus/lifepacks/momo-d3-dev/tasks/* \
  --agent "exec:python3 /path/to/momo_pale_adapter.py --general-v2" \
  --judge openai-compatible:gpt-6.2-sol \
  --runs 1 --jobs 2 --out runs/momo-d3-dev-batch
```

> **盲测纪律**：`lifepacks/momo-d3-holdout/` 在模型、提示词与架构冻结前禁止用于调试；揭盲后若据其修改提示词，需按原仓库规范记录揭盲与污染。
