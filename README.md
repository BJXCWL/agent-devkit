# Claude DevKit

[![Claude Code Plugin](https://img.shields.io/badge/Claude%20Code-Plugin-6366f1?style=flat-square)](https://code.claude.com)
[![Platform](https://img.shields.io/badge/Platform-Windows%20(Git%20Bash)-0078d4?style=flat-square)](#环境要求)
[![Version](https://img.shields.io/badge/Version-0.3.0--win.8-10b981?style=flat-square)](plugins/devkit/.claude-plugin/plugin.json)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=flat-square)](LICENSE)

面向 **Windows 原生环境（Git Bash）** 的 Claude Code 多会话协同开发工作流插件。

在 Claude Code 会话中形成**「规划与验收 → 派工实现 → 限流验证 → 独立审查」**闭环：Claude 负责定方案、设验收标准与读 diff 验收；代码实现、只读查证与构建测试统一接入跨会话动态执行名额池，避免多会话并发把本机 CPU / 内存打满。

---

## 核心特性

- **自动触发与规则退让**：在 Git 仓库中提出开发或代码审查需求时自动激活 `dev` / `review` 技能；若目标项目已在 `CLAUDE.md` 中定义了自有开发/审查流程，插件自动退让并优先遵守项目规则。
- **跨会话动态执行名额池**：直接通过 Windows Win32 API（`GetSystemTimes`、`GlobalMemoryStatusEx`）采样实时 CPU 与内存负载，结合自学习并发上限与独立全量验证通道，动态决定放行或排队。
- **进程树级资源回收与默认限流**：通过 Windows Job Object（`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`）托管子进程，任务结束或中断时自动清理整棵进程树；执行 `jest` / `vitest` / `playwright` 时自动注入单 worker 限流参数（不覆盖用户显式传入的并发参数）。
- **多执行者按额度调度与交接**：经 `agent-worker` 按配额在 Codex、Kimi、DeepSeek、Gemini 间自动选择执行者，中途额度耗尽自动生成交接单续做；独立代码审查默认委托 `open-code-review`（`ocr`）。
- **只读查证与智能降级**：查证阶段优先调用 Antigravity CLI（`agy --mode plan`，支持设计稿与截图）；未安装或 Gemini 处于额度冷却期时自动平滑降级到 `agent-worker --plan`，全程只读。

---

## 工作流总览

```mermaid
flowchart LR
    U["用户需求 / 审查请求"] --> C["Claude Code\n方案制定 & 验收标准"]
    C --> Pool["共享动态执行名额池\ncapacity.py (Win32 API)"]
    Pool --> Impl["代码实现\nagent-worker (Codex / Kimi / DeepSeek / Gemini)"]
    Pool --> Evid["只读查证\nagy (--mode plan) / agent-worker --plan"]
    Pool --> Ver["构建与测试验证\nverify (常规 / 全量双通道)"]
    Impl --> Rev["独立审查 & Diff 验收\nClaude + open-code-review (ocr)"]
    Evid --> C
    Ver --> Rev
    Rev --> Done["交付工作区改动 & 验证报告"]
```

---

## 快速安装

### 方式一：通过 GitHub Marketplace 安装（推荐）

在 Claude Code 会话中依次执行：

```bash
/plugin marketplace add BJXCWL/claude-devkit
/plugin install devkit@claude-devkit
```

### 方式二：从本地克隆安装（开发调试）

```bash
git clone https://github.com/BJXCWL/claude-devkit.git
```

在 Claude Code 会话中添加本地路径并安装：

```bash
/plugin marketplace add ./claude-devkit
/plugin install devkit@claude-devkit
```

### 更新与卸载

```bash
# 更新市场索引与插件（终端或 Claude Code 中执行）
claude plugin marketplace update claude-devkit
claude plugin update devkit@claude-devkit

# 在当前会话中热重载插件
/reload-plugins

# 卸载插件
claude plugin uninstall devkit@claude-devkit
```

---

## 环境要求

| 依赖 | 级别 | 说明 |
| :--- | :---: | :--- |
| **Windows + Git Bash** | 必需 | 原生运行环境，无需 WSL；若 `PATH` 中优先命中 WSL bash，请设置 `DEVKIT_BASH` |
| **Python 3.10+** | 必需 | 驱动 `capacity.py` 负载采样、文件锁排队与 Job Object 进程管理 |
| **Git** | 必需 | 读取工作区基线与提交版本指纹 |
| **Claude Code** | 必需 | 插件宿主环境 |
| **`agent-worker`** | 推荐 | 负责多模型代码实现、续做、交接与 `--plan` / `--review` 路由（位于 `PATH` 中） |
| **`agy`（Antigravity CLI）** | 可选 | 提供只读查证与截图/设计稿分析；未安装时自动回退至 `agent-worker --plan` |
| **`ocr`（open-code-review）** | 可选 | 提供独立代码审查意见 |

安装完成后，建议在目标 Git 仓库内先执行 `/devkit:doctor` 检查全部 CLI 与执行者就绪状态。

---

## 技能与命令

| 名称 | 类型 | 触发方式 | 用途 |
| :--- | :--- | :--- | :--- |
| `dev`（`/devkit:dev`） | Skill | 自动触发 / 手动调用 | 在无自有流程规范的 Git 仓库中执行完整开发闭环：定验收条件 → 只读查证 → 派工实现 → 限流测试 → 读 diff 独立验收 |
| `review`（`/devkit:review`） | Skill | 自动触发 / 手动调用 | 针对当前工作区、指定提交或分支做独立代码审查，核查回归、边界条件与测试证据 |
| `/devkit:doctor` | Command | 手动调用 | 检查 `git`、`python`、`claude`、`codex`、`agent-worker`、`kimi`、`ocr`、`agy`、可用模型档位与当前 Git 工作区状态（不消耗模型调用） |
| `/devkit:status` | Command | 手动调用 | 查看当前运行中与排队中的跨会话任务、动态名额上限、实时主机负载以及当前目录最近一次验证记录 |

---

## 动态执行名额机制

所有 Claude Code 会话共享位于 `%USERPROFILE%\.local\state\claude-devkit`（或 `$XDG_STATE_HOME/claude-devkit`）的状态目录与锁文件，按以下规则动态准入：

| 机制 | 默认策略 |
| :--- | :--- |
| **硬件上限** | 运行时自动计算 `max(1, min(逻辑线程数 ÷ 4, 内存 GB ÷ 6))`（例如 16 线程、32 GB 内存对应上限 `4`） |
| **自调上限** | 同时运行 `N` 个任务导致过载时，自动将学习上限降至 `N`；在上限处主机长期空闲（CPU < 50% 且内存 < 65%）时逐步回升，最高不超过硬件上限 |
| **准入阈值** | 空闲状态（0 任务）：CPU < 90% 且内存 < 85% 放行；已有运行任务：需 CPU < 75% 且内存 < 80% 才允许追加 |
| **启动缓冲** | 每次新任务启动后默认等待 `15s`，待其负载反映到系统读数后再评估下一个并发任务 |
| **全量验证通道** | 含 `-Full` / `--full` 或全量验证脚本的任务进入独立全量通道（并发 `1`），不抢占常规短任务名额，也不拉低常规通道学习上限 |
| **嵌套验证复用** | 已持有名额的任务内部触发 `verify` 时，通过 `DEVKIT_ACTIVE_JOB` 自动复用外层名额，避免死锁 |
| **等待超时** | 超过默认 `120s` 仍未获得名额时返回退出码 `75`，由会话报告等待原因而不做紧密重试 |

---

## 环境变量配置

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `DEVKIT_MAX_SLOTS` | 动态计算 | 强制覆盖硬件并发名额上限（正整数） |
| `DEVKIT_RAMP_SECONDS` | `15` | 新任务启动后的负载观察缓冲时长（秒） |
| `DEVKIT_WAIT_SECONDS` | `120` | 等待执行名额的最长超时时间（秒） |
| `DEVKIT_TASK` | — | 传递给 `agent-worker` 的任务编号（如 `T-01`） |
| `DEVKIT_RESUME` | — | 传递给 `agent-worker --resume` 的原会话 ID，用于返工续做 |
| `DEVKIT_EXECUTOR` | `auto` | 指定执行者：`auto` / `codex` / `kimi` / `deepseek` / `gemini`（审查另支持 `ocr`） |
| `DEVKIT_MODEL` | `default` | 指定模型档位（`quick` / `default` / `deep` / `visual`）或具体模型 ID |
| `DEVKIT_AGY_MODEL` | `default` | 指定 `agy` 查证档位（`quick` / `default` / `deep`）或具体模型 ID；模型列表缓存 24 小时 |
| `DEVKIT_SESSION` | `$CLAUDE_CODE_SESSION_ID` | 会话显示标识，展示于 `/devkit:status` |
| `DEVKIT_BASH` | 自动探测 | 显式指定 Git Bash 路径（例如 `C:\Program Files\Git\bin\bash.exe`） |
| `AGENT_WORKER_ROOT` | `$XDG_STATE_HOME/agent-worker` | `agent-worker` 运行记录与冷却状态文件（`_quota.json`）所在目录 |
| `XDG_STATE_HOME` | `~/.local/state` | 插件状态文件根路径（名额锁、负载缓存、最近验证证明均保存在 `claude-devkit/` 子目录下） |

---

## 目录结构

```text
claude-devkit/
├── .claude-plugin/
│   └── marketplace.json           # Claude Code 插件市场清单
├── plugins/
│   └── devkit/
│       ├── .claude-plugin/
│       │   └── plugin.json        # devkit 插件元信息
│       ├── commands/
│       │   ├── doctor.md          # /devkit:doctor 环境与模型诊断命令
│       │   └── status.md          # /devkit:status 名额池与验证记录命令
│       ├── scripts/
│       │   ├── capacity.py        # Win32 负载采样、动态名额准入与进程树托管
│       │   └── worker.sh          # 插件统一入口脚本（doctor / status / verify / implement / evidence）
│       └── skills/
│           ├── dev/SKILL.md       # 开发闭环自动触发技能
│           └── review/SKILL.md    # 独立代码审查自动触发技能
├── tests/
│   ├── smoke.py                   # 插件清单、路由、查证降级与输入安全离线冒烟测试
│   ├── capacity_test.py           # 多进程并发排队、自调上限、双通道与进程树清理单元测试
│   └── route_test.py              # agent-worker 路由、冷却与交接离线测试（需本地已安装 agent-worker）
├── LICENSE
└── README.md
```

---

## 离线测试

所有测试均使用临时目录、Mock 桩脚本与固定负载读数，**不会实际发起任何模型 API 调用**。

```bash
# 若系统 PATH 优先命中了 WSL 的 bash，先指向 Git Bash：
# export DEVKIT_BASH="C:/Program Files/Git/bin/bash.exe"

python -X utf8 tests/smoke.py
python -X utf8 tests/capacity_test.py

# 若本机 ~/.local/bin 已安装 agent-worker，可额外运行路由测试：
python -X utf8 tests/route_test.py
```

---

## License

本项目基于 [MIT License](LICENSE) 开源。
