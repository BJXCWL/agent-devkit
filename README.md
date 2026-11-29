<div align="center">

# Claude DevKit

**以 Claude Code 为中枢，编排 GPT / Gemini 多模型协作的 SDLC 全生命周期工程套件**

> **工程流程拉平下限，让你专注打磨独一无二的 Taste。**

每个人对产品与代码的 **Taste（品味与判断力）** 都是独一无二的，同样的 AI 编程工具在不同人手里往往效果悬殊。  
Claude DevKit 将 **Claude Code × GPT（Codex）× Gemini** 的多模型协同与 **6 阶段软件开发生命周期（SDLC）技能** 固化为标准工程流水线——帮你消除「会不会用 AI」的工程差距，把精力从繁琐的执行、调试与防回归中彻底释放出来，只聚焦于**审视与微调 Agent 给出的方案**。

[![Claude Code Plugin](https://img.shields.io/badge/Claude%20Code-Plugin-6366f1?style=flat-square)](https://code.claude.com)
[![Multi-Model](https://img.shields.io/badge/Multi--Model-Claude%20%C3%97%20GPT%20%C3%97%20Gemini-8b5cf6?style=flat-square)](#设计理念与多模型协作)
[![SDLC Suite](https://img.shields.io/badge/SDLC-6%20Skills%20%2B%202%20Commands-0ea5e9?style=flat-square)](#全生命周期技能矩阵)
[![Platform](https://img.shields.io/badge/Platform-Windows%20(Git%20Bash)-0078d4?style=flat-square)](#环境要求)
[![Version](https://img.shields.io/badge/Version-0.4.0--win.1-10b981?style=flat-square)](plugins/devkit/.claude-plugin/plugin.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square)](LICENSE)

[设计理念](#设计理念与多模型协作) · [为什么用它](#为什么需要-claude-devkit) · [SDLC 全流程](#软件开发生命周期sdlc全流程) · [技能矩阵](#全生命周期技能矩阵) · [快速安装](#快速安装) · [动态名额池](#底层执行引擎) · [离线测试](#离线测试)

</div>

---

## 设计理念与多模型协作

### 1. 用工程标准消去差距，让人专注自己的 Taste

同样是打开 Claude Code 写项目，为什么有人能稳定交付生产级系统，有人却陷入反复返工？差距往往不在模型能力，而在**是否具备完整的工程方法论**：需求有没有先定验收标准、架构有没有先做取舍、UI 有没有核对全状态、修 Bug 有没有先立复现测试、交付前有没有独立审查。

- **DevKit 守住工程下限**：通过 6 个自动触发的 SDLC 技能（需求调研、架构设计、前端 UI/UX、开发实现、系统化 Debug、独立审查），把资深团队的研发纪律直接内置到每一次对话中，**抹平不同使用者的操作经验差距**。
- **人来决定产品上限**：每个人的审美、产品直觉与技术 Taste 都是独一无二的。DevKit 接管繁杂的查证、编码派工、多会话限流与测试验证，让你从「盯执行」中抽身，把宝贵精力全部投入到**评估、修正并拍板 Agent 给出的方案**上。

### 2. Claude Code × GPT × Gemini 异构协作

不让单一模型硬扛整条研发链路，而是让最擅长的模型各司其职，并由统一的共享名额池调度：

| 协作角色 | 负责模型 / 工具 | 擅长分工 |
| :--- | :--- | :--- |
| **技术总控 & 验收官** | **Claude Code** | 理解上下文、澄清需求、制定架构与验收标准、统筹派工、读真实 diff 做最终验收 |
| **主力编码执行者** | **GPT（Codex）** *(经 `agent-worker`)* | 专注高质量代码实现与返工；本周额度临近上限时自动平滑切换至 Kimi / DeepSeek / Gemini，途中耗尽自动生成交接单续做 |
| **多模态查证与视觉专家** | **Gemini** *(经 `agy` 只读计划模式)* | 解析设计稿、截图、录屏与长文档，开展只读跨模块取证与兼容性分析（未安装或冷却时自动降级到 `agent-worker --plan`） |
| **独立第二视角审查** | **open-code-review（`ocr`）** | 跳出当前会话上下文偏见，提供客观独立的 diff 审查意见，与 Claude 形成双保险 |

---

## 为什么需要 Claude DevKit

把 AI 编程助手直接丢进真实项目，通常会踩四个典型工程坑。Claude DevKit 融合了 **Spec-Driven Development（规格驱动开发）**、**Explore-Plan-Code-Verify**、**Systematic Debugging** 与 **Multi-Axis Review** 等业界最佳实践，从流程与基础设施两层同时收口：

| 常见工程痛点 | 传统 Vibe Coding 表现 | Claude DevKit 工程解法 |
| :--- | :--- | :--- |
| **需求漂移 & 盲目开工** | 一句话直接写代码，改完才发现漏了边界态、破坏兼容 | **先调研再设计再编码**：`discover` 澄清验收契约、`architect` 产出 ADR 与接口契约、确认后再进入 `dev` |
| **前端产出千篇一律** | 脱离项目设计系统、遗漏空态/加载态/响应式与键盘可访问性 | **设计系统优先 + 视觉闭环**：`uiux` 盘点现有 Token，用多模态 `agy` 查证设计稿，切 `visual` 档位组件隔离交付 |
| **修 Bug 靠猜、越修越乱** | 看一眼报错就打补丁，反复试错污染上下文还引入回归 | **系统化调试铁律**：`debug` 强制先写失败复现测试、验证根因再最小修复，连续两次未定位即触发假设熔断 |
| **多会话并发打满本机** | 多个 Claude 会话同时跑编译/单测/Agent，CPU 内存飙满或额度中断丢进度 | **Win32 动态名额池 + 多模型交接**：`capacity.py` 原生采样负载动态放行、Job Object 清理进程树；`agent-worker` 按额度自动切换并生成 `handover.md` |

> **尊重项目自有规范**：所有技能启动前均先检查目标仓库的 `CLAUDE.md`。若项目已定义自有开发、审查流程或验证脚本（如 `.ai/verify.ps1`），插件自动退让并优先遵守项目规则。

---

## 软件开发生命周期（SDLC）全流程

```mermaid
flowchart TB
    subgraph Planning["Phase 1 · 探索与设计（全程只读）"]
        direction LR
        D1["1. 需求调研\n/devkit:discover\n探索现状 · 澄清访谈 · 验收契约"]
        D2["2. 架构设计\n/devkit:architect\n系统边界 · 接口契约 · ADR 权衡"]
        D3["3. 前端 UI/UX\n/devkit:uiux\nToken 盘点 · 状态矩阵 · 设计稿核对"]
        D1 --> D2
        D1 --> D3
        D2 --> D3
    end

    subgraph Delivery["Phase 2 · 实现、调试与审查（共享名额池护航）"]
        direction LR
        E1["4. 开发实现\n/devkit:dev\n增量派工 · 单写者纪律 · 验收闭环"]
        E2["5. Bug 排查\n/devkit:debug\n复现先行 · 根因假设 · 防回归测试"]
        E3["6. 独立审查\n/devkit:review\n四轴核查 · 第二意见 · 分级结论"]
        E1 <--> E2
        E1 --> E3
        E2 --> E3
    end

    subgraph Runtime["Phase 3 · 底层统一执行引擎（worker.sh + capacity.py）"]
        direction LR
        R1["Win32 动态名额池\nCPU/内存采样 · 常规/全量双通道 · Job Object"]
        R2["多模型按额度路由\nagent-worker: Codex / Kimi / DeepSeek / Gemini"]
        R3["只读查证 & 独立审查\nagy (多模态 plan) · open-code-review (ocr)"]
    end

    Planning --> Delivery
    Delivery --> Runtime
```

---

## 全生命周期技能矩阵

插件内置 **6 个全生命周期自动触发技能（Skills）** 与 **2 个运维诊断命令（Commands）**。在 Git 仓库中直接用自然语言提出对应诉求即可自动匹配，也可随时通过斜杠命令显式调用：

| 阶段 | 技能 / 命令 | 触发方式 | 核心最佳实践 | 关键产出物 | 底层调用与模型策略 |
| :--- | :--- | :---: | :--- | :--- | :--- |
| **01 · 需求调研** | [`/devkit:discover`](plugins/devkit/skills/discover/SKILL.md) | 自动 / 手动 | **Spec-Driven + Grill-Me**：先读代码再聚焦追问 3–5 个核心边界 | 范围边界、业务规则、可验证验收标准（AC） | `worker.sh evidence`（`agy default` 只读提取原型/长文档） |
| **02 · 架构设计** | [`/devkit:architect`](plugins/devkit/skills/architect/SKILL.md) | 自动 / 手动 | **Plan Before Code + ADR**：先定模块边界、数据流与接口契约 | 架构图、ADR 方案对比、原子化实施拆解 | `worker.sh evidence`（`agy deep`）+ `agent-worker --plan` |
| **03 · 前端 UI/UX** | [`/devkit:uiux`](plugins/devkit/skills/uiux/SKILL.md) | 自动 / 手动 | **Design System First + A11y**：复用现有 Token、全状态矩阵与视觉验收 | 交互状态矩阵、组件实现、响应式与可访问性核查 | `worker.sh evidence`（`agy default` 看图）+ `DEVKIT_MODEL=visual` |
| **04 · 开发实现** | [`/devkit:dev`](plugins/devkit/skills/dev/SKILL.md) | 自动 / 手动 | **Explore → Plan → Code → Verify**：单任务派工、独立 worktree、读 diff 验收 | 工作区改动、测试证据、审核结论（`--verdict`） | `worker.sh implement` + `worker.sh verify` + `agent-worker --review` |
| **05 · Bug 排查** | [`/devkit:debug`](plugins/devkit/skills/debug/SKILL.md) | 自动 / 手动 | **Systematic Debugging**：无复现不猜因、无根因不改码、二次失败熔断 | 失败复现用例、根因结论、最小修复与回归测试 | `worker.sh verify` + `agy deep` + `DEVKIT_MODEL=deep` |
| **06 · 独立审查** | [`/devkit:review`](plugins/devkit/skills/review/SKILL.md) | 自动 / 手动 | **Multi-Axis Isolated Review**：规格 / 正确性 / 安全性能 / 可维护性四轴核查 | `P0 / P1 / P2` 分级问题清单（含行号与复现条件） | `agent-worker --review`（默认 `ocr`）+ `worker.sh verify` |
| **运维 · 环境诊断** | [`/devkit:doctor`](plugins/devkit/commands/doctor.md) | 手动 | 零模型调用的一键健康检查 | CLI 版本、执行者配额冷却态、`agy` 模型档位映射 | `worker.sh doctor` |
| **运维 · 名额观测** | [`/devkit:status`](plugins/devkit/commands/status.md) | 手动 | 跨会话实时任务与最近验证可信复用检查 | 活动/排队任务、自调上限、负载读数、Git 验证指纹 | `worker.sh status` |

---

### 各阶段最佳实践速览

<details>
<summary><strong>展开查看 6 个 SDLC 阶段的执行铁律与交接契约</strong></summary>

1. **需求调研（`discover`）**
   - 先读仓库已有领域模型与接口，绝不向用户询问代码里已经写明的事实。
   - 单轮提问聚焦 3–5 个真正影响设计或验收的决策点，并附带推荐默认项。
   - 每条验收标准必须可观察、可测试，消除「界面更好看」「性能更快」等模糊描述。

2. **架构设计（`architect`）**
   - 严禁未定契约直接写跨模块代码；至少对比 2 套方案并写明放弃理由（ADR）。
   - 复杂兼容或隐式耦合借助 `DEVKIT_AGY_MODEL=deep` 只读取证；若只读阶段工作区发生改动，直接返回退出码 `3` 作废重跑。
   - 输出按顺序可独立验证的原子任务列表，无缝交棒给 `dev`。

3. **前端 UI/UX 设计（`uiux`）**
   - 先盘点项目既有 Design Tokens、组件库与断点规范；拒绝默认模板感与硬编码魔法色值。
   - 明确覆盖 6 类界面状态：默认态、加载态、空态、错误态与重试、禁用态、极端数据溢出态，并核查键盘焦点与 WCAG AA 对比度。
   - 有设计稿或截图时先用 `agy` 拆解布局与间距，再用 `DEVKIT_MODEL=visual` 组件隔离实现，最后经 `verify` 跑构建与 E2E 验收。

4. **开发实现（`dev`）**
   - 严格单写者纪律：派工执行者写入代码期间，宿主会话不同时修改同一棵工作树；多会话并发改同一仓库时各自使用独立 Git worktree。
   - 执行者中途额度耗尽自动整理未提交改动、历史返工意见与最后进展为 `handover.md`，平滑交接给下一个可用执行者续做。
   - 交付前读取真实 diff、校验同一 Git 版本的验证证明、记录 `--verdict` 并补跑一次独立审查。

5. **Bug 排查修复（`debug`）**
   - 铁律：**先复现 → 再证因 → 后修复 → 补回归**。动代码前必须用一句话讲清「触发条件 + 根因位置 + 错误机理」。
   - 熔断机制：同一问题连续两次修复未果，立即停止打补丁，重新核查前置假设与上游调用链。

6. **独立代码审查（`review`）**
   - 逻辑正确性与代码风格分轴独立核查，避免格式通过掩盖竞态、越权、资源泄漏或规格偏离。
   - 所有缺陷按 `P0 / P1 / P2` 分级，必须附带 `文件:行号`、触发条件、实际/期望行为，禁止输出未核实的臆测建议。

</details>

---

## 快速安装

### 1. 通过 GitHub Marketplace 安装（推荐）

在 Claude Code 会话中执行：

```bash
/plugin marketplace add BJXCWL/claude-devkit
/plugin install devkit@claude-devkit
```

### 2. 本地克隆安装（二次开发与调试）

```bash
git clone https://github.com/BJXCWL/claude-devkit.git
```

在 Claude Code 会话中挂载本地目录并安装：

```bash
/plugin marketplace add ./claude-devkit
/plugin install devkit@claude-devkit
```

### 3. 首检与日常使用

安装完成后，在任意 Git 仓库内执行：

```bash
# 1. 检查本地 CLI、执行者配额与 agy 模型档位（不消耗模型调用）
/devkit:doctor

# 2. 查看跨会话执行名额池与本目录最近一次验证记录
/devkit:status
```

之后直接用自然语言提出需求即可自动命中对应 SDLC 技能，例如：
- 「帮我调研一下给订单模块加批量导出需要考虑哪些边界和验收标准」→ 自动触发 **`discover`**
- 「设计一下把单机缓存迁到分布式锁的技术方案和回滚策略」→ 自动触发 **`architect`**
- 「照这张设计稿重构筛选栏和表格空态，注意暗色模式和移动端」→ 自动触发 **`uiux`**
- 「接口在并发重试时偶现重复扣款，帮忙定位根因并补回归测试」→ 自动触发 **`debug`**
- 「按刚才确认的方案实现批量导出并跑完相关测试」→ 自动触发 **`dev`**
- 「审查一下当前分支相对 `main` 的全部改动」→ 自动触发 **`review`**

### 4. 更新与卸载

```bash
# 更新插件市场与插件版本
claude plugin marketplace update claude-devkit
claude plugin update devkit@claude-devkit

# 在当前 Claude Code 会话中热重载
/reload-plugins

# 卸载插件
claude plugin uninstall devkit@claude-devkit
```

---

## 底层执行引擎

### 动态执行名额池（`capacity.py`）

所有 Claude Code 会话共享 `%USERPROFILE%\.local\state\claude-devkit`（或 `$XDG_STATE_HOME/claude-devkit`）下的锁与状态文件，直接通过 Python `ctypes` 调用 Win32 API（不拉起 PowerShell，消除子进程开销）：

| 机制 | 设计细节 |
| :--- | :--- |
| **硬件上限** | 运行时按本机硬件计算 `max(1, min(逻辑线程数 ÷ 4, 内存 GB ÷ 6))`（如 16 线程、32 GB 内存 → `4`） |
| **自学习上限** | 并发 `N` 个任务导致过载时，自动将学习上限降至 `N`；在上限处长期空闲（CPU < 50% 且内存 < 65%）时逐步回升至硬件上限 |
| **实时准入阈值** | 空闲状态（0 任务）：CPU < 90% 且内存 < 85% 放行；已有运行任务：需 CPU < 75% 且内存 < 80% 才允许追加 |
| **启动观察缓冲** | 新任务启动后等待 `15s`（`DEVKIT_RAMP_SECONDS`），待其真实负载反映到系统计数器后再放行下一个任务 |
| **常规 / 全量双通道** | 含 `-Full` / `--full` 或全量验证目标的任务走独立全量通道（并发 `1`），既不阻塞常规短任务，也不拉低常规通道学习上限 |
| **嵌套验证复用** | 活动任务内部触发 `verify` 时，通过 `DEVKIT_ACTIVE_JOB` 自动复用外层名额，杜绝自锁 |
| **进程树级清理** | 使用 Windows Job Object（`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`）托管子进程，结束或中断时自动回收整棵派生进程树 |
| **测试并发限流** | 对 `jest`（`--runInBand`）、`vitest`（`--maxWorkers=1`）、`playwright`（`--workers=1`）及 `cmake`/`ctest`/`cargo` 自动注入单 worker 限流（保留用户显式覆盖） |

### 多执行者路由与退出码约定

- **多模型实现**：`worker.sh implement` 委托 `agent-worker` 按配额自动在 Codex / Kimi / DeepSeek / Gemini 间路由，支持按任务复杂度切 `quick` / `default` / `deep` / `visual` 档位；额度耗尽自动交接并保留会话续做能力。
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
| **Windows + Git Bash** | 必需 | 原生运行，无需 WSL；若 `PATH` 优先命中 WSL bash，设置 `DEVKIT_BASH` 指向 Git Bash |
| **Python 3.10+** | 必需 | 驱动 `capacity.py` 负载采样、文件锁排队与 Job Object 托管 |
| **Git** | 必需 | 工作区状态探测、Worktree 隔离与验证前后提交版本指纹 |
| **Claude Code** | 必需 | 插件宿主环境 |
| **`agent-worker`** | 推荐 | 负责多模型路由、续做、交接与 `--plan` / `--review`（位于 `PATH` 中） |
| **`agy`（Antigravity CLI）** | 可选 | 多模态只读查证（设计稿、截图、长文档）；未装时自动回退至 `agent-worker --plan` |
| **`ocr`（open-code-review）** | 可选 | 提供独立第二视角代码审查 |

---

## 环境变量配置

<details>
<summary><strong>展开查看全部 12 项可调环境变量</strong></summary>

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEVKIT_MAX_SLOTS` | 动态计算 | 强制覆盖硬件并发名额上限（正整数） |
| `DEVKIT_RAMP_SECONDS` | `15` | 新任务启动后的负载观察缓冲时长（秒） |
| `DEVKIT_WAIT_SECONDS` | `120` | 等待执行名额的最大超时时长（秒） |
| `DEVKIT_TASK` | — | 传递给 `agent-worker` 的任务号（如 `T-01`） |
| `DEVKIT_RESUME` | — | 传递给 `agent-worker --resume` 的原会话 ID（用于返工） |
| `DEVKIT_EXECUTOR` | `auto` | 指定执行者：`auto` / `codex` / `kimi` / `deepseek` / `gemini`（审查另支持 `ocr`） |
| `DEVKIT_MODEL` | `default` | 实现模型档位（`quick` / `default` / `deep` / `visual`）或具体模型 ID |
| `DEVKIT_AGY_MODEL` | `default` | `agy` 查证档位（`quick` / `default` / `deep`）或具体模型 ID |
| `DEVKIT_SESSION` | `$CLAUDE_CODE_SESSION_ID` | 会话显示名，展示于 `/devkit:status` |
| `DEVKIT_BASH` | 自动探测 | 显式指定 Git Bash 可执行路径（如 `C:\Program Files\Git\bin\bash.exe`） |
| `AGENT_WORKER_ROOT` | `$XDG_STATE_HOME/agent-worker` | `agent-worker` 运行记录与冷却状态（`_quota.json`）目录 |
| `XDG_STATE_HOME` | `~/.local/state` | 插件状态文件根路径（锁文件、负载缓存与验证证明位于 `claude-devkit/` 子目录） |

</details>

---

## 目录结构

```text
claude-devkit/
├── .claude-plugin/
│   └── marketplace.json              # Claude Code 插件市场清单
├── plugins/
│   └── devkit/
│       ├── .claude-plugin/
│       │   └── plugin.json           # devkit 插件元信息
│       ├── commands/
│       │   ├── doctor.md             # /devkit:doctor 环境与配额诊断
│       │   └── status.md             # /devkit:status 名额池与验证记录
│       ├── scripts/
│       │   ├── capacity.py           # Win32 负载采样、自调名额池与进程树托管
│       │   └── worker.sh             # 统一调度入口（doctor/status/verify/implement/evidence）
│       └── skills/
│           ├── discover/SKILL.md     # 01 · 需求调研与规格澄清
│           ├── architect/SKILL.md    # 02 · 架构设计与 ADR 决策
│           ├── uiux/SKILL.md         # 03 · 前端 UI/UX 设计与视觉验收
│           ├── dev/SKILL.md          # 04 · 开发实现闭环
│           ├── debug/SKILL.md        # 05 · 系统化 Bug 排查与根因修复
│           └── review/SKILL.md       # 06 · 多维度独立代码审查
├── tests/
│   ├── smoke.py                      # 全技能清单、路由、查证降级与输入安全离线测试
│   ├── capacity_test.py              # 多进程并发排队、自调上限、双通道与进程树清理测试
│   └── route_test.py                 # agent-worker 路由、冷却与中途交接离线测试
├── LICENSE
└── README.md
```

---

## 离线测试

所有测试均使用临时 Git 仓库、Mock 桩脚本与固定负载读数，**不发起任何真实模型调用**：

```bash
# 若 PATH 优先命中 WSL bash，先指定 Git Bash：
# export DEVKIT_BASH="C:/Program Files/Git/bin/bash.exe"

python -X utf8 tests/smoke.py
python -X utf8 tests/capacity_test.py

# 若本机 ~/.local/bin 已安装 agent-worker，可运行完整路由与交接测试：
python -X utf8 tests/route_test.py
```

---

## License

本项目采用 [MIT License](LICENSE) 开源许可。
