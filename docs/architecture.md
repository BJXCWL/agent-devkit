# Agent DevKit 工程理论与 Harness 架构设计

> **核心公式**：$\text{Production Agent} = \text{Model（概率推理大脑）} + \text{Harness（确定性软件脚手架）}$
>
> 当大模型生成代码的边际成本趋近于零，研发瓶颈便从 **「如何写出代码」** 转移到了 **「意图规约、上下文防衰减、对抗式验证与本机资源确定性管控」**。`agent-devkit` 将业界前沿的 Agent 工程理论落地为一套轻量、零第三方依赖、同时适配 Claude Code / ZCode / Codex / Gemini CLI / Antigravity / DeepSeek Harness 的多平台单会话工程套件。

---

## 一、五大理论支柱与落地映射

| 理论支柱 | 解决的核心失效模式 | `agent-devkit` 工程落点 |
| :--- | :--- | :--- |
| **1. Harness Engineering**<br>*(Guides × Sensors)* | 仅靠提示词劝导模型，上下文变长后频发越权改文件或裸跑重编译拖死宿主机；同一类错反复出现 | **前馈 Guides**（9 个 SDLC / 画图 / Taste 技能 + 5 层项目规则融合）+ **反馈 Sensors**（`hooks/hooks.json` + `guard.py` 确定性拦截层 + `capacity.py` 负载门禁）；犯第二次就修外壳：检查 > 改结构 > 文字规则（`taste-loop.md` §4），规则文件保持「地图」体量（`/devkit:adapt` 体检） |
| **2. Context Engineering**<br>*(Progressive Disclosure)* | 一次性塞入全部规范与工具导致注意力稀释（Lost-in-the-Middle）与重复计费 | **三层渐进式披露**：L1 Frontmatter（~80 tokens 精准正负触发）→ L2 `SKILL.md`（< 90 行主干步骤）→ L3 `references/` 与可执行 `scripts/*.py`（常驻 0 token） |
| **3. Anti-Context-Rot Loop**<br>*(Fresh-Context / Ralph 模式)* | 多切片大需求在单一长会话内堆积数万字符日志，模型遗忘早期契约且不敢 `/clear` | **双落点任务切片账本（`ledger.py`）**：状态真源 + 项目内 `.devkit/tasks.md` 镜像（自动写入 `.git/info/exclude`），随时导出 **≤ 25 行续做胶囊**（含启动与验证命令）跨 `/clear` 秒级接力；上下文过半即换会话，验证通过才能标完成 |
| **4. Adversarial Verification**<br>*(反确认偏误自审)* | 顺着写代码思路扫一眼 diff，漏检边界条件与静默吞错 | **双阶对抗审查（`/devkit:review`）**：先过 **Stage 1 规格与越界门**，再以攻击者视角跑 **Stage 2 故障注入四问** + 置信度 ≥ 80 降噪；平台支持时交给只拿到 diff 与 AC 的全新上下文审查，超大 diff 先拆再审 |
| **5. Compound Engineering**<br>*(双向 Taste × 高信号复利)* | 每次踩坑随会话结束清零，或盲目往 `CLAUDE.md` 堆流水账造成新噪音 | **双向 Taste 校准**（学习个人品味 + 触红线时 Respect → Contrast → Co-Decide 抬升上限）+ **高信号 Compound Codify**（仅在返工 ≥ 2 次或查出隐式耦合时提议 1 行规则归档） |

---

## 二、分层架构图

```mermaid
flowchart TB
    subgraph HUMAN["人类高杠杆决策面 (Taste & Judgment)"]
        H1["业务口径与边界拍板<br/>(/devkit:discover)"]
        H2["架构自决记录：可否决、不必审批<br/>(/devkit:architect + /devkit:brief)"]
        H3["视觉原型悬停标注 & 原地改字<br/>(/devkit:uiux + /devkit:brief)"]
    end

    subgraph HARNESS["Agent DevKit 确定性脚手架 (Harness Layer)"]
        direction LR
        G["原生 Hooks 守卫<br/>guard.py (<25ms)<br/>阻断毁灭命令 / 重编译引流"]
        L["抗腐烂切片账本<br/>ledger.py + .devkit/tasks.md<br/>≤25行跨 /clear 续做胶囊"]
        C["双通道资源调度器<br/>capacity.py<br/>normal / full 隔离<br/>共享缓存 + JVM/Node 限流"]
    end

    subgraph AGENT["单会话端到端执行面 (Single-Session Execution)"]
        A1["探索、TDD 实现与回归验证<br/>(/devkit:dev / debug / test)"]
        A2["双阶对抗自审<br/>(/devkit:review)<br/>Spec Gate → Skeptic 四问"]
    end

    HUMAN <-->|"精炼契约 / ≤15行 Delta 回传"| HARNESS
    HARNESS <-->|"限流验证 / 切片账本 / 安全护栏"| AGENT
```

---

## 三、关键设计取舍（Design Trade-offs）

1. **为什么把安全与资源规则下沉到 `hooks.json` + `guard.py`，而不是只写在 `SKILL.md`？**
   - 提示词属于**概率控制（Inferential Control）**，随对话轮次增加必然衰减；Hooks 属于**计算控制（Computational Control）**，在工具执行边界以退出码 `2` 确定性拦截，且平时占用 **0 上下文 Token**。
   - `guard.py` 专门剥离了 Heredoc / Here-String 文本体再做语法扫描——注释或脚本文本里提及 `git reset --hard` 或 `mvn test` 绝不误触发拦截。

2. **为什么任务切片账本采用「状态目录 JSON + 项目内 `.devkit/tasks.md` + `.git/info/exclude`」双落点？**
   - 只存全局目录，开发者在 IDE 里看不见当前切片全景；直接落业务仓又容易弄脏 `git status` 或污染 PR。
   - 通过 `git rev-parse --git-common-dir` 与 `git rev-parse --git-path info/exclude`：同一仓库的多个并行 `git worktree` 天然共享同一份账本进度，IDE 里随时打开 `.devkit/tasks.md` 可读可查，而 Git 工作区保持 100% 干净。

3. **为什么坚持零第三方依赖（Python 标准库 + Bash）？**
   - 开发套件本身不能成为新的环境负担。无需 `npm install` 或 `pip install`，克隆即用，冷启动毫秒级，且离线回归套件（`smoke.py`、`capacity_test.py`、`skill_route_test.py`、`platform_test.py`、`eval_suite.py`）可在无网络环境下 100% 验证通过。

4. **为什么不学多角色 / 多子智能体编排（BMAD、GSD 式）？**
   - 交接文档和调度状态会把审核负担转回人身上；验证速度才是交付瓶颈。devkit 用单会话 + 账本胶囊解决上下文腐烂，只在审查时借用全新上下文做独立反驳。翻盘条件：单会话装不下一个切片成为常态。调研依据见 [2026-12-10 Vibe Coding 理论演进与开发套件调研](research/2026-12-10-vibe-coding-与开发套件调研.md)。

5. **为什么架构由 Agent 自决，业务才交给人？**
   - 人的稀缺资源是注意力，验证才是交付瓶颈。业务口径只有人知道，答错要返工；架构取舍可以用代码、实测和小样证伪，交给人拍板只是把 Agent 能做的判断转成人的阅读负担。
   - 防 Agent 自说自话靠结构而不是靠审批：立论 → 不带上下文的反方驳论 → 按证据与可逆性裁决（最多两轮，分歧时选更可逆的）→ 决策记录带翻盘条件。架构选择一旦带出用户可见的后果（延迟、可用性、成本、不可逆迁移），翻译成业务问题交人。规则见 `sdlc-templates.md` §0.5。
