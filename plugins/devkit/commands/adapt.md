---
description: 扫描当前仓库已有规则、脚本与技能，生成与 DevKit 无缝融合的最小「devkit 适配」配置草稿（只读不改文件）
---
你正在为当前项目做 **DevKit 规则适配与融合诊断**。全程**只读，未经用户确认不修改项目任何文件**，并严格遵守 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md` 与 `${CLAUDE_PLUGIN_ROOT}/references/handoff-protocol.md`（省额原则：不扫整仓业务源码）。

1. **轻量盘点现有规则与工程入口**：
   - 检查当前仓库根目录及常见规则位置：`CLAUDE.md`、`AGENTS.md`、`.claude/rules/`、`.cursorrules`、`.ai/`（如 `verify.ps1`）、`Makefile`、`package.json` / `pyproject.toml` / `pom.xml` / `Cargo.toml`、`playwright.config.*` 以及用户全局 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 等中的通用约束。
   - 若规则文件超过 3 个或篇幅很长，使用只读查证外包汇总，避免把长规则全文灌入 Claude 上下文：
     ```bash
     DEVKIT_AGY_MODEL=quick bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" evidence <<'DEVKIT_TASK'
     汇总本仓库已有开发规则、审核门、构建/测试/审查命令、文档模板路径，指出与默认流程可能重叠或冲突的条目（≤25行）
     DEVKIT_TASK
     ```
2. **生成四象限融合诊断**：
   - **已自动识别并复用（L2 覆盖/叠加）**：列出可直接挂入 DevKit 的项目脚本、验证命令、模板与领域技能。
   - **潜在冲突或重复检查（去重建议）**：标出可能重复执行或口径冲突的规则（如项目已有 `/code-review` 或特定验证脚本），给出「覆盖 / 叠加 / 禁用」建议。
   - **空白补齐项（交给 DevKit L4 兜底）**：列出项目未约定、将由 DevKit 默认最佳实践自动护航的环节。
   - **过期/失效提醒**（如有）：指出文档里提到但本地已不存在的脚本或路径。
3. **输出最小 `## devkit 适配` 建议草稿（≤ 15 行）**：
   - 只写与 DevKit 默认行为存在差异的环节，每行用 `[覆盖]` / `[叠加]` / `[桥接]` / `[禁用]` 标明融合方式。
   - 明确询问用户：是否需要把这份适配节写入项目 `CLAUDE.md` 或 `AGENTS.md`（或调整其中条目）。
