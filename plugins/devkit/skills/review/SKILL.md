---
name: review
description: 双阶对抗式独立代码审查——开发交付前或用户要求审查当前工作区改动、某个提交或分支时，自动调用本技能：先过规格与越界门，再按对抗破防视角、静默失败猎手与置信度 ≥80 降噪审查真实 diff，结合 agent-worker --review 异构交叉验证；项目「devkit 适配」节的审查命令一并跑。不需要用户输入 /devkit:review。需动手改代码或修未知报错不用。
argument-hint: "[目标提交、分支或验收条件]"
---
审查目标为 $ARGUMENTS（自动触发时为本次开发的改动）。先读项目 `CLAUDE.md` / `AGENTS.md` 的「devkit 适配」节（格式见 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md`）：节里写的审查命令、档位和机检照跑，结论与本技能五轴合并输出；节里没写的按本技能默认做。若本机存在 Taste 档案，按 `${CLAUDE_PLUGIN_ROOT}/references/taste-loop.md` 兼顾用户关注点与工程硬红线校准。默认审查当前工作区的暂存、未暂存变更和任务相关新增文件；若指定提交或分支，先解析目标并核对比较基线。

本技能融合 **Two-Stage Adversarial Review（规格门 → 对抗破防双阶审查）**、**Silent Failure Hunter（静默失败猎手）** 与 **Confidence Scoring ≥ 80 高信噪比过滤**，且**全程只读，保持工作区原有改动**。详细标尺见同目录 [review-rubric.md](references/review-rubric.md)。

1. **先机审后复核，控瘦上下文（Thin-Claude Review）**：
   - 遵循 `${CLAUDE_PLUGIN_ROOT}/references/handoff-protocol.md`：先看 `git diff --stat`、项目约定与 `.devkit/tasks.md`（若有），复述目标与验收标准；**立即放后台跑 `agent-worker --review`**（按额度交给 Codex 或 Gemini；要 `ocr` 时加 `--executor ocr`）做全量 diff 初筛，Claude 仅聚焦核心逻辑 hunk、关键上下游调用方与初筛标出的高风险点，不整文件通读未改区域。
2. **双阶对抗式正交核查（防止“代码写得工整却漏了需求或抗不住故障”）**：
   - **Stage 1 · 规格与边界门（Spec & Scope Gate，不过此门不往下抠细节）**：逐条核对验收条件（AC）是否均有真实代码与测试支撑？是否夹带未授权的范围蔓延（Scope Creep）或破坏公共契约？
   - **Stage 2 · 怀疑论者破防核查（Adversarial Skeptic）**：切到攻击者/故障注入视角挑战四类致命面：
     - **正确性与静默失败**：并发竞态、重试幂等、半截失败回滚，以及**被吞掉的异常、空 `catch`、虚假 fallback、忽略错误返回值**；
     - **类型契约、安全与性能**：不变量弱化（`any`/强转）、越权/注入/敏感泄露、N+1 查询、无界内存或锁竞争；
     - **测试真实性（Test Analyzer）**：是否验证了真实行为与故障边界（拒绝只测 Mock 走过场）；
     - **简洁度与项目规范**：过度抽象、重复判断或违背 `CLAUDE.md` / `AGENTS.md` 既有约定。
3. **获取独立第二意见与深度查证**：
   - 放 `run_in_background` 运行 `agent-worker --task <号> --review <工作树> [基线分支] ["关注点"]`（按额度交给 Codex 或 Gemini 独立审查），获取不受当前上下文偏见影响的审查意见，逐条对照源码核实后再决定采纳或驳回。审查只报核实过、会让结果出错的问题；同一任务号最多两轮，第二轮只核对上一轮问题和新改的地方，第三轮被拒（退出码 2）后由你裁定剩下的意见；第二轮标「回摆」时停下交给用户。
   - 需要跨模块兼容推理或核查截图/设计稿时，从项目目录调用只读查证（复杂问题可设 `DEVKIT_AGY_MODEL=deep`）：
     ```bash
     bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" evidence <<'DEVKIT_TASK'
     写明具体待查证问题、文件路径或素材位置
     DEVKIT_TASK
     ```
4. **高信噪比过滤与分级输出（Confidence ≥ 80）**：
   - 按 [review-rubric.md](references/review-rubric.md) 为每条候选发现打 `0–100` 置信度分，**仅输出置信度 ≥ 80 且已在源码中核实的真实问题**，坚决过滤猜测性吹毛求疵。
   - 按严重级别排序：**P0 阻塞（91–100 / 必改）**、**P1 重要（80–90 / 强烈建议改）**；少量高价值优化可单列「可选建议（P2）」。
   - 每条问题必须附带：`文件:行号`、置信度、触发条件、实际行为、期望行为与最小修复方向；无阻塞问题时明确给出「通过 / 有条件通过」结论与测试证据摘要。

## 多会话运行
需要补跑验证测试时使用 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <命令> [参数...]`，与其他会话共用执行名额；项目适配节写了验证命令时用它（`worker.sh verify` 遇到 `verify.ps1` 也会直跑不套名额）。返回 `75` 表示等待超时，用 `/devkit:status` 查看名额，不紧密重试。
复用 `/devkit:status` 中本目录最近验证前，须确认工作树、代码版本、命令、依赖与环境完全匹配且退出码为 `0`；无法确认就补跑。
