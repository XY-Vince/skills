# 本地变更记录

## 1.11.7-local.2 — 2026-12-17

状态：用户已确认合并与更名；离线单测与技能格式校验复核后同步至公开仓库。

- **新增 `3+1` 二级市场快速真值校验**：向 `SKILL.md` 合入「二级市场快速真值校验（3+1 清单，按需启用）」（决策者激励、存量-流量与跑道、定价与主导锚 `Pricing ↺`、单一互斥可证伪假说 + 重要性优先止步约束）。
- **技能更名**：因能力范围已从《十分吸引》视角扩展为系统论点检验，将维护目录、`SKILL.md`（`name` / `metadata.slug` / `displayName`）、运行符号链接及文档统一更名为 `systems-thesis-test`（中文名：`系统论点检验`），同时保留原有 `吸引子` / `十分吸引` 兼容触发词；`_meta.json` 保留原上游包元数据不变。
- **公开仓库脱敏**：公开镜像移除本地工作区绝对路径、个人姓名及私有账本链接，保留通用适配层模板。

## 1.11.7-local.1 — 2026-11-22

状态：完成本地重构与离线自检；上游基线标识为 `1.11.7`（来自本目录原 `SKILL.md` 与 `_meta.json`）。

### 逐文件变更

| 文件 | 改动 |
|---|---|
| `SKILL.md` | 任务与证据路由、软性模型罗盘、三态区分及条件加载本地适配层；宏观指标按需使用 |
| `CHANGELOG.local.md` | 本地版本、来源、变更、自检及待审边界 |
| `README.md` | 同步本地版本、任务路由、工具输出与使用边界 |
| `macro_latest.py` | 完整/部分/失败分别返回 `0/5/4`；处理缺项、异常、业务失败、日期和未知频率；非布尔或缺失 `success` 作为无效响应；保留 SSL 校验 |
| `tests/test_macro_latest.py` | 新增标准库离线测试 |
| `references/local-investment-os-overlay.md` | 按所属人独立路由，保留失效条件和研究/准入/交易边界 |
| `references/02-core-models.md` | 软化模型路由，补估值、红利股、集中度及候选方法边界 |
| `references/03-heuristics.md` | 将行动性断言改为节目观点或可检验的研究假设 |
| `references/04-heuristics-cases.md` | 对齐启发式、历史案例、反例及数据口径 |
| `references/05-style-rules.md` | 节目风格改为显式要求时可选，不强制句法或轮换 |
| `references/07-examples.md` | 场景 8/9 仅加导语并保留问答正文；场景 7 按技术主任务处理 |
| `references/08-tools.md` | 同步状态、退出码、UTC 日期、SSL 和衍生指标解释边界 |
| `references/09-boundaries-faq.md` | 限定历史观点、集中度和电力资产表达，并调整教学与取数 FAQ |

### 验证与边界

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s systems-thesis-test/tests -v`：19 项测试通过（mock 网络）。
- `quick_validate.py systems-thesis-test`：`Skill is valid!`。
- 未访问宏观在线服务，无法据离线测试确认实时连通性；`COMPLETE` 仅指请求 ID 返回齐全，不证明数值、字段质量或时效。
- 原方法论及历史语料 `references/01`、`06`、`10` 保留原文；入口规定历史观点和语料不得覆盖当前任务、证据与权限边界。
