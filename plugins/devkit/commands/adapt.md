---
description: 扫描当前仓库已有规则、脚本与技能，生成与 DevKit 无缝融合的最小「devkit 适配」配置草稿（只读不改文件）
---
你正在为当前项目做 **DevKit 规则适配与融合诊断**。全程**只读，未经用户确认不修改项目任何文件**，并严格遵守 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md`（只读规则与构建入口，不扫整仓业务源码）。

1. **轻量盘点现有规则与工程入口**：
   - 检查当前仓库根目录及常见规则位置：`CLAUDE.md`、`AGENTS.md`、`.claude/rules/`、`.cursorrules`、`.ai/`（如 `verify.ps1`）、`Makefile`、`package.json` / `pyproject.toml` / `pom.xml` / `Cargo.toml`、`playwright.config.*` 以及用户全局 `~/.claude/CLAUDE.md`、`~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 等中的通用约束。
2. **生成四象限融合诊断**：
   - **已自动识别并复用（L2 覆盖/叠加）**：列出可直接挂入 DevKit 的项目脚本、验证命令、模板与领域技能。
   - **潜在冲突或重复检查（去重建议）**：标出可能重复执行或口径冲突的规则（如项目已有 `/code-review` 或特定验证脚本），给出「覆盖 / 叠加 / 禁用」建议。
   - **空白补齐项（交给 DevKit L4 兜底）**：列出项目未约定、将由 DevKit 默认最佳实践自动护航的环节。
   - **过期/失效提醒**（如有）：指出文档里提到但本地已不存在的脚本或路径。
   - **规则文件体检**：`CLAUDE.md` / `AGENTS.md` 超过约 150 行，或大段写着细节步骤、历史经过时，提示它已从「地图」变成「手册」：建议保留命令、关键约定和指路，把细节下沉到技能或 `docs/`；能写成检查的条目单列出来（见 `taste-loop.md` §4「修外壳，不修提示」）。
3. **输出最小 `## devkit 适配` 建议草稿（≤ 15 行）**：
   - 只写与 DevKit 默认行为存在差异的环节，每行用 `[覆盖]` / `[叠加]` / `[桥接]` / `[禁用]` 标明融合方式。
   - 明确询问用户：是否需要把这份适配节写入项目 `CLAUDE.md` 或 `AGENTS.md`（或调整其中条目）。
