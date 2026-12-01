# DevKit 运行约定（{{PLATFORM_LABEL}}）

本机已安装 agent-devkit（多平台 SDLC 工程套件）。技能前缀 `devkit-`，运行时目录 `{{ROOT}}`。所有平台（Claude Code、ZCode、Codex、Gemini CLI、Antigravity、DeepSeek Harness）**共享同一套状态目录**（`~/.local/state/agent-devkit`，旧安装沿用 `claude-devkit`）：三通道名额池、任务账本 `.devkit/tasks.md`、耗时指标 `task-metrics.jsonl` 与 `taste.md`。

## 1. 规则融合优先级
开工先查当前项目的 `CLAUDE.md` 与 `AGENTS.md` 中是否有 `## devkit 适配` 节（协议见 `{{ROOT}}/references/project-adapter.md`）：
- **L0 安全与实证红线** > **L1 项目 `## devkit 适配` 节** > **L2 项目既有规则/脚本/领域技能** > **L3 个人全局规则与 Taste** > **L4 DevKit 默认流程**。
- 项目适配节里写明的规模分级、产物路径、审核门、验证脚本（如 `verify.ps1`）、审查与合并验收一律照用，不重复跑同类检查。

## 2. 统一脚本入口
派工、验证、账本、审查、评审台统一走跨平台 Python 入口 `{{WORKER}}`（Windows 下不要裸跑 `bash worker.sh` 或 `agent-worker`：前者易命中 WSL `system32\bash.exe`，后者没有 `.cmd`/`.ps1` 后缀）：
- 环境与名额诊断：`python "{{WORKER}}" doctor` / `status`
- 派工实现 / 返工：任务单经标准输入或 `--brief-file <文件>` 传入，`python "{{WORKER}}" implement --task T-01 [--model quick|default|deep|visual] [--resume <会话ID>]`
- 只读查证：`python "{{WORKER}}" evidence [--agy-model quick|default|deep]`（装了 agy 时优先 agy 看图，在 Antigravity 内或 Gemini 冷却时走 `agent-worker --plan`）
- 限流验证构建：`python "{{WORKER}}" verify <命令...>`（项目 `verify.ps1` 自动直跑不重复排队）
- 独立审查与记结论：`python "{{WORKER}}" review <工作树> [基线分支]`、`python "{{WORKER}}" verdict <任务号> <通过|返工> "一句话"`
- 切片账本与可视化评审台：`python "{{WORKER}}" ledger ...`、`python "{{WORKER}}" brief ...`
- **Antigravity（agy）宿主派工边界**：在 Antigravity 下只能派工给 **Codex**，禁止派工给 Claude 或嵌套 agy/Gemini；若 Codex 额度已满或冷却（退出码 `75`），直接由当前 Antigravity 主会话接管实现。

## 3. 内置技能速查
- **7 阶段 SDLC**：`devkit-discover`（需求调研） · `devkit-architect`（架构方案） · `devkit-uiux`（UI/UX 设计） · `devkit-dev`（开发实现） · `devkit-debug`（系统化排错） · `devkit-test`（全层测试） · `devkit-review`（对抗审查）
- **设计与画图**：`devkit-diagram`（离线可编辑 HTML 架构 / 部署 / 流程图：只写 JSON，`python "{{ROOT}}/scripts/diagram.py" build <data.json> -o <图>.html` 校验后注入模板）；生命周期文档模板（PRD / SRS / Design Doc / arc42 / ADR / 测试计划 / 发布说明 / 复盘）见 `{{ROOT}}/references/sdlc-templates.md`
- **进化与运维**：`devkit-taste`（Taste 进化） · `devkit-doctor`（环境诊断） · `devkit-status`（名额与账本状态） · `devkit-brief`（单文件 HTML 评审台） · `devkit-adapt`（项目规则融合诊断）
