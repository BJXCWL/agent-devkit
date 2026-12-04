# Claude Code ⇄ agent-worker 省额分工与双向交接协议

> 目标：**交付快**。主会话（Claude）定方案、亲手写大多数代码并终审；只有大块、可并行或要长时间试错的编码，以及大范围摸底、长日志和看图，才交给 `agent-worker` / `agy`。派一次从写单到收尾通常 20–40 分钟、一半要返工，主会话已摸清的改动直接写快得多。

---

## 1. 职责切分：主会话主写 × 执行者接大块

| 工作类型 | 归属方 | 原则与省额原因 |
| :--- | :---: | :--- |
| 需求澄清、范围边界、验收标准（AC） | **Claude** | 决定方向与 Taste，文字精炼、token 占比低 |
| 架构设计、接口契约、ADR 取舍、DAG 拆单 | **Claude** | 高杠杆推理，一次定清可大幅减少返工轮次 |
| 最终审核裁决（关键 diff + 测试摘要 + `--verdict`） | **Claude** | 只读高信噪比摘要与核心 hunk，不吞全量日志 |
| 跨多文件摸底（>3 个陌生文件）、长日志（>100 行）、设计稿/截图拆解 | **`worker.sh evidence`** | `agy` / `--plan` 替 Claude 读大仓与长文，只回传结论与 `文件:行号` |
| 已摸清的代码改动（约 5 个文件、300 行以内）、缺陷修复、补测试、审查意见与验收问题的修补 | **Claude** | 直接写，改完跑项目验证；派出去光等就要 20–40 分钟 |
| 大块新功能（约 5 个文件或 300 行以上）、能并行的独立切片（Claude 写最关键的一块）、要长时间跑测试反复试错的编码 | **`worker.sh implement`** | `agent-worker` 写代码只派 Codex（额度用完退出 75，不换弱模型），交回前自动跑项目自检（`.devkit-check`），没过自动返工 |
| 编译构建、单测回归、Playwright 浏览器 E2E 跑批与日志筛选 | **Worker 自测 / `worker.sh verify`** | 派出的任务由执行者在派工内跑完并只回报摘要；Claude 自己写的用项目验证命令或 `worker.sh verify` 跑，截断输出（如 `tail -n 60`） |
| 全量 diff 逐行初筛与静默失败扫描 | **`agent-worker --review`** | 按额度交给 Codex 或 Gemini 先扫出高置信度问题，Claude 只复核关键 diff 与疑似 P0/P1 点 |

> **默认自己写**：拿不准派不派时就自己写。派出去等结果的同时，Claude 写自己那块或做验收，不空等。

---

## 2. 正向派工协议（Claude → `agent-worker`）

**一次说清 = 省掉返工轮次**（每多一轮返工，Claude 都要重发整段历史上下文）。派工单固定包含 6 项精炼信息：

```text
## 目标
一句话说明预期行为（对应验收条件 AC-1 / AC-2）

## 上下文锚点
- 精确入口：path/to/file.ts:42-88（禁止让 worker 盲搜整个仓库）
- 关联契约：Spec / ADR / 设计稿路径（如有）

## 修改边界
- 允许修改：仅限指定模块及配套测试
- 禁止修改：公共签名 / 无关重构 / 依赖升级

## 自测门禁（交回前必须自行跑通）
- 编译/类型检查命令
- 定向单测 / E2E 命令（单 worker 限流）

## 回报格式（≤ 30 行，严禁贴全量源码或长日志）
1. 代码版本（起止 HEAD 与工作区状态）
2. 改动文件清单（每文件 1 行说明）
3. 自测命令、退出码与关键结果摘要（失败仅附前 15 行核心报错）
4. 未覆盖边界或阻塞项（无则写「无」）
```

- 装依赖、提 PR、提交推送、合并分支由 Claude 侧完成，不写进派工单。
- 需要 `evidence` 只读摸底时，同步按复杂度选省额档位：`DEVKIT_AGY_MODEL=quick`（简单定位/找入口）、`default`（看图/长文档）、`deep`（跨模块疑难根因）。
- 需要 `implement` 派工时，按任务复杂度选档位：`DEVKIT_MODEL=quick`（文案/配置小修）、`default`（常规开发与测试）、`visual`（前端界面还原）、`deep`（疑难根因与复杂并发，按需使用）。

---

## 3. 反向交回压缩协议（`agent-worker` → Claude）

`worker.sh` 会自动向 `implement` 与 `evidence` 注入精简回报约束，Claude 验收时也须遵守**按需展开**原则：

1. **先看交回摘要 + `git diff --stat`**，确认改动范围未越界。
2. **先并行跑 `agent-worker --review`**，再只打开核心逻辑 hunk 与审查标出的风险位置做复核；交回带「自检: 通过」且工作树没再改的，自检命令不重跑，**不整文件通读未变更代码**。
3. **不吞全量日志**：遇到长测试或构建输出，只取退出码、失败用例名与前 15–30 行核心堆栈。

---

## 4. 返工、额度中断与会话瘦身

- **增量返工（`DEVKIT_RESUME`）**：沿用原 `DEVKIT_TASK` 与 `DEVKIT_RESUME=<会话ID>`，**禁止重复粘贴背景**，只写 3 要素：`文件:行号` + 触发条件 + 实际 vs 期望行为。
- **中途额度耗尽与只读超时自动兜底**：写代码途中耗尽额度时，`agent-worker` 自动汇总原任务、历次返工、最后进展与未提交改动写入 `handover.md`；`agent-worker.json` 的写代码 `fallback` 为空，不切给其他执行者，退出 `75`，额度恢复后用 `--handover` 续做（交回含「交接自」时更新为新会话 ID 即可）；只读 `plan` / `review` 遇额度用完、超时（`124`）、网关故障或空交回时，自动跳过当前执行者重派下一个，不误标冷却。
- **全员冷却（退出码 `75`）或写代码超时（退出码 `124`）**：立即停止重试（避免 Claude 空转烧额度），直接向用户汇报阻塞原因、`handover.md` 路径与恢复命令：
  ```bash
  agent-worker --task <任务号> --handover <交接单路径> <工作树>
  ```
- **抗上下文腐烂与耗时考核（Fresh-Context 切片账本 + Duration Telemetry）**：多任务大需求通过 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" ledger`（状态真源 + 项目内 `.devkit/tasks.md` 镜像，已自动加入 `.git/info/exclude`）维护跨会话进度。带 `DEVKIT_TASK=T-xx` 派工时，`capacity.py` 自动记录每轮**纯执行耗时、等名额排队耗时与返工损耗**；`ledger done` 结账后追加至 `~/.local/state/agent-devkit/task-metrics.jsonl`，随时用 `worker.sh ledger stats [--all-repos]` 按任务类型（`backend`/`frontend`/`uiux`/`bugfix`/`test` 等）考核 **P50/P90 完成时间、一次通过率（FPY）与提速建议**。每验收完 ≥2 个切片时运行 `worker.sh ledger capsule` 生成 **≤25 行续做胶囊** 并提示 `/clear`。
