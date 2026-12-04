<div align="center">

# Agent DevKit

**一套技能、护栏与执行引擎，同时跑在 Claude Code、ZCode、Codex、Gemini CLI、Antigravity 与 DeepSeek Harness 上的多模型 SDLC 全生命周期工程套件**

> **工程流程拉平下限，让你专注打磨独一无二的 Taste。**

每个人对产品与代码的 **Taste（品味与判断力）** 都是独一无二的，同样的 AI 编程工具在不同人手里往往效果悬殊。  
Agent DevKit 将 **任一主力 Agent 平台 × GPT（Codex）× Gemini × Kimi × DeepSeek** 的多模型协同与 **7 阶段软件开发生命周期（SDLC）技能** 固化为标准工程流水线——帮你消除「会不会用 AI」的工程差距，把精力从繁琐的执行、调试、测试与防回归中彻底释放出来，只聚焦于**审视与微调 Agent 给出的方案**。

[![Platforms](https://img.shields.io/badge/Platforms-Claude%20Code%20%7C%20ZCode%20%7C%20Codex%20%7C%20Gemini%20CLI%20%7C%20Antigravity%20%7C%20DeepSeek%20Harness-6366f1?style=flat-square)](#多平台支持)
[![Multi-Model](https://img.shields.io/badge/Multi--Model-Claude%20%C3%97%20GPT%20%C3%97%20Gemini-8b5cf6?style=flat-square)](#设计理念与多模型协作)
[![SDLC Suite](https://img.shields.io/badge/SDLC-8%20Skills%20%2B%204%20Commands%20%2B%20Hooks-0ea5e9?style=flat-square)](#全生命周期技能矩阵)
[![Version](https://img.shields.io/badge/Version-0.8.0-10b981?style=flat-square)](plugins/devkit/.claude-plugin/plugin.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square)](LICENSE)

[工程理论白皮书](docs/architecture.md) · [设计理念](#设计理念与多模型协作) · [多平台支持](#多平台支持) · [分工与抗腐烂](#分工主会话主写--大块外派) · [规则融合与 Taste 进化](#自有规则融合与双向-taste-进化) · [SDLC 全流程](#软件开发生命周期sdlc全流程) · [技能矩阵](#全生命周期技能矩阵) · [快速安装](#快速安装) · [离线测试](#离线测试)

</div>

---

## 设计理念与多模型协作

### 1. 用工程标准消去差距，让人专注自己的 Taste

同样是打开 Claude Code 写项目，为什么有人能稳定交付生产级系统，有人却陷入反复返工？差距往往不在模型能力，而在**是否具备完整的工程方法论**：需求有没有先定验收标准、架构有没有先做取舍、UI 有没有核对全状态、修 Bug 有没有先立复现测试、交付前有没有独立审查。

- **DevKit 守住工程下限**：通过 7 个自动触发的 SDLC 技能（需求调研、架构设计、前端 UI/UX、开发实现、系统化 Debug、全层测试、独立审查），把资深团队的研发纪律直接内置到每一次对话中，**抹平不同使用者的操作经验差距**。
- **人来决定产品上限**：每个人的审美、产品直觉与技术 Taste 都是独一无二的。DevKit 接管繁杂的查证、编码派工、多会话限流与测试验证，让你从「盯执行」中抽身，把宝贵精力全部投入到**评估、修正并拍板 Agent 给出的方案**上。

### 2. 主会话 × GPT × Gemini 异构协作

不让单一模型硬扛整条研发链路，而是让最擅长的模型各司其职，并由统一的共享名额池调度：

| 协作角色 | 负责模型 / 工具 | 擅长分工 |
| :--- | :--- | :--- |
| **技术总控 & 验收官** | **主会话 Agent**（Claude Code / ZCode / Codex / Gemini CLI / Antigravity / DeepSeek Harness 任一） | 理解上下文、澄清需求、制定架构与验收标准、统筹派工、读真实 diff 做最终验收 |
| **主力编码执行者** | **GPT（Codex）** *(经 `agent-worker`)* | 专注高质量代码实现与返工；本周额度临近上限时按 `agent-worker.json` 的 fallback 顺序（默认 **Gemini**）切换，途中耗尽自动生成交接单续做；交回前自动跑项目 `.devkit-check` 自检，没过自动返工 |
| **多模态查证与方案顾问** | **Gemini** *(经 `agy` 只读计划模式)* | 解析设计稿、截图、录屏与长文档，开展只读跨模块取证与独立第二方案（未装或冷却时自动兜底重派） |
| **双阶对抗式独立审查** | **`agent-worker --review`（Codex / Gemini，可选 `ocr`）+ 异构复核** | 先过 Spec 规格门再跑故障注入四问，跳出作者上下文确认偏误，高置信度（≥80）过滤误报 |

---

## 多平台支持

同一套 SDLC 技能、确定性护栏与执行引擎（名额池、任务账本、Taste 档案）在 6 个 Agent 平台上运行；**所有平台共享同一个状态目录**（`~/.local/state/agent-devkit`，从旧版升级时沿用已有的 `claude-devkit`），在同一台机器上混用多个平台也不会互相抢满 CPU / 内存或丢账本。

| 平台 | 安装方式 | 技能 | 自动路由钩子 | 安全护栏钩子 | 规则 / 上下文 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | 插件市场 `BJXCWL/agent-devkit` | `/devkit:*`（原生命名空间） | —（技能描述匹配） | 可选（`guard.sh`） | 项目 `CLAUDE.md` |
| **ZCode** | 同一插件市场（兼容 Claude 插件格式），或 `devkit.py install zcode` | `/devkit:*` 或 `devkit-*` | —（技能描述匹配） | — | `~/.zcode/AGENTS.md`（`--rules`） |
| **Codex** | `devkit.py install codex [--hooks] [--rules]` | `~/.codex/skills/devkit-*` | `UserPromptSubmit`（`--hooks`，需 `/hooks` 信任） | `PreToolUse` · `Bash` | `~/.codex/AGENTS.md`（`--rules`） |
| **Gemini CLI** | `devkit.py install gemini` | 扩展内 `devkit-*` | `BeforeAgent` | `BeforeTool` | 扩展 `GEMINI.md` |
| **Antigravity** | `devkit.py install antigravity` | 插件内 `devkit-*` | `PreInvocation` | `PreToolUse` | 插件 `rules/AGENTS.md` |
| **DeepSeek Harness** | `devkit.py install dsh` | `~/.dsh/skills/devkit-*` | 需 `hooks-claude-code` 桥接 | 同左 | 项目 `AGENTS.md` |

**怎么做到一份源码多平台**：

- **单一事实来源**：`plugins/devkit` 是规范源（Claude Code / ZCode 直接安装它）。[`tools/devkit.py`](tools/devkit.py) 为其他平台渲染副本：技能改名为 `devkit-*`、`${CLAUDE_PLUGIN_ROOT}` 换成实际安装路径、`bash worker.sh` 换成跨平台的 `python worker.py`、Windows 下 heredoc 派工单换成 PowerShell here-string、`/devkit:*` 命令转成同名技能。改技能只改规范源，重新 `install` 即同步，不再手工维护分叉副本。
- **一份钩子脚本多种方言**：[`route.py`](plugins/devkit/scripts/route.py) 与 [`guard.py`](plugins/devkit/scripts/guard.py) 按 `--platform`（或载荷形状自动识别）输出各平台要求的格式：Claude / ZCode / Codex / DeepSeek Harness 走 `hookSpecificOutput` + 退出码 `2`，Gemini CLI 走 `BeforeAgent` / `BeforeTool`，Antigravity 走 camelCase 载荷与 `{"decision": ...}` JSON。护栏同时识别 `Bash`、`run_command`、`run_shell_command` 与 Codex argv 形式的命令。
- **跨平台执行入口**：[`worker.py`](plugins/devkit/scripts/worker.py) 解决 Windows PowerShell 下 `bash` 命中 WSL、`agent-worker` 无 `.cmd` 后缀两个坑；按环境变量识别宿主平台（`DEVKIT_PLATFORM` 可显式指定），在 Antigravity 内自动避开 `agy` 嵌套自调。
- **安装安全**：只覆盖带 `.agent-devkit.json` 标记的目录；同名但非本工具安装的技能默认跳过（`--force` 才覆盖）；改共享配置（Codex `hooks.json`、全局 `AGENTS.md`）必须显式加 `--hooks` / `--rules`，只增删自己的条目与标记块，并留 `.bak-agent-devkit` 备份；`--dry-run` 只打印不落盘；`uninstall` 原样撤回。

---

## 分工：主会话主写 × 大块外派

派一次从写单到收尾通常 20–40 分钟、一半要返工，所以主会话不只做决策，也是主力开发：已摸清的改动直接写；只有大块、可并行或要长时间试错的编码，以及大范围摸底、长日志和看图，才按 [handoff-protocol.md](plugins/devkit/references/handoff-protocol.md) 交给外部执行者，交回压缩成摘要，不撑大主会话上下文：

| 环节 | 归属方 | 做法 |
| :--- | :---: | :--- |
| **需求澄清 · 架构设计 · 最终裁决 · 已摸清的编码与修补** | **Claude Code** | 定方案；约 5 个文件、300 行以内的改动、缺陷修复、审查与验收意见直接写，改完跑项目验证 |
| **大仓摸底（>3 个陌生文件）· 长日志 · 看图** | **`worker.sh evidence`** | 由 `agy` / `--plan` 在外部读完，仅回传精炼结论与精确 `文件:行号` |
| **大块新功能 · 可并行的独立切片 · 长时间试错的编码与测试** | **`worker.sh implement`** | 经 `agent-worker` 派 Codex；可并行时主会话写最关键的一块，其余派出 |
| **自测跑批 · 全量 Diff 初筛** | **自检闸门 + `agent-worker --review`** | 执行者交回后自动跑项目 `.devkit-check`，没过带输出回原会话返工（最多 2 轮），交回**压缩 ≤ 30 行**；独立审查先筛高置信度风险点，Claude 只复核关键 diff |
| **跨 `/clear` 抗上下文腐烂 & 耗时考核** | **`worker.sh ledger` + `.devkit/tasks.md`** | 双落点任务账本（自动写 `.git/info/exclude`），`DEVKIT_TASK` 自动采集**总耗时 / 纯执行 / 排队等待 / 返工损耗**并落库 `task-metrics.jsonl`，`ledger stats` 按任务类型考核 P50/P90 与提速瓶颈；`ledger capsule` 导出 ≤25 行跨会话胶囊 |
| **确定性边界护栏（Hooks Effect Boundary）** | **`hooks.json` + `guard.py`** | 原生 `PreToolUse` / `PostToolUse` 毫秒级阻断高危 Git 命令、保护敏感文件，并在高内存水位下自动将裸跑重编译引流至 `worker.sh verify` |

---

## 自有规则融合与双向 Taste 进化

真实团队和开发者往往已经有了一套 `CLAUDE.md`、`AGENTS.md`、`.claude/rules/`、验证脚本或领域 Skill。Agent DevKit 不搞「一刀切覆盖」，也不因为项目有零散规则就整体躺平，而是通过 [project-adapter.md](plugins/devkit/references/project-adapter.md)、[taste-loop.md](plugins/devkit/references/taste-loop.md) 与 [`/devkit:adapt`](plugins/devkit/commands/adapt.md) / [`/devkit:taste`](plugins/devkit/skills/taste/SKILL.md) 实现**按环节细粒度融合 + 双向 Taste 进化**：

### 1. 五层优先级 × 四种融合算子（无缝兼容自有规则）

按 **L0 安全与实证硬红线 > L1 项目 `CLAUDE.md`「devkit 适配」节 > L2 项目既有规则/脚本/领域 Skill（自动发现） > L3 个人全局规则与本地 `taste.md` > L4 DevKit 默认 SDLC 最佳实践** 逐环节合并：

- **覆盖（Override）**：用项目自有验证脚本（如 `.ai/verify.ps1`）、RFC 模板或既有设计系统 Skill 替换套件默认项。
- **叠加（Augment）**：保留套件能力并追加项目门禁（如审查叠加项目 `/code-review`，排查先过项目已知假线索目录），同类检查自动去重不重复烧额。
- **桥接（Hook）**：将团队工单入口、特定分支合并或归档验收挂接进 DevKit 生命周期。
- **禁用（Disable）**：明确关闭不适用的能力（如内网环境禁用云端执行者、纯后端库禁用 `uiux` 与 E2E）。
- **一键无痛接入**：老仓库直接运行 `/devkit:adapt`，只读扫描现有规则并输出 ≤ 15 行最小 `## devkit 适配` 建议草稿，确认后再写入。

### 2. 双向 Taste 协同进化（学习你 × 提升你）

- **自我学习你的 Taste（Learn）**：从你在方案拍板、UI 微调、审查采纳/驳回与显式纠偏中的长期信号提炼个人偏好，轻确认后沉淀到**本机私有档案**（`~/.local/state/agent-devkit/taste.md` 或项目级 `.claude/devkit-taste.md`，≤ 60 行、不污染代码仓、支持自动瘦身与撤销）。
- **主动校准与提升你的 Taste（Elevate & Calibrate）**：**拒绝做盲从应声虫**。当直觉偏好触碰安全/数据一致性/静默吞错/A11y/AI 模板味等工程红线或存在更优业界标杆时，自动触发 **Respect（对齐意图）→ Contrast（硬证据对比代价与更优解）→ Co-Decide（尊重拍板并记录 Taste 跃迁）**，在适配你习惯的同时持续抬升你的工程与审美上限。

---

## 为什么需要 Agent DevKit

把 AI 编程助手直接丢进真实项目，通常会踩四个典型工程坑。Agent DevKit 融合了 **Spec-Driven Development（规格驱动开发）**、**Explore-Plan-Code-Verify**、**Systematic Debugging** 与 **Multi-Axis Review** 等业界最佳实践，从流程与基础设施两层同时收口：

| 常见工程痛点 | 传统 Vibe Coding 表现 | Agent DevKit 工程解法 |
| :--- | :--- | :--- |
| **需求漂移 & 盲目开工** | 一句话直接写代码，改完才发现漏了边界态、破坏兼容 | **先调研再设计再编码**：`discover` 澄清验收契约、`architect` 产出 ADR 与接口契约、确认后再进入 `dev` |
| **前端产出千篇一律** | 脱离项目设计系统、遗漏空态/加载态/响应式与键盘可访问性 | **设计系统优先 + 视觉闭环**：`uiux` 盘点现有 Token，用多模态 `agy` 查证设计稿，切 `visual` 档位组件隔离交付 |
| **修 Bug 靠猜、越修越乱** | 看一眼报错就打补丁，反复试错污染上下文还引入回归 | **系统化调试铁律**：`debug` 强制先写失败复现测试、验证根因再最小修复，连续两次未定位即触发假设熔断 |
| **多会话并发打满本机** | 多个 Claude 会话同时跑编译/单测/Agent，CPU 内存飙满或额度中断丢进度 | **动态执行名额池 + 多模型交接**：`capacity.py` 实时采样系统负载动态放行并回收子进程树；`agent-worker` 按额度自动切换并生成 `handover.md` |

> **项目适配而不是让路**：流程由套件统一负责，项目只在自己的 `CLAUDE.md` 里写一节「devkit 适配」，填各环节的命令、审核门和产物位置（验证脚本、审查档位、合并验收、汇报格式等）。技能跑到对应环节就按项目写的执行，没写的用套件默认做法。格式见 [`plugins/devkit/references/project-adapter.md`](plugins/devkit/references/project-adapter.md)。

---

## 软件开发生命周期（SDLC）全流程

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/sdlc-workflow-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/sdlc-workflow-light.png">
  <img alt="Agent DevKit 多模型 SDLC 全生命周期工程架构" src="docs/assets/sdlc-workflow-light.png">
</picture>

---

## 全生命周期技能矩阵

插件内置 **8 个自动触发技能（7 阶段 SDLC + 1 个 Taste 进化）** 与 **4 个运维评审命令（Commands）**。直接用自然语言提出对应诉求即可自动匹配（Claude Code / ZCode 靠技能描述匹配；Codex、Gemini CLI、Antigravity 另有 `route.py` 钩子按关键词提示），也可随时通过斜杠命令显式调用：

| 阶段 | 技能 / 命令 | 触发方式 | 核心最佳实践（融合业界标杆） | 关键产出物 | 底层调用与模型策略 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **01 · 需求调研** | [`/devkit:discover`](plugins/devkit/skills/discover/SKILL.md) | 自动 / 手动 | **Spec-Kit / BMAD / Brainstorming**：项目宪章对齐、分级深度、先给 2–3 思路 + 3–5 问聚焦澄清 | 范围边界、核心旅程、可验证 AC 契约 | `worker.sh evidence`（`agy default` 只读提取原型/长文档） |
| **02 · 架构设计** | [`/devkit:architect`](plugins/devkit/skills/architect/SKILL.md) | 自动 / 手动 | **Plan Before Code + ADR + DAG Tasks**：先锁类型/不变量契约、≥2 方案权衡、依赖拆解 | 架构图、ADR 方案对比、DAG 原子任务 | `worker.sh evidence`（`agy deep`）+ `agent-worker --plan` |
| **03 · 前端 UI/UX** | [`/devkit:uiux`](plugins/devkit/skills/uiux/SKILL.md) | 自动 / 手动 | **OJO / Frontend-Design / Impeccable / Vercel Guidelines**：先定形再编码、AI Slop 自检、OKLCH/Tinted Neutrals、A11y 与表单红线（含 [审计清单](plugins/devkit/skills/uiux/references/web-ui-checklist.md)） | Token 契约、6 状态矩阵、组件隔离实现与视觉审计 | `worker.sh evidence`（`agy default` 看图）+ `DEVKIT_MODEL=visual` |
| **04 · 开发实现** | [`/devkit:dev`](plugins/devkit/skills/dev/SKILL.md) | 自动 / 手动 | **Superpowers TDD + Verification Before Completion**：失败测试先行、单写者纪律、最终版本实证验收 | 工作区改动、实测证据、审核结论（`--verdict`） | `worker.sh implement` + `worker.sh verify` + `agent-worker --review` |
| **05 · Bug 排查** | [`/devkit:debug`](plugins/devkit/skills/debug/SKILL.md) | 自动 / 手动 | **Systematic Debugging + Silent Failure Hunter**：最小复现先行、静默吞错排查、二次失败熔断与防复发总结 | 失败复现用例、根因结论、最小修复与回归测试 | `worker.sh verify` + `agy deep` + `DEVKIT_MODEL=deep` |
| **06 · 全层测试** | [`/devkit:test`](plugins/devkit/skills/test/SKILL.md) | 自动 / 手动 | **三层验证金字塔 + Playwright / `webapp-testing`**：编译/类型/构建闸门 → 单 worker 限流单测 → 自动化浏览器 E2E（语义定位、禁 `waitForTimeout`、控制台/网络零报错监听、截图取证，含 [测试规范](plugins/devkit/skills/test/references/test-strategy.md)） | 三层实测命令与退出码报告、E2E 截图/Trace 证据、补写用例 | `worker.sh verify`（常规/全量双通道）+ `worker.sh implement` + `agy default` |
| **07 · 独立审查** | [`/devkit:review`](plugins/devkit/skills/review/SKILL.md) | 自动 / 手动 | **PR-Review-Toolkit 五轴审查 + Confidence ≥ 80**：先 `agent-worker --review` 初筛再 Claude 复核关键 hunk，高信噪比过滤误报（含 [评分标尺](plugins/devkit/skills/review/references/review-rubric.md)） | `P0 / P1` 高置信度问题清单（含行号、置信度与复现条件） | `agent-worker --review`（Codex / Gemini）+ `worker.sh verify` |
| **演进 · Taste 教练** | [`/devkit:taste`](plugins/devkit/skills/taste/SKILL.md) | 自动 / 手动 | **双向 Taste 协同进化**：从真实拍板与纠偏中沉淀本地 Taste 档案，并用 Respect → Contrast → Co-Decide 对照业界标杆校准提升（含 [进化协议](plugins/devkit/references/taste-loop.md)） | 私有 `taste.md` 偏好档案、盲区校准报告与精简建议 | 读取本地状态档案 + `worker.sh status`（零重上下文消耗） |
| **设计 · 可编辑画图** | [`/devkit:diagram`](plugins/devkit/skills/diagram/SKILL.md) | 自动 / 手动 | **模板与数据分离 + C4 分层**：AI 只写 `GRAPH_DATA` JSON，`diagram.py` 校验（重叠、越界、悬空连线、主题）后注入固定编辑器模板；按 [生命周期文档模板](plugins/devkit/references/sdlc-templates.md) §3.5 为上下文 / 容器 / 部署 / 泳道选图 | 100% 离线的 `.html`：拖拽节点与分组、拖角改大小、双击改字换色、连线、撤销、Ctrl+S 覆盖保存、导出 2x PNG / SVG | `python scripts/diagram.py build \| validate \| extract` |
| **运维 · 可视化评审** | [`/devkit:brief`](plugins/devkit/commands/brief.md) | 手动 | 生成零依赖单文件 HTML 评审台：技术架构图节点/连线直标 + 涂鸦 + 导出 `.excalidraw`；HTML 交互原型悬停标组件、框区域、原地改文案 | 一键复制精简 Delta 修订包（省 90% 上下文，零常驻内存） | `worker.sh brief <plan\|prototype\|demo>` |
| **运维 · 规则融合** | [`/devkit:adapt`](plugins/devkit/commands/adapt.md) | 手动 | 只读盘点仓库已有 `CLAUDE.md` / 规则 / 脚本与技能，识别冲突与重复 | ≤ 15 行最小 `## devkit 适配` 建议草稿（含覆盖/叠加/桥接/禁用） | `worker.sh evidence`（`quick` 省额汇总，未经确认不改文件） |
| **运维 · 环境诊断** | [`/devkit:doctor`](plugins/devkit/commands/doctor.md) | 手动 | 零模型调用的一键健康检查 | CLI 版本、执行者配额冷却态、`agy` 模型档位映射 | `worker.sh doctor` |
| **运维 · 名额观测** | [`/devkit:status`](plugins/devkit/commands/status.md) | 手动 | 跨会话实时任务与最近验证可信复用检查 | 活动/排队任务、自调上限、负载读数、Git 验证指纹 | `worker.sh status` |

---

### 各阶段最佳实践速览

<details>
<summary><strong>展开查看 7 个 SDLC 阶段的执行铁律与交接契约</strong></summary>

1. **需求调研（`discover`）**
   - 先读仓库已有领域模型与接口，绝不向用户询问代码里已经写明的事实。
   - 单轮提问聚焦 3–5 个真正影响设计或验收的决策点，并附带推荐默认项。
   - 每条验收标准必须可观察、可测试，消除「界面更好看」「性能更快」等模糊描述。

2. **架构设计（`architect`）**
   - 严禁未定契约直接写跨模块代码；至少对比 2 套方案并写明放弃理由（ADR）。
   - 复杂兼容或隐式耦合借助 `DEVKIT_AGY_MODEL=deep` 只读取证；若只读阶段工作区发生改动，直接返回退出码 `3` 作废重跑。
   - 输出按顺序可独立验证的原子任务列表，无缝交棒给 `dev`。

3. **前端 UI/UX 设计（`uiux`）**
   - 吸收 `ojo.art` 的角色化设计迭代思路与 Anthropic `frontend-design` / `impeccable` / `ui-ux-pro-max` / Vercel `web-interface-guidelines` 精华：**先定形（Shape）再编码（Build）**，产出紧凑 Token 与线框并支持局部精调，不推倒重来。
   - 内置 [web-ui-checklist.md](plugins/devkit/skills/uiux/references/web-ui-checklist.md) 渐进式审计清单：自动校准 AI 模板味（拒绝紫蓝渐变、死灰、卡片套卡片与廉价动效，优先 OKLCH + Tinted Neutrals，大胆只花在一处焦点），并逐项核查 A11y、4.5:1 对比度、表单粘贴自由、`prefers-reduced-motion`、禁 `transition: all` 与 CLS 防抖。
   - 有设计稿或截图时先用 `agy` 多模态拆解，再用 `DEVKIT_MODEL=visual` 组件隔离实现，最后经 `verify` 跑构建与视觉验收。

4. **开发实现（`dev`）**
   - 新行为逻辑优先采用 **TDD（失败测试先行 → 最小实现 → 清理）** 与严格单写者纪律；多会话并发改同一仓库时各自使用独立 Git worktree。
   - 执行者中途额度耗尽自动整理未提交改动、历史返工意见与最后进展为 `handover.md`，平滑交接给下一个可用执行者续做。
   - 执行 **Verification Before Completion** 铁律：严禁凭推理宣称测试通过，必须在最终代码版本上实测验证、读 diff、记 `--verdict` 并补跑独立审查。

5. **Bug 排查修复（`debug`）**
   - 铁律：**先复现 → 再证因 → 后修复 → 补回归**。重点排查静默失败（吞错、空 `catch`、虚假 fallback、竞态与脏缓存）；动代码前必须讲清「触发条件 + 根因位置 + 错误机理」。
   - 熔断机制：同一问题连续两次修复未果，立即停止打补丁并推翻前置假设；修复后沉淀一句话防复发要点。

6. **全层测试验证（`test`）**
   - 按「**Layer 1 编译/类型/构建 → Layer 2 单元与集成测试 → Layer 3 自动化浏览器 E2E**」分层推进，全部经 `worker.sh verify` 接入共享名额池与单 worker 限流，全量套件自动走独立全量通道。
   - 内置 [test-strategy.md](plugins/devkit/skills/test/references/test-strategy.md) 规范：Playwright / 浏览器自动化强制语义定位器（`getByRole` / `getByLabel` / `getByTestId`）、禁止硬编码 `waitForTimeout()`、挂接 `pageerror`/`console` error/4xx-5xx 监听、失败留截图与 Trace，必要时用 `agy` 做视觉走查。

7. **独立代码审查（`review`）**
   - 按「规格符合度 / 正确性与静默失败 / 类型安全性能 / 测试有效性 / 简洁度与规范」五轴正交核查，避免格式通过掩盖核心逻辑或静默吞错。
   - 引入 [review-rubric.md](plugins/devkit/skills/review/references/review-rubric.md) 的 **Confidence Scoring ≥ 80 降噪门槛**，仅输出经源码核实的高置信度 `P0 (91–100)` / `P1 (80–90)` 问题并附 `文件:行号` 与复现条件。

</details>

---

## 快速安装

### 1. Claude Code（推荐通过 GitHub 插件市场）

```bash
/plugin marketplace add BJXCWL/agent-devkit
/plugin install devkit@agent-devkit
```

本地二次开发时挂载克隆目录：`/plugin marketplace add ./agent-devkit`，再 `/plugin install devkit@agent-devkit`。

### 2. ZCode

在 ZCode「设置 → 插件 → 添加市场」填 `BJXCWL/agent-devkit` 后安装 `devkit`（ZCode 兼容 Claude 插件格式）。不想走市场时也可用下方脚本安装为 `~/.zcode/skills/devkit-*`，两种方式二选一，避免技能重复。

### 3. Codex / Gemini CLI / Antigravity / DeepSeek Harness

```bash
git clone https://github.com/BJXCWL/agent-devkit.git
cd agent-devkit

python tools/devkit.py list                        # 查看支持的平台与本机检测结果
python tools/devkit.py install codex --dry-run     # 先预览将写入哪些文件
python tools/devkit.py install codex --hooks --rules
python tools/devkit.py install gemini antigravity dsh
python tools/devkit.py install zcode --rules       # ZCode 不走插件市场时
```

- 技能、脚本与引用文档按平台渲染后写入各自目录（见上方[多平台支持](#多平台支持)表）；Codex / ZCode / DeepSeek Harness 共用运行时目录 `~/.local/share/agent-devkit`。
- Codex 的新钩子需要在 Codex 中运行 `/hooks` 审查并信任后才生效。
- 更新：`git pull` 后重新执行同一条 `install`；卸载：`python tools/devkit.py uninstall <平台...>`。
- 多个工具一起用时：`python tools/devkit.py sync` 把本仓刷新到本机已装的 Claude Code（本地目录市场的插件缓存）、Codex、Antigravity，只写有变化的文件；同时把 `~/.claude/CLAUDE.md` 同步成 `~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 开头的共用段，`--project <目录>` 再把项目 `CLAUDE.md` 同步进同目录 `AGENTS.md`，各工具守同一套规则。Claude Code 插件在每次开会话时自动跑一次（`DEVKIT_SYNC=off` 关闭）；源文件被加密软件改成密文时拒绝同步，不把坏文件扩散出去。
- 看提速效果：`python plugins/devkit/scripts/speed_report.py --since <改动上线时间> [--queue <验证脚本写的排队记录.jsonl>]`，按分界时间对比改前改后的写代码首轮耗时、自检与审查耗时、返工轮数、一次通过率和重型步骤排队。

### 4. 首检与日常使用

安装完成后，在任意 Git 仓库内执行环境诊断（Claude Code / ZCode 插件用 `/devkit:doctor`、`/devkit:status`；其他平台直接让 Agent 调用 `devkit-doctor` / `devkit-status` 技能，或运行 `python <运行时目录>/scripts/worker.py doctor`）：

```bash
# 1. 检查宿主平台、本地 CLI、执行者配额与 agy 模型档位（不消耗模型调用）
/devkit:doctor

# 2. 查看跨会话、跨平台共享的执行名额池与本目录最近一次验证记录
/devkit:status
```

之后直接用自然语言提出需求即可自动命中对应 SDLC 技能，例如：
- 「帮我调研一下给订单模块加批量导出需要考虑哪些边界和验收标准」→ 自动触发 **`discover`**
- 「设计一下把单机缓存迁到分布式锁的技术方案和回滚策略」→ 自动触发 **`architect`**
- 「照这张设计稿重构筛选栏和表格空态，注意暗色模式和移动端」→ 自动触发 **`uiux`**
- 「接口在并发重试时偶现重复扣款，帮忙定位根因并补回归测试」→ 自动触发 **`debug`**
- 「按刚才确认的方案实现批量导出并跑完相关测试」→ 自动触发 **`dev`**
- 「帮我跑一遍编译构建、核心模块单测，并用 Playwright 浏览器自动化把登录和下单链路测通」→ 自动触发 **`test`**
- 「审查一下当前分支相对 `main` 的全部改动」→ 自动触发 **`review`**

### 5. Claude Code 更新与卸载

```bash
claude plugin marketplace update agent-devkit
claude plugin update devkit@agent-devkit
/reload-plugins                                   # 在当前会话中热重载
claude plugin uninstall devkit@agent-devkit
```

> 从旧名 `claude-devkit` 升级：先 `claude plugin uninstall devkit@claude-devkit` 并移除旧市场，再按上面添加 `agent-devkit`。GitHub 会把旧仓库地址自动重定向到新地址。

---

## 生命周期文档模板与可编辑画图

- **文档模板**（[`sdlc-templates.md`](plugins/devkit/references/sdlc-templates.md)）：开篇先定写法——参照航空受控英语 ASD-STE100 做到「80% 达标」（短句、一句一事、主动语态、一个概念一个名字），并给出「文字 → 图 → 评审页 → 一次性交互演示页」的表达形式阶梯（思路参考 [Karpathy 的受控写作与用完即弃产物](https://36kr.com/p/4009626690539397)）；然后是联网整理的业界标准骨架，按 S / M / L / 事故四档规模裁剪——需求：轻量 PRD、SRS（ISO/IEC/IEEE 29148）；设计：Google 式 Design Doc / RFC、arc42 十二节、软件设计说明（IEEE 1016 视点）、MADR 格式 ADR、C4 分层图表选型；测试：测试计划与完成报告（ISO/IEC/IEEE 29119-3）；发布运维：发布说明、无责复盘（Google SRE）、Runbook。`discover` / `architect` / `test` 在项目没有自有模板时按它出文档，项目「devkit 适配」节指定的模板优先。
- **可编辑画图**（[`/devkit:diagram`](plugins/devkit/skills/diagram/SKILL.md)）：编辑器逻辑固化在 [`assets/diagram-editor.html`](plugins/devkit/assets/diagram-editor.html)，每次画图 AI 只生成结构化 JSON：

```bash
python plugins/devkit/scripts/diagram.py demo -o demo.html                  # 先看内置示例
python plugins/devkit/scripts/diagram.py build arch.json -o arch.html       # 校验 + 注入
python plugins/devkit/scripts/diagram.py extract arch.html -o arch.json     # 取回人工改过的最新数据再迭代
```

  生成的 `.html` 双击即用、完全离线；Chrome / Edge 下「保存 HTML」（Ctrl+S）首次选位置后直接覆盖同一文件，其他浏览器下载新文件；「导出 PNG」为 2 倍清晰度。时序图、状态机与 ER 图仍用 Mermaid；需要人在图上批注回传时用 `/devkit:brief`。

---

## 底层执行引擎

### 动态执行名额池与本地资源调度（`capacity.py`）

针对多会话并发下「编译测试卡顿、内存换页雪崩、远程派工被误拦」等痛点，所有平台、所有会话共享 `~/.local/state/agent-devkit`（或 `$XDG_STATE_HOME/agent-devkit`；旧版 `claude-devkit` 目录已存在时沿用）下的三通道调度器，直接读取系统级实时 CPU、内存占比与**剩余可用物理内存（`avail_gb`）**（完整提速清单见 [resource-optimization.md](plugins/devkit/references/resource-optimization.md)）：

| 机制 | 设计细节 |
| :--- | :--- |
| **三通道异构隔离** | **`remote`（远程派工/查证）** 与 **`normal`（本地定向编译/单测）**、**`full`（全量测试/E2E）** 彻底隔离：远程 API 调用几乎不占本地 CPU/RAM，使用独立高并发池（默认 `max(4, hw_cap × 2)`）与 `2s` 短缓冲，不再被本地构建或 85% 内存挡死 |
| **前台零卡顿降优** | 本地 `verify` 编译/测试默认以 `BELOW_NORMAL` 后台优先级运行（`DEVKIT_PRIORITY` 可调）：机器空闲仍吃满多核全速编译，前台 IDE / 终端 / 浏览器随时零卡顿抢占 |
| **防换页雪崩 & 常驻内存护栏** | 实时检查剩余可用物理内存 `avail_gb`（定向 ≥ `1.5/2.5 GB`、全量 ≥ `3.0 GB`）；自动为 Node 设 `--max-old-space-size=3072`、为 Maven/Gradle 设 `-Xmx2048m` 并关闭常驻 Gradle Daemon（防短测遗留 2GB 守护进程）；可用内存 < `4 GB` 时 `/devkit:status` 自动提示 Top 5 内存占用进程，配合 `worker.sh clean [--apply]` 清理过期状态 |
| **多 Worktree 自动共享构建缓存** | 经 `git rev-parse --git-common-dir` 识别同一主仓库，自动跨 worktree 共享 `CARGO_TARGET_DIR`、`GOCACHE`、`CCACHE`/`SCCACHE`、`uv`/`pip`/`ruff`、`npm`/`yarn` 缓存（默认开启，`DEVKIT_SHARED_CACHE=0` 可关，不覆盖用户显式配置） |
| **弹性配核（Elastic Budget）** | 不再把单会话编译锁死单核：当前独占本地构建时自动分配 `2–4` 核全速编译；检测到多会话并发构建时自动收缩为 `1` 核，兼顾单任务速度与多会话吞吐 |
| **自学习并发上限** | 并发 `N` 个本地构建导致过载时自动下调学习上限至 `N`；在上限处长期空闲（CPU < 50% 且内存 < 65%）时逐步回升至硬件上限 |
| **嵌套验证复用 & 进程树回收** | 活动任务内部触发 `verify` 时通过 `DEVKIT_ACTIVE_JOB` 防死锁复用；子进程组托管确保任务结束或中断时自动回收整棵派生进程树 |
| **测试并发安全限流** | 对 `jest`（`--runInBand`）、`vitest`（`--maxWorkers=1`）、`playwright`（`--workers=1`）注入单 worker 限流（保留用户显式覆盖），防止单测拉起数十个浏览器/JS 进程打爆内存 |

### 多执行者路由与退出码约定

- **多模型实现**：`worker.sh implement` 委托 `agent-worker` 按配额自动按 `Codex → Gemini` 路由（顺序在 `agent-worker.json`，Kimi / DeepSeek 可指定），支持按任务复杂度切 `quick` / `default` / `deep` / `visual` 档位；交回前自动跑项目 `.devkit-check` 自检、没过自动返工；额度耗尽自动交接并保留会话续做能力。
- **只读查证**：`worker.sh evidence` 优先调用 `agy --print --mode plan`（按 `agy models` 实时解析 `quick` / `default` / `deep` 档位，列表缓存 24h）；未安装或 Gemini 冷却时平滑回退至 `agent-worker --plan`。
- **统一退出码语义**：
  - `0`：执行/验证通过
  - `3`：只读阶段（查证/方案/审查）检测到工作区被修改，结果作废
  - `75`：名额等待超时（默认 `120s`）或全部执行者额度冷却，需汇报原因而非紧密重试
  - `124`：单次派工超时，子进程树已清理（写代码任务会保留交接单）

---

## 环境要求

| 依赖 | 级别 | 说明 |
| :--- | :---: | :--- |
| **Bash** | Claude / ZCode 必需 | Claude 插件入口 `worker.sh` 与 agy 查证路线需要；Windows 下用 Git Bash（`DEVKIT_BASH` / `DEVKIT_GIT_BASH` 可显式指定）。其他平台走 `worker.py`，不直接依赖 Bash |
| **Python 3.10+** | 必需 | 驱动 `capacity.py` 负载采样、文件锁排队与进程树托管 |
| **Git** | 必需 | 工作区状态探测、Worktree 隔离与验证前后提交版本指纹 |
| **Agent 平台** | 必需（任一） | Claude Code、ZCode、Codex、Gemini CLI、Antigravity 或 DeepSeek Harness |
| **`agent-worker`** | 推荐 | 负责多模型路由、续做、交接与 `--plan` / `--review`（位于 `PATH` 中） |
| **`agy`（Antigravity CLI）** | 可选 | 多模态只读查证（设计稿、截图、长文档）；未装时自动回退至 `agent-worker --plan` |
| **`ocr`（open-code-review）** | 可选 | 提供独立第二视角代码审查 |

---

## 环境变量配置

<details>
<summary><strong>展开查看全部 23 项可调环境变量</strong></summary>

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEVKIT_PLATFORM` | 自动识别 | 显式指定宿主平台：`claude` / `zcode` / `codex` / `gemini` / `antigravity` / `dsh`（影响钩子输出方言与查证路线） |
| `DEVKIT_ROUTE` | `on` | 设 `off` 关闭自动技能路由提示 |
| `DEVKIT_EVIDENCE` | `auto` | `worker.py evidence` 路线：`auto`（装了 agy 且不在 Antigravity 内时优先 agy）/ `plan`（固定 `agent-worker --plan`） |
| `DEVKIT_STATE_DIR` | 见下 | 显式指定共享状态目录（名额池、账本、验证记录、Taste） |
| `DEVKIT_GUARD` | `enforce` | 原生 Hooks 确定性护栏模式：`enforce`（阻断毁灭命令 + 高内存重编译引流）/ `strict` / `warn` / `off` |
| `DEVKIT_MAX_SLOTS` | 动态计算 | 强制覆盖本地定向构建/测试并发名额上限（正整数） |
| `DEVKIT_REMOTE_SLOTS` | `max(4, hw_cap × 2)` | 远程模型派工通道（`implement` / `evidence`）并发上限 |
| `DEVKIT_BUILD_JOBS` | 弹性（空闲 2–4 / 并发 1） | 强制覆盖单次本地编译并发线程数（注入 `CMAKE`/`CTEST`/`CARGO`/`RAYON`） |
| `DEVKIT_PRIORITY` | `below_normal` | 本地构建/测试进程优先级：`below_normal`（不卡前台）/ `idle` / `normal` |
| `DEVKIT_MIN_AVAIL_GB` | `1.5` / `2.5` / `3.0` | 本地构建启动所需的最低剩余可用物理内存（GB），防止磁盘换页卡死 |
| `DEVKIT_NODE_MEM_MB` | `3072`（全量 `4096`） | 未配置 `NODE_OPTIONS` 时自动注入的 `--max-old-space-size` 上限（MB） |
| `DEVKIT_JVM_MEM_MB` | `2048`（全量 `3072`） | 未配置 `-Xmx` 时自动注入 `MAVEN_OPTS`/`GRADLE_OPTS` 的堆上限（MB），Gradle 默认禁常驻守护进程 |
| `DEVKIT_SHARED_CACHE` | `1`（开启） | 自动跨 Git worktree 共享多进程安全构建与包缓存；设 `0` 可关闭 |
| `DEVKIT_RAMP_SECONDS` | `15`（远程 `2`） | 新任务启动后的负载观察缓冲时长（秒） |
| `DEVKIT_WAIT_SECONDS` | `120` | 等待执行名额的最大超时时长（秒） |
| `DEVKIT_TASK` | — | 传递给 `agent-worker` 的任务号（如 `T-01`） |
| `DEVKIT_RESUME` | — | 传递给 `agent-worker --resume` 的原会话 ID（用于返工） |
| `DEVKIT_EXECUTOR` | `auto` | 指定执行者：`auto` / `codex` / `kimi` / `deepseek` / `gemini`（审查另支持 `ocr`） |
| `DEVKIT_MODEL` | `default` | 实现模型档位（`quick` / `default` / `deep` / `visual`）或具体模型 ID |
| `DEVKIT_AGY_MODEL` | `default` | `agy` 查证档位（`quick` / `default` / `deep`）或具体模型 ID |
| `DEVKIT_SESSION` | 宿主会话 ID | 会话显示名，展示于 `/devkit:status`（自动取 Claude / Codex / Antigravity 等的会话 ID） |
| `DEVKIT_BASH` | 自动探测 | 显式指定 Bash 可执行路径 |
| `AGENT_WORKER_ROOT` | `$XDG_STATE_HOME/agent-worker` | `agent-worker` 运行记录与冷却状态（`_quota.json`）目录 |
| `XDG_STATE_HOME` | `~/.local/state` | 插件状态文件根路径（锁文件、负载缓存与验证证明位于 `agent-devkit/` 子目录，旧版 `claude-devkit/` 已存在时沿用） |

</details>

---

## 目录结构

```text
agent-devkit/
├── .claude-plugin/
│   └── marketplace.json              # Claude Code / ZCode 插件市场清单
├── docs/
│   ├── architecture.md               # 六大 Agent Harness 工程理论与架构设计白皮书
│   └── assets/
│       ├── sdlc-workflow-light.png   # SDLC 全流程工程架构图（浅色主题）
│       └── sdlc-workflow-dark.png    # SDLC 全流程工程架构图（暗色主题）
├── plugins/
│   └── devkit/
│       ├── .claude-plugin/
│       │   └── plugin.json           # devkit 插件元信息（v0.8.0）
│       ├── hooks/
│       │   └── hooks.json            # SessionStart 宿主同步注册
│       ├── commands/
│       │   ├── adapt.md                           # /devkit:adapt 扫描已有规则并生成最小适配草稿
│       │   ├── brief.md                           # /devkit:brief 生成架构 + 原型单文件 HTML 评审台
│       │   ├── doctor.md                          # /devkit:doctor 环境与配额诊断
│       │   └── status.md                          # /devkit:status 名额池、切片账本与验证记录
│       ├── assets/
│       │   └── diagram-editor.html               # 离线可编辑架构图编辑器模板（模板与数据分离）
│       ├── references/
│       │   ├── project-adapter.md                 # 项目 CLAUDE.md「devkit 适配」五层融合规范
│       │   ├── handoff-protocol.md                # Claude ⇄ agent-worker 省额分工与抗腐烂切片协议
│       │   ├── taste-loop.md                      # 双向 Taste 进化与高信号 Compound Codify 协议
│       │   ├── resource-optimization.md           # 本地三通道调度与编译测试提速指南
│       │   └── sdlc-templates.md                  # 生命周期文档模板（PRD / SRS / Design Doc / arc42 / ADR / 测试计划 / 复盘）与图表选型
│       ├── scripts/
│       │   ├── diagram.py                         # 可编辑画图：GRAPH_DATA 校验、注入模板、从 HTML 取回数据
│       │   ├── capacity.py                        # 系统负载采样、三通道名额池、共享缓存与进程树托管
│       │   ├── guard.py / guard.sh                # 多平台确定性安全阻断与高内存重编译引流守卫
│       │   ├── route.py                           # 多平台技能路由钩子（按请求关键词路由到 discover/architect/uiux/dev/debug/test/review）
│       │   ├── ledger.py                          # 跨 /clear 任务切片账本与 .devkit/tasks.md 镜像同步
│       │   ├── review_board.py                    # 单文件 HTML 架构 + 原型双模评审与 Delta 生成器
│       │   ├── worker.py                          # 跨平台统一入口（PowerShell / POSIX，各平台渲染副本均调用它）
│       │   └── worker.sh                          # Claude 插件 Bash 入口（含 agy 查证档位解析）
│       └── skills/
│           ├── discover/SKILL.md                  # 01 · 需求调研与规格澄清
│           ├── architect/SKILL.md                 # 02 · 架构设计与 ADR / DAG 拆解
│           ├── uiux/
│           │   ├── SKILL.md                       # 03 · 前端 UI/UX 设计与视觉验收
│           │   └── references/web-ui-checklist.md #    └ AI Slop 校准与 Web 工程审计清单
│           ├── diagram/SKILL.md                   # 设计 · 离线可编辑 HTML 架构 / 部署 / 流程图
│           ├── dev/SKILL.md                       # 04 · TDD 开发实现与实证验收闭环
│           ├── debug/SKILL.md                     # 05 · 系统化 Bug 排查与根因修复
│           ├── test/
│           │   ├── SKILL.md                       # 06 · 全层测试（编译构建 / 单元测试 / 浏览器 E2E）
│           │   └── references/test-strategy.md    #    └ 三层验证策略与 Playwright 防 Flaky 规范
│           ├── review/
│           │   ├── SKILL.md                       # 07 · 五轴独立审查与高信噪比过滤
│           │   └── references/review-rubric.md    #    └ 置信度 ≥80 评分标尺与静默失败核查表
│           └── taste/SKILL.md                     # 演进 · 个人 Taste 学习、本地适配与校准提升
├── platforms/                        # 各平台模板：Antigravity 插件清单与钩子、Gemini CLI 扩展、Codex 钩子、通用规则 rules.md
├── tools/
│   └── devkit.py                     # 多平台渲染 / 安装 / 卸载工具
├── tests/
│   ├── eval_suite.py                 # 12-Factor 黄金评测：渐进式披露预算、Hooks 攻防矩阵、跨 Worktree 账本与开源隐私门禁
│   ├── smoke.py                      # 全技能清单、路由、查证降级与输入安全离线测试
│   ├── capacity_test.py              # 多进程并发排队、自调上限、双通道与进程树清理测试
│   ├── route_test.py                 # agent-worker 路由、冷却与中途交接离线测试
│   ├── skill_route_test.py           # 技能自动路由关键词离线测试
│   └── platform_test.py              # 6 平台钩子方言、渲染产物与幂等安装 / 卸载测试
├── LICENSE
└── README.md
```

---

## 离线测试

所有测试均使用临时 Git 仓库、Mock 桩脚本与固定负载读数，**不发起任何真实模型调用**：

```bash
# 如需指定特定 Bash 路径，可先设置 DEVKIT_BASH：
# export DEVKIT_BASH="/path/to/bash"

python -X utf8 tests/eval_suite.py
python -X utf8 tests/smoke.py
python -X utf8 tests/capacity_test.py
python -X utf8 tests/skill_route_test.py
python -X utf8 tests/platform_test.py

# 若本机 ~/.local/bin 已安装 agent-worker，可运行完整路由与交接测试：
python -X utf8 tests/route_test.py
```

---

## License

本项目采用 [MIT License](LICENSE) 开源许可。
