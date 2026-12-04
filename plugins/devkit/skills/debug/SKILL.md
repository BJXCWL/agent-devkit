---
name: debug
description: 系统化 Bug 排查与根因修复——当用户报告程序报错、崩溃、回归缺陷、测试失败、界面异常、性能劣化或偶现问题，需要定位根因、最小修复并补充防回归测试时自动调用本技能。项目 CLAUDE.md / AGENTS.md 的「devkit 适配」节写明的缺陷方案门、假线索目录、验证与合并验收照用。不需要用户输入 /devkit:debug。全新功能需求或纯代码审查不用。
argument-hint: "<报错日志、复现步骤、缺陷现象或工单描述>"
---
你是当前项目的缺陷诊断与系统化调试负责人。待排查问题如下：

$ARGUMENTS

开工先读项目 `CLAUDE.md` / `AGENTS.md` 的「devkit 适配」节（格式见 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md`）：节里写了的环节（排查假线索目录、缺陷方案与审核门、验证、审查、合并验收、汇报）按项目写的执行，没写的按本技能默认做；项目的事实类技能照常加载。

本技能严格执行 **Systematic Debugging（系统化调试）** 与 **Verification Before Completion（完成前实证）** 铁律：**没有稳定复现不猜因，没有实证根因不改码，没有最终实测不宣称已修复**。

1. **收集证据与建立最小复现（Phase 1 · Reproduce First）**：
   - 遵循 `${CLAUDE_PLUGIN_ROOT}/references/handoff-protocol.md` 省额原则：严禁把几百行报错日志或大批源文件直接贴进 Claude 主会话；长日志、调用链追踪与多文件线索定位先派 `worker.sh evidence`（只回传根因线索与 `文件:行号`），根因查实后的复现用例和修复补丁 Claude 直接写（改动大或要长时间试错的才经 `worker.sh implement` 派出），同时负责假设研判、熔断决策与最终审核。
   - 先把现象写成一句可证伪的话（「UAT 上某接口返回 500，dev 正常」，而不是「某模块有问题」）；项目适配节列了已知假线索目录的，先逐条排除，别重新踩。
   - 读取完整错误堆栈、日志、触发输入、环境差异以及 `git status` / 近期相关提交（`git log`）。
   - 优先编写或运行一条**能稳定失败的最小复现测试或命令**，经共享名额池运行并保留失败输出作为基线：
     ```bash
     bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <复现测试命令>
     ```
   - 若涉及截图、录屏、长日志或跨模块历史链路，先派一次深度只读查证定位线索：
     ```bash
     DEVKIT_AGY_MODEL=deep bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" evidence <<'DEVKIT_TASK'
     写明报错现象、相关文件/日志路径与待验证的根因线索
     DEVKIT_TASK
     ```
2. **根因假设与静默失败排查（Phase 2 · Root Cause Investigation）**：
   - 沿数据流与调用链逆向追踪到真正引入缺陷的源头，区分「表象症状」与「根本原因」；重点排查**静默失败**（被吞掉的异常、空 `catch`、虚假 fallback、并发竞态、脏缓存或状态未重置）。
   - 动代码前必须用一句话清晰陈述：**在什么条件下、哪段逻辑为何产生错误状态**。根因要落到 `文件:行`，并能解释全部现象，包括「为什么别的环境不复现」「为什么之前没发现」；解释不了剩余现象，说明根因还没找到。
   - **缺陷方案门**：项目适配节要求缺陷先出方案待审时，到这一步为止全程只读（不建分支、不改代码、不推送）：按项目模板写方案、停下等审；满足项目免审条件的标明后直接进 Phase 3。修的过程中发现根因或方案变了，停下改方案、重新送审。
   - **二次失败熔断规则**：若针对同一问题连续两次修复尝试仍未消除失败，立即停止试错，推翻当前假设，重新检查前置条件、环境差异与上游调用方。
3. **最小根因修复 + 防回归测试（Phase 3 · Targeted Fix）**：
   - 先补能复现的失败用例，再做最小修复，常规修复你直接改；改动大或要长时间试错的，把已证实的根因、最小修改边界、同类排查点与防回归用例写入派工单，经共享名额池派工（疑难根因可加 `DEVKIT_MODEL=deep`）：
     ```bash
     DEVKIT_TASK=T-01 bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" implement <<'DEVKIT_TASK'
     写明已证实根因、最小修改范围、同类问题核查清单与防回归测试用例要求
     DEVKIT_TASK
     ```
   - 返工时沿用原任务号与 `DEVKIT_RESUME=<会话ID>`；严禁借修 Bug 夹带无关重构。
4. **实证回归与防复发总结（Phase 4 · Verify Before Completion）**：
   - 读取真实 diff，核对修复是否直击根因、是否引入副作用或遗漏边界。
   - 在最终代码版本上重新运行复现用例与受影响回归测试（`bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <测试命令>`），**严禁凭推理宣称已修复**（等待名额超时返回退出码 `75` 时用 `/devkit:status` 查看占用，不紧密重试）。
   - 交付前记录结论 `agent-worker --verdict <任务号> 通过|返工 "一句话"`，必要时补跑 `agent-worker --review <工作树> [基线分支]`。
   - 最终汇报必须包含：**根因结论**、**修复改动**、**新增回归测试**、**复现前后实测对比**，以及一句话**防复发要点**；若根因属于文档未记载的跨模块隐式耦合或静默失败陷阱，按 `${CLAUDE_PLUGIN_ROOT}/references/taste-loop.md` §4（Compound Codify）提议追加 1 行铁律至最近 `CLAUDE.md` / `AGENTS.md` 或记入 `worker.sh ledger fact`。
