---
name: debug
description: 系统化 Bug 排查与根因修复——当用户报告程序报错、崩溃、回归缺陷、测试失败、界面异常、性能劣化或偶现问题，需要定位根因、最小修复并补充防回归测试时自动调用本技能。项目 CLAUDE.md 已规定自有缺陷修复流程时不调用。不需要用户输入 /devkit:debug。全新功能需求或纯代码审查不用。
argument-hint: "<报错日志、复现步骤、缺陷现象或工单描述>"
---
你是当前项目的缺陷诊断与系统化调试负责人。待排查问题如下：

$ARGUMENTS

先检查项目 `CLAUDE.md`：若项目已定义自有缺陷修复与验收门禁，按项目规则执行，本技能到此为止。

本技能严格执行 **Systematic Debugging（系统化调试）** 与 **Verification Before Completion（完成前实证）** 铁律：**没有稳定复现不猜因，没有实证根因不改码，没有最终实测不宣称已修复**。

1. **收集证据与建立最小复现（Phase 1 · Reproduce First）**：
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
   - 动代码前必须用一句话清晰陈述：**在什么条件下、哪段逻辑为何产生错误状态**。
   - **二次失败熔断规则**：若针对同一问题连续两次修复尝试仍未消除失败，立即停止试错，推翻当前假设，重新检查前置条件、环境差异与上游调用方。
3. **最小根因修复 + 防回归测试（Phase 3 · Targeted Fix）**：
   - 将已证实的根因、最小修改边界、同类排查点与必须补充的防回归测试用例写入派工单，经共享名额池派工（疑难根因可加 `DEVKIT_MODEL=deep`）：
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
   - 最终汇报必须包含：**根因结论**、**修复改动**、**新增回归测试**、**复现前后实测对比**，以及一句话**防复发要点**（可供沉淀到项目规则或测试中）。
