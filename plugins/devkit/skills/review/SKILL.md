---
name: review
description: 多维度独立代码审查——开发交付前或用户要求审查当前工作区改动、某个提交或分支时，自动调用本技能：按规格符合度、正确性与静默失败、类型安全性能、测试质量、可维护性五轴审查真实 diff，采用置信度 ≥80 降噪门槛过滤误报，结合 agent-worker --review 获取独立意见；项目 CLAUDE.md 的「devkit 适配」节写明的审查命令与档位一并跑。不需要用户输入 /devkit:review。
argument-hint: "[目标提交、分支或验收条件]"
---
审查目标为 $ARGUMENTS（自动触发时为本次开发的改动）。先读项目 `CLAUDE.md` 的「devkit 适配」节（格式见 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md`）：节里写的审查命令、档位和机检照跑，结论与本技能五轴合并输出；节里没写的按本技能默认做。若本机存在 Taste 档案，按 `${CLAUDE_PLUGIN_ROOT}/references/taste-loop.md` 兼顾用户关注点与工程硬红线校准。默认审查当前工作区的暂存、未暂存变更和任务相关新增文件；若指定提交或分支，先解析目标并核对比较基线。

本技能融合 **Multi-Axis Isolated Review（多轴分维审查）**、**Silent Failure Hunter（静默失败猎手）** 与 **Confidence Scoring ≥ 80 高信噪比过滤**，且**全程只读，保持工作区原有改动**。详细评分标尺与静默失败核查表见同目录 [review-rubric.md](references/review-rubric.md)。

1. **先机审后复核，控瘦上下文（Thin-Claude Review）**：
   - 遵循 `${CLAUDE_PLUGIN_ROOT}/references/handoff-protocol.md`：先看 `git diff --stat` 与项目约定，复述目标与验收标准；**立即放后台跑 `agent-worker --review`**（默认 `ocr`）做全量 diff 初筛，Claude 仅聚焦核心逻辑 hunk、关键上下游调用方与 `ocr` 标出的高置信度位置，不整文件通读未改区域。
2. **五轴正交核查（防止风格通过掩盖逻辑缺陷）**：
   - **规格符合度（Spec Compliance）**：是否完整覆盖目标需求与边界？是否夹带超出范围的无关改动？
   - **正确性与静默失败（Correctness & Silent Failures）**：竞态/并发、空值/异常路径、状态机转换、向后兼容，以及**被吞掉的异常、空 `catch`、虚假 fallback、忽略错误返回值**。
   - **类型契约、安全与性能（Types, Security & Perf）**：类型不变量是否被弱化（`any`/不安全断言）、注入/越权/敏感信息暴露、N+1 查询、资源泄漏或无界循环。
   - **测试有效性与覆盖（Test Analyzer）**：测试是否验证了真实行为与关键边界（而非只测 Mock 或走过场）？
   - **简洁度与项目规范（Simplifier & Conventions）**：是否存在过度抽象、重复逻辑或违背 `CLAUDE.md` 约定之处。
3. **获取独立第二意见与深度查证**：
   - 放 `run_in_background` 运行 `agent-worker --review <工作树> [基线分支] ["关注点"]`（默认委托 `ocr` 独立审查），获取不受当前上下文偏见影响的审查意见，逐条对照源码核实后再决定采纳或驳回。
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
