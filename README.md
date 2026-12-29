<div align="center">

# Agent DevKit

**一套技能、护栏与执行引擎，同时跑在 Claude Code、ZCode、Codex、Gemini CLI、Antigravity 与 DeepSeek Harness 上的多平台 SDLC 全生命周期工程套件**

> **工程流程拉平下限，让你专注打磨独一无二的 Taste。**

每个人对产品与代码的 **Taste（品味与判断力）** 都是独一无二的，同样的 AI 编程工具在不同人手里往往效果悬殊。  
Agent DevKit 将 **7 阶段软件开发生命周期（SDLC）技能**、**确定性安全与资源护栏**、**跨 `/clear` 任务账本**与**本地验证限流调度**固化为标准工程流水线——帮你消除「会不会用 AI」的工程差距，让每个 Agent 会话都能端到端稳定交付，你只需聚焦于**审视与微调方案**。

[![Platforms](https://img.shields.io/badge/Platforms-Claude%20Code%20%7C%20ZCode%20%7C%20Codex%20%7C%20Gemini%20CLI%20%7C%20Antigravity%20%7C%20DeepSeek%20Harness-6366f1?style=flat-square)](#多平台支持)
[![SDLC Suite](https://img.shields.io/badge/SDLC-9%20Skills%20%2B%204%20Commands%20%2B%20Hooks-0ea5e9?style=flat-square)](#全生命周期技能矩阵)
[![Version](https://img.shields.io/badge/Version-0.8.3-10b981?style=flat-square)](plugins/devkit/.claude-plugin/plugin.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square)](LICENSE)

[工程理论白皮书](docs/architecture.md) · [业界调研](docs/research/2026-12-10-vibe-coding-与开发套件调研.md) · [设计理念](#设计理念与单会话闭环) · [多平台支持](#多平台支持) · [规则融合与 Taste 进化](#自有规则融合与双向-taste-进化) · [SDLC 全流程](#软件开发生命周期sdlc全流程) · [技能矩阵](#全生命周期技能矩阵) · [快速安装](#快速安装) · [离线测试](#离线测试)

</div>

---

## 设计理念与单会话闭环

### 1. 用工程标准消去差距，让人专注自己的 Taste

同样是打开 AI 编程助手写项目，为什么有人能稳定交付生产级系统，有人却陷入反复返工？差距往往不在模型能力，而在**是否具备完整的工程方法论**：需求有没有先定验收标准、架构有没有先做取舍、UI 有没有核对全状态、修 Bug 有没有先立复现测试、交付前有没有对抗自审。

- **DevKit 守住工程下限**：通过 7 个自动触发的 SDLC 技能（需求调研、架构设计、前端 UI/UX、开发实现、系统化 Debug、全层测试、对抗审查），把资深团队的研发纪律直接内置到每一次对话中，**抹平不同使用者的操作经验差距**。
- **单会话端到端闭环**：不做复杂耗时的跨模型派工与交接，当前会话直接完成摸底、设计、编码、验证与双阶自审；借助任务切片账本（`ledger`）跨 `/clear` 防上下文腐烂，借助本地双通道名额池（`capacity.py`）防多会话编译测试互相打爆机器。
- **人来决定业务，Agent 自决架构**：业务口径、范围、优先级和用户看得到的行为由你拍板；模块划分、技术选型、数据结构、性能手段等架构取舍由 Agent 先立论、再由不带上下文的反方驳论、按证据与可逆性裁决并写决策记录，你随时可以否决，但不必逐条批准（见 [`sdlc-templates.md`](plugins/devkit/references/sdlc-templates.md) §0.5）。

---

## 多平台支持

同一套 SDLC 技能、确定性护栏与执行引擎（本地验证名额池、任务账本、Taste 档案）在 6 个 Agent 平台上运行；**所有平台共享同一个状态目录**（`~/.local/state/agent-devkit`，从旧版升级时沿用已有的 `claude-devkit`），在同一台机器上混用多个平台也不会互相抢满 CPU / 内存或丢账本。

| 平台 | 安装方式 | 技能 | 自动路由钩子 | 安全护栏钩子 | 规则 / 上下文 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Claude Code** | 插件市场 `BJXCWL/agent-devkit` | `/devkit:*`（原生命名空间） | —（技能描述匹配） | 可选（`guard.sh`） | 项目 `CLAUDE.md` |
| **ZCode** | 同一插件市场（兼容 Claude 插件格式），或 `devkit.py install zcode` | `/devkit:*` 或 `devkit-*` | —（技能描述匹配） | — | `~/.zcode/AGENTS.md`（`--rules`） |
| **Codex** | `devkit.py install codex [--hooks] [--rules]` | `~/.codex/skills/devkit-*` | `UserPromptSubmit`（`--hooks`，需 `/hooks` 信任） | `PreToolUse` · `Bash` | `~/.codex/AGENTS.md`（`--rules`） |
| **Gemini CLI** | `devkit.py install gemini` | 扩展内 `devkit-*` | `BeforeAgent` | `BeforeTool` | 扩展 `GEMINI.md` |
| **Antigravity** | `devkit.py install antigravity` | 插件内 `devkit-*` | `PreInvocation` | `PreToolUse` | 插件 `rules/AGENTS.md` |
| **DeepSeek Harness** | `devkit.py install dsh` | `~/.dsh/skills/devkit-*` | 需 `hooks-claude-code` 桥接 | 同左 | 项目 `AGENTS.md` |

**怎么做到一份源码多平台**：

- **单一事实来源**：`plugins/devkit` 是规范源（Claude Code / ZCode 直接安装它）。[`tools/devkit.py`](tools/devkit.py) 为其他平台渲染副本：技能改名为 `devkit-*`、`${CLAUDE_PLUGIN_ROOT}` 换成实际安装路径、`bash worker.sh` 换成跨平台的 `python worker.py`、`/devkit:*` 命令转成同名技能。改技能只改规范源，重新 `install` / `sync` 即同步，不再手工维护分叉副本。
- **一份钩子脚本多种方言**：[`route.py`](plugins/devkit/scripts/route.py) 与 [`guard.py`](plugins/devkit/scripts/guard.py) 按 `--platform`（或载荷形状自动识别）输出各平台要求的格式：Claude / ZCode / Codex / DeepSeek Harness 走 `hookSpecificOutput` + 退出码 `2`，Gemini CLI 走 `BeforeAgent` / `BeforeTool`，Antigravity 走 camelCase 载荷与 `{"decision": ...}` JSON。护栏同时识别 `Bash`、`run_command`、`run_shell_command` 与 Codex argv 形式的命令。
- **跨平台执行入口**：[`worker.py`](plugins/devkit/scripts/worker.py) 解决 Windows PowerShell 下 `bash` 命中 WSL 的问题，统一封装 `doctor` / `status` / `verify` / `ledger` / `brief` / `clean`。
- **安装安全**：只覆盖带 `.agent-devkit.json` 标记的目录；同名但非本工具安装的技能默认跳过（`--force` 才覆盖）；改共享配置（Codex `hooks.json`、全局 `AGENTS.md`）必须显式加 `--hooks` / `--rules`，只增删自己的条目与标记块，并留 `.bak-agent-devkit` 备份；`--dry-run` 只打印不落盘；`uninstall` 原样撤回。

---

## 自有规则融合与双向 Taste 进化

真实团队和开发者往往已经有了一套 `CLAUDE.md`、`AGENTS.md`、`.claude/rules/`、验证脚本或领域 Skill。Agent DevKit 不搞「一刀切覆盖」，也不因为项目有零散规则就整体躺平，而是通过 [project-adapter.md](plugins/devkit/references/project-adapter.md)、[taste-loop.md](plugins/devkit/references/taste-loop.md) 与 [`/devkit:adapt`](plugins/devkit/commands/adapt.md) / [`/devkit:taste`](plugins/devkit/skills/taste/SKILL.md) 实现**按环节细粒度融合 + 双向 Taste 进化**：

### 1. 五层优先级 × 四种融合算子（无缝兼容自有规则）

按 **L0 安全与实证硬红线 > L1 项目 `CLAUDE.md`「devkit 适配」节 > L2 项目既有规则/脚本/领域 Skill（自动发现） > L3 个人全局规则与本地 `taste.md` > L4 DevKit 默认 SDLC 最佳实践** 逐环节合并：

- **覆盖（Override）**：用项目自有验证脚本（如 `.ai/verify.ps1`）、RFC 模板或既有设计系统 Skill 替换套件默认项。
- **叠加（Augment）**：保留套件能力并追加项目门禁（如审查叠加项目 `/code-review`，排查先过项目已知假线索目录），同类检查自动去重。
- **桥接（Hook）**：将团队工单入口、特定分支合并或归档验收挂接进 DevKit 生命周期。
- **禁用（Disable）**：明确关闭不适用的能力（如纯后端库禁用 `uiux` 与 E2E）。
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
| **前端产出千篇一律** | 脱离项目设计系统、遗漏空态/加载态/响应式与键盘可访问性 | **设计系统优先 + 视觉闭环**：`uiux` 盘点现有 Token、拆解设计稿、组件隔离交付与 Web 工程审计 |
| **修 Bug 靠猜、越修越乱** | 看一眼报错就打补丁，反复试错污染上下文还引入回归 | **系统化调试铁律**：`debug` 强制先写失败复现测试、验证根因再最小修复，连续两次未定位即触发假设熔断 |
| **多会话并发打满本机** | 多个 Agent 会话同时跑编译/单测/E2E，CPU 内存飙满或长会话上下文腐烂 | **双通道本地名额池 + 抗腐烂账本**：`capacity.py` 实时采样负载动态限流并回收子进程树；`ledger.py` 生成 ≤25 行跨 `/clear` 续做胶囊 |

> **项目适配而不是让路**：流程由套件统一负责，项目只在自己的 `CLAUDE.md` 里写一节「devkit 适配」，填各环节的命令、审核门和产物位置（验证脚本、审查档位、合并验收、汇报格式等）。技能跑到对应环节就按项目写的执行，没写的用套件默认做法。格式见 [`plugins/devkit/references/project-adapter.md`](plugins/devkit/references/project-adapter.md)。

---

## 软件开发生命周期（SDLC）全流程

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/sdlc-workflow-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/sdlc-workflow-light.png">
  <img alt="Agent DevKit SDLC 全生命周期工程架构" src="docs/assets/sdlc-workflow-light.png">
</picture>

---

## 全生命周期技能矩阵

插件内置 **9 个自动触发技能（7 阶段 SDLC + 可编辑画图 + Taste 进化）** 与 **4 个运维评审命令（Commands）**。直接用自然语言提出对应诉求即可自动匹配（Claude Code / ZCode 靠技能描述匹配；Codex、Gemini CLI、Antigravity 另有 `route.py` 钩子按关键词提示），也可随时通过斜杠命令显式调用：

| 阶段 | 技能 / 命令 | 触发方式 | 核心最佳实践（融合业界标杆） | 关键产出物 | 底层工具 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **01 · 需求调研** | [`/devkit:discover`](plugins/devkit/skills/discover/SKILL.md) | 自动 / 手动 | **Spec-Kit / BMAD / Brainstorming**：项目宪章对齐、分级深度、先给 2–3 思路 + 3–5 问聚焦澄清 | 范围边界、核心旅程、可验证 AC 契约 | 只读代码检索与素材核对 |
| **02 · 架构设计** | [`/devkit:architect`](plugins/devkit/skills/architect/SKILL.md) | 自动 / 手动 | **Plan Before Code + ADR + DAG Tasks**：先锁类型/不变量契约、核心机制一机制一图、≥2 方案权衡 | 核心机制图、ADR 方案对比、DAG 原子任务 | `worker.sh ledger` + `worker.sh brief` |
| **03 · 前端 UI/UX** | [`/devkit:uiux`](plugins/devkit/skills/uiux/SKILL.md) | 自动 / 手动 | **OJO / Frontend-Design / Impeccable / Vercel Guidelines**：先定形再编码、AI Slop 自检、OKLCH/Tinted Neutrals、A11y 与表单红线（含 [审计清单](plugins/devkit/skills/uiux/references/web-ui-checklist.md)） | Token 契约、6 状态矩阵、组件隔离实现与视觉审计 | `worker.sh brief` + `worker.sh verify` |
| **04 · 开发实现** | [`/devkit:dev`](plugins/devkit/skills/dev/SKILL.md) | 自动 / 手动 | **Superpowers TDD + Verification Before Completion**：失败测试先行、单写者纪律、最终版本实证验收 | 工作区改动、切片账本与实测证据 | `worker.sh ledger` + `worker.sh verify` |
| **05 · Bug 排查** | [`/devkit:debug`](plugins/devkit/skills/debug/SKILL.md) | 自动 / 手动 | **Systematic Debugging + Silent Failure Hunter**：最小复现先行、静默吞错排查、二次失败熔断与防复发总结 | 失败复现用例、根因结论、最小修复与回归测试 | `worker.sh verify` + `worker.sh ledger fact` |
| **06 · 全层测试** | [`/devkit:test`](plugins/devkit/skills/test/SKILL.md) | 自动 / 手动 | **三层验证金字塔 + Playwright / `webapp-testing`**：编译/类型/构建闸门 → 单 worker 限流单测 → 自动化浏览器 E2E（语义定位、禁 `waitForTimeout`、控制台/网络零报错监听、截图取证，含 [测试规范](plugins/devkit/skills/test/references/test-strategy.md)） | 三层实测命令与退出码报告、E2E 截图/Trace 证据、补写用例 | `worker.sh verify`（定向/全量双通道） |
| **07 · 对抗审查** | [`/devkit:review`](plugins/devkit/skills/review/SKILL.md) | 自动 / 手动 | **三阶正交审查 + Confidence ≥ 80**：Stage 1 规格门 + Stage 2 静默失败/对抗破防 + Stage 3 按需第一性原理 100 倍/砍半审视，防空转刹车与双栏分治（含 [评分标尺](plugins/devkit/skills/review/references/review-rubric.md)） | `P0 / P1` 硬问题 + 高杠杆破框/砍半建议 + 编号整改清单 | 只读 diff 核查 + `worker.sh verify` |
| **演进 · Taste 教练** | [`/devkit:taste`](plugins/devkit/skills/taste/SKILL.md) | 自动 / 手动 | **双向 Taste 协同进化**：从真实拍板与纠偏中沉淀本地 Taste 档案，并用 Respect → Contrast → Co-Decide 对照业界标杆校准提升（含 [进化协议](plugins/devkit/references/taste-loop.md)） | 私有 `taste.md` 偏好档案、盲区校准报告与精简建议 | 本地状态档案 + `worker.sh status` |
| **设计 · 可编辑画图** | [`/devkit:diagram`](plugins/devkit/skills/diagram/SKILL.md) | 自动 / 手动 | **模板与数据分离 + C4 分层**：AI 只写 `GRAPH_DATA` JSON，`diagram.py` 校验（重叠、越界、悬空连线、主题）后注入固定编辑器模板；按 [生命周期文档模板](plugins/devkit/references/sdlc-templates.md) §3.5 为上下文 / 容器 / 部署 / 泳道选图 | 100% 离线的 `.html`：拖拽节点与分组、拖角改大小、双击改字换色、连线、撤销、Ctrl+S 覆盖保存、导出 2x PNG / SVG | `python scripts/diagram.py build \| validate \| extract` |
| **运维 · 可视化评审** | [`/devkit:brief`](plugins/devkit/commands/brief.md) | 手动 | 生成零依赖单文件 HTML 评审台：技术架构图节点/连线直标 + 涂鸦 + 导出 `.excalidraw`；HTML 交互原型悬停标组件、框区域、原地改文案 | 一键复制精简 Delta 修订包（省 90% 上下文，零常驻内存） | `worker.sh brief <plan\|prototype\|demo>` |
| **运维 · 规则融合** | [`/devkit:adapt`](plugins/devkit/commands/adapt.md) | 手动 | 只读盘点仓库已有 `CLAUDE.md` / 规则 / 脚本与技能，识别冲突与重复 | ≤ 15 行最小 `## devkit 适配` 建议草稿（含覆盖/叠加/桥接/禁用） | 只读扫描（未经确认不改文件） |
| **运维 · 环境诊断** | [`/devkit:doctor`](plugins/devkit/commands/doctor.md) | 手动 | 零模型调用的一键健康检查 | 宿主平台、Git/Python、本地 CLI、护栏状态 | `worker.sh doctor` |
| **运维 · 名额观测** | [`/devkit:status`](plugins/devkit/commands/status.md) | 手动 | 跨会话实时任务与最近验证可信复用检查 | 活动/排队任务、自调上限、负载读数、Git 验证指纹 | `worker.sh status` |

---

## 每项需求的场景与跨会话跟踪

按[场景、复用与待定事项](plugins/devkit/references/requirement-coverage.md)核对正常与边界结果、已有能力和历史问题。用 `python plugins/devkit/scripts/worker.py ledger pending` 查看当前项目未决项。切换目标或清空切片保留待定记录，`status`、`capsule` 提醒续查。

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

### 4. 首检与日常使用

安装完成后，在任意 Git 仓库内执行环境诊断（Claude Code / ZCode 插件用 `/devkit:doctor`、`/devkit:status`；其他平台直接让 Agent 调用 `devkit-doctor` / `devkit-status` 技能，或运行 `python <运行时目录>/scripts/worker.py doctor`）：

```bash
# 1. 检查宿主平台、本地 CLI、工作区与护栏状态（不消耗模型调用）
/devkit:doctor

# 2. 查看跨会话、跨平台共享的本地验证名额池与本目录最近一次验证记录
/devkit:status
```

---

## 生命周期文档模板与可编辑画图

- **文档模板**（[`sdlc-templates.md`](plugins/devkit/references/sdlc-templates.md)）：开篇先定写法——参照航空受控英语 ASD-STE100 做到「80% 达标」（短句、一句一事、主动语态、一个概念一个名字），并给出「文字 → 图 → 评审页 → 一次性交互演示页」的表达形式阶梯；然后是业界标准骨架，按 S / M / L / 事故四档规模裁剪——需求：轻量 PRD、SRS（ISO/IEC/IEEE 29148）；设计：Google 式 Design Doc / RFC、arc42 十二节、软件设计说明（IEEE 1016 视点）、MADR 格式 ADR、C4 分层图表选型；测试：测试计划与完成报告（ISO/IEC/IEEE 29119-3）；发布运维：发布说明、无责复盘（Google SRE）、Runbook。`discover` / `architect` / `test` 在项目没有自有模板时按它出文档，项目「devkit 适配」节指定的模板优先。
- **可编辑画图**（[`/devkit:diagram`](plugins/devkit/skills/diagram/SKILL.md)）：编辑器逻辑固化在 [`assets/diagram-editor.html`](plugins/devkit/assets/diagram-editor.html)，每次画图 AI 只生成结构化 JSON：

```bash
python plugins/devkit/scripts/diagram.py demo -o demo.html                  # 先看内置示例
python plugins/devkit/scripts/diagram.py build arch.json -o arch.html       # 校验 + 注入
python plugins/devkit/scripts/diagram.py extract arch.html -o arch.json     # 取回人工改过的最新数据再迭代
```

---

## 底层执行引擎

### 动态执行名额池与本地资源调度（`capacity.py`）

针对多会话并发下「编译测试卡顿、内存换页雪崩」等痛点，所有平台、所有会话共享 `~/.local/state/agent-devkit`（或 `$XDG_STATE_HOME/agent-devkit`；旧版 `claude-devkit` 目录已存在时沿用）下的双通道调度器，直接读取系统级实时 CPU、内存占比与**剩余可用物理内存（`avail_gb`）**（完整提速清单见 [resource-optimization.md](plugins/devkit/references/resource-optimization.md)）：

| 机制 | 设计细节 |
| :--- | :--- |
| **双通道隔离** | **`normal`（本地定向编译/单测）** 与 **`full`（全量测试/E2E）** 彻底隔离：长耗时全量回归走独立单槽，不阻塞短验证也不拉低动态上限 |
| **前台零卡顿降优** | 本地 `verify` 编译/测试默认以 `BELOW_NORMAL` 后台优先级运行（`DEVKIT_PRIORITY` 可调）：机器空闲仍吃满多核全速编译，前台 IDE / 终端 / 浏览器随时零卡顿抢占 |
| **防换页雪崩 & 常驻内存护栏** | 实时检查剩余可用物理内存 `avail_gb`（定向 ≥ `1.5/2.5 GB`、全量 ≥ `3.0 GB`）；自动为 Node 设 `--max-old-space-size=3072`、为 Maven/Gradle 设 `-Xmx2048m` 并关闭常驻 Gradle Daemon；可用内存 < `4 GB` 时 `/devkit:status` 自动提示 Top 5 内存占用进程，配合 `worker.sh clean [--apply]` 清理过期状态 |
| **多 Worktree 自动共享构建缓存** | 经 `git rev-parse --git-common-dir` 识别同一主仓库，自动跨 worktree 共享 `CARGO_TARGET_DIR`、`GOCACHE`、`CCACHE`/`SCCACHE`、`uv`/`pip`/`ruff`、`npm`/`yarn` 缓存（默认开启，`DEVKIT_SHARED_CACHE=0` 可关） |
| **弹性配核（Elastic Budget）** | 当前独占本地构建时自动分配 `2–6` 核全速编译；检测到多会话并发构建时自动收缩为 `1` 核，兼顾单任务速度与多会话吞吐 |
| **自学习并发上限** | 并发 `N` 个本地构建导致过载时自动下调学习上限至 `N`；在上限处长期空闲时逐步回升至硬件上限 |
| **嵌套验证复用 & 进程树回收** | 活动任务内部触发 `verify` 时通过 `DEVKIT_ACTIVE_JOB` 防死锁复用；子进程组托管确保任务结束或中断时自动回收整棵派生进程树 |
| **测试并发安全限流** | 对 `jest`（`--runInBand`）、`vitest`（`--maxWorkers=1`）、`playwright`（`--workers=1`）注入单 worker 限流（保留用户显式覆盖），防止单测拉起数十个进程打爆内存 |

---

## 环境要求

| 依赖 | 级别 | 说明 |
| :--- | :---: | :--- |
| **Bash** | Claude / ZCode 必需 | Claude 插件入口 `worker.sh` 需要；Windows 下用 Git Bash（`DEVKIT_BASH` / `DEVKIT_GIT_BASH` 可显式指定）。其他平台走 `worker.py`，不直接依赖 Bash |
| **Python 3.10+** | 必需 | 驱动 `capacity.py` 负载采样、文件锁排队、账本与多平台渲染同步 |
| **Git** | 必需 | 工作区状态探测、Worktree 隔离与验证前后提交版本指纹 |
| **Agent 平台** | 必需（任一） | Claude Code、ZCode、Codex、Gemini CLI、Antigravity 或 DeepSeek Harness |

---

## 环境变量配置

<details>
<summary><strong>展开查看全部可调环境变量</strong></summary>

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEVKIT_PLATFORM` | 自动识别 | 显式指定宿主平台：`claude` / `zcode` / `codex` / `gemini` / `antigravity` / `dsh`（影响钩子输出方言） |
| `DEVKIT_ROUTE` | `on` | 设 `off` 关闭自动技能路由提示 |
| `DEVKIT_STATE_DIR` | 见下 | 显式指定共享状态目录（名额池、账本、验证记录、Taste） |
| `DEVKIT_GUARD` | `enforce` | 原生 Hooks 确定性护栏模式：`enforce`（阻断毁灭命令 + 高内存重编译引流；Antigravity 另禁写 `.py` 与跑 devkit 安装/同步，以防透明加密软件把它写出的文件加密）/ `strict` / `warn` / `off` |
| `DEVKIT_MAX_SLOTS` | 动态计算 | 强制覆盖本地定向构建/测试并发名额上限（正整数） |
| `DEVKIT_BUILD_JOBS` | 弹性（空闲 2–6 / 并发 1） | 强制覆盖单次本地编译并发线程数（注入 `CMAKE`/`CTEST`/`CARGO`/`RAYON`） |
| `DEVKIT_PRIORITY` | `below_normal` | 本地构建/测试进程优先级：`below_normal`（不卡前台）/ `idle` / `normal` |
| `DEVKIT_MIN_AVAIL_GB` | `1.5` / `2.5` / `3.0` | 本地构建启动所需的最低剩余可用物理内存（GB），防止磁盘换页卡死 |
| `DEVKIT_NODE_MEM_MB` | `3072`（全量 `4096`） | 未配置 `NODE_OPTIONS` 时自动注入的 `--max-old-space-size` 上限（MB） |
| `DEVKIT_JVM_MEM_MB` | `2048`（全量 `3072`） | 未配置 `-Xmx` 时自动注入 `MAVEN_OPTS`/`GRADLE_OPTS` 的堆上限（MB），Gradle 默认禁常驻守护进程 |
| `DEVKIT_SHARED_CACHE` | `1`（开启） | 自动跨 Git worktree 共享多进程安全构建与包缓存；设 `0` 可关闭 |
| `DEVKIT_RAMP_SECONDS` | `15` | 新任务启动后的负载观察缓冲时长（秒） |
| `DEVKIT_WAIT_SECONDS` | `120` | 等待执行名额的最大超时时长（秒） |
| `DEVKIT_TASK` | — | 绑定到任务切片账本的任务号（如 `T-01`），自动累计验证耗时 |
| `DEVKIT_SESSION` | 宿主会话 ID | 会话显示名，展示于 `/devkit:status` |
| `DEVKIT_BASH` | 自动探测 | 显式指定 Bash 可执行路径 |
| `XDG_STATE_HOME` | `~/.local/state` | 插件状态文件根路径（锁文件、负载缓存与验证证明位于 `agent-devkit/` 子目录，旧版 `claude-devkit/` 已存在时沿用） |

</details>

---

## 目录结构

```text
agent-devkit/
├── .claude-plugin/
│   └── marketplace.json              # Claude Code / ZCode 插件市场清单
├── docs/
│   ├── architecture.md               # Agent Harness 工程理论与架构设计白皮书
│   └── assets/
│       ├── sdlc-workflow-light.png   # SDLC 全流程工程架构图（浅色主题）
│       └── sdlc-workflow-dark.png    # SDLC 全流程工程架构图（暗色主题）
├── plugins/
│   └── devkit/
│       ├── .claude-plugin/
│       │   └── plugin.json           # devkit 插件元信息
│       ├── hooks/
│       │   └── hooks.json            # SessionStart 宿主同步注册
│       ├── commands/
│       │   ├── adapt.md                           # /devkit:adapt 扫描已有规则并生成最小适配草稿
│       │   ├── brief.md                           # /devkit:brief 生成架构 + 原型单文件 HTML 评审台
│       │   ├── doctor.md                          # /devkit:doctor 环境与工作区诊断
│       │   └── status.md                          # /devkit:status 名额池、切片账本与验证记录
│       ├── assets/
│       │   └── diagram-editor.html                # 离线可编辑架构图编辑器模板（模板与数据分离）
│       ├── references/
│       │   ├── project-adapter.md                 # 项目 CLAUDE.md「devkit 适配」五层融合规范
│       │   ├── taste-loop.md                      # 双向 Taste 进化与高信号 Compound Codify 协议
│       │   ├── resource-optimization.md           # 本地双通道调度与编译测试提速指南
│       │   └── sdlc-templates.md                  # 生命周期文档模板与图表选型
│       ├── scripts/
│       │   ├── diagram.py                         # 可编辑画图：GRAPH_DATA 校验、注入模板、从 HTML 取回数据
│       │   ├── capacity.py                        # 系统负载采样、双通道名额池、共享缓存与进程树托管
│       │   ├── guard.py / guard.sh                # 多平台确定性安全阻断与高内存重编译引流守卫
│       │   ├── route.py                           # 多平台技能路由钩子
│       │   ├── ledger.py                          # 跨 /clear 任务切片账本与 .devkit/tasks.md 镜像同步
│       │   ├── review_board.py                    # 单文件 HTML 架构 + 原型双模评审与 Delta 生成器
│       │   ├── worker.py                          # 跨平台统一入口（PowerShell / POSIX）
│       │   └── worker.sh                          # Claude 插件 Bash 入口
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
│           │   ├── SKILL.md                       # 07 · 五轴对抗审查与高信噪比过滤
│           │   └── references/review-rubric.md    #    └ 置信度 ≥80 评分标尺与静默失败核查表
│           └── taste/SKILL.md                     # 演进 · 个人 Taste 学习、本地适配与校准提升
├── platforms/                        # 各平台模板：Antigravity 插件清单与钩子、Gemini CLI 扩展、Codex 钩子、通用规则 rules.md
├── tools/
│   └── devkit.py                     # 多平台渲染 / 安装 / 同步 / 卸载工具
├── tests/
│   ├── eval_suite.py                 # 黄金评测：渐进式披露预算、Hooks 攻防矩阵、跨 Worktree 账本与开源隐私门禁
│   ├── smoke.py                      # 全技能清单、护栏、验证与输入安全离线测试
│   ├── capacity_test.py              # 多进程并发排队、自调上限、双通道与进程树清理测试
│   ├── skill_route_test.py           # 技能自动路由关键词离线测试
│   └── platform_test.py              # 6 平台钩子方言、渲染产物与幂等安装 / 同步 / 卸载测试
├── LICENSE
└── README.md
```

---

## 离线测试

所有测试均使用临时 Git 仓库、Mock 桩脚本与固定负载读数，**不发起任何真实模型调用**：

```bash
python -X utf8 tests/eval_suite.py
python -X utf8 tests/smoke.py
python -X utf8 tests/capacity_test.py
python -X utf8 tests/skill_route_test.py
python -X utf8 tests/platform_test.py
```

---

## License

本项目采用 [MIT License](LICENSE) 开源许可。
