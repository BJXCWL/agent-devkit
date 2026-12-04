# Agent DevKit 工程理论与 Harness 架构设计

> **核心公式**：$\text{Production Agent} = \text{Model（概率推理大脑）} + \text{Harness（确定性软件脚手架）}$
>
> 当大模型生成代码的边际成本趋近于零，研发瓶颈便从 **「如何写出代码」** 转移到了 **「意图规约、上下文防衰减、异构交叉验证与本机资源确定性管控」**。`agent-devkit` 将业界前沿的 Agent 工程理论落地为一套轻量、零第三方依赖、同时适配 Claude Code / ZCode / Codex / Gemini CLI / Antigravity / DeepSeek Harness 的多平台工程套件。

---

## 一、六大理论支柱与落地映射

| 理论支柱 | 解决的核心失效模式 | `agent-devkit` 工程落点 |
| :--- | :--- | :--- |
| **1. Harness Engineering**<br>*(Guides × Sensors)* | 仅靠提示词劝导模型，上下文变长后频发越权改文件或裸跑重编译拖死宿主机 | **前馈 Guides**（8 个 SDLC 技能 + 5 层项目规则融合）+ **反馈 Sensors**（`hooks/hooks.json` + `guard.py` 确定性拦截层 + `capacity.py` 负载门禁） |
| **2. Context Engineering**<br>*(Progressive Disclosure)* | 一次性塞入全部规范与工具导致注意力稀释（Lost-in-the-Middle）与重复计费 | **三层渐进式披露**：L1 Frontmatter（~80 tokens 精准正负触发）→ L2 `SKILL.md`（< 90 行主干步骤）→ L3 `references/` 与可执行 `scripts/*.py`（常驻 0 token） |
| **3. Anti-Context-Rot Loop**<br>*(Fresh-Context / Ralph 模式)* | 多切片大需求在单一长会话内堆积数万字符日志，模型遗忘早期契约且不敢 `/clear` | **双落点任务切片账本（`ledger.py`）**：状态真源 + 项目内 `.devkit/tasks.md` 镜像（自动写入 `.git/info/exclude`），随时导出 **≤ 25 行续做胶囊** 跨 `/clear` 秒级接力 |
| **4. Orchestrator-Workers**<br>*(主会话主写 × 大块外派)* | 让昂贵的主控模型既做架构又搜全仓、改样板代码、吃上千行报错堆栈 | **主会话（Claude Code / Codex / Gemini 等任一平台）掌管意图、契约与终审，并亲手写已摸清的改动（约 5 个文件、300 行以内）**；摸底/看图走 `worker.sh evidence`（`agy`），大块、可并行或要长时间试错的编码走 `worker.sh implement`（派 Codex，交回前过 `.devkit-check` 自检闸门），强制 ≤ 30 行压缩回报 |
| **5. Adversarial Verification**<br>*(反「自己批改自己作业」)* | 同一上下文既写代码又自审，产生强烈确认偏误与静默吞错漏检 | **双阶对抗审查（`/devkit:review`）**：先过 **Stage 1 规格与越界门**，再以攻击者视角跑 **Stage 2 故障注入四问**，配合 `ocr` 与异构模型交叉挑刺 + 置信度 ≥ 80 降噪 |
| **6. Compound Engineering**<br>*(双向 Taste × 高信号复利)* | 每次踩坑随会话结束清零，或盲目往 `CLAUDE.md` 堆流水账造成新噪音 | **双向 Taste 校准**（学习个人品味 + 触红线时 Respect → Contrast → Co-Decide 抬升上限）+ **高信号 Compound Codify**（仅在返工 ≥ 2 次或查出隐式耦合时提议 1 行规则归档） |

---

## 二、分层架构图

```mermaid
flowchart TB
    subgraph HUMAN["人类高杠杆决策面 (Taste & Judgment)"]
        H1["意图与边界拍板<br/>(/devkit:discover)"]
        H2["架构取舍 & HTML 图文批注<br/>(/devkit:architect + /devkit:brief)"]
        H3["视觉原型悬停标注 & 原地改字<br/>(/devkit:uiux + /devkit:brief)"]
    end

    subgraph HARNESS["Agent DevKit 确定性脚手架 (Harness Layer)"]
        direction LR
        G["原生 Hooks 守卫<br/>guard.py (<25ms)<br/>阻断毁灭命令 / 重编译引流"]
        L["抗腐烂切片账本<br/>ledger.py + .devkit/tasks.md<br/>≤25行跨 /clear 续做胶囊"]
        C["三通道资源调度器<br/>capacity.py<br/>remote / normal / full 隔离<br/>共享缓存 + JVM/Node 限流"]
    end

    subgraph WORKERS["异构模型执行与独立验证池 (Multi-Model Pool)"]
        W1["主力编码与断点交接<br/>agent-worker<br/>Codex → Gemini · 自检闸门"]
        W2["多模态只读取证<br/>agy --mode plan<br/>Gemini 4 (截图/长文/调用链)"]
        W3["双阶独立对抗审查<br/>异构 --review（Codex / Gemini）<br/>Spec Gate → Skeptic 四问"]
    end

    HUMAN <-->|"精炼契约 / ≤15行 Delta 回传"| HARNESS
    HARNESS <-->|"6要素派工单 / ≤30行压缩回报"| WORKERS
```

---

## 三、关键设计取舍（Design Trade-offs）

1. **为什么把安全与资源规则下沉到 `hooks.json` + `guard.py`，而不是只写在 `SKILL.md`？**
   - 提示词属于**概率控制（Inferential Control）**，随对话轮次增加必然衰减；Hooks 属于**计算控制（Computational Control）**，在工具执行边界以退出码 `2` 确定性拦截，且平时占用 **0 上下文 Token**。
   - `guard.py` 专门剥离了 Heredoc 文本体再做语法扫描——派工单正文里写「禁止执行 `git reset --hard`、跑完 `mvn test`」绝不误触发拦截。

2. **为什么任务切片账本采用「状态目录 JSON + 项目内 `.devkit/tasks.md` + `.git/info/exclude`」双落点？**
   - 只存全局目录，开发者在 IDE 里看不见当前切片全景；直接落业务仓又容易弄脏 `git status`、污染 PR 或触发只读任务的指纹作废（退出码 `3`）。
   - 通过 `git rev-parse --git-common-dir` 与 `git rev-parse --git-path info/exclude`：同一仓库的多个并行 `git worktree` 天然共享同一份账本进度，IDE 里随时打开 `.devkit/tasks.md` 可读可查，而 Git 工作区保持 100% 干净。

3. **为什么坚持零第三方依赖（Python 标准库 + Bash）？**
   - 开发套件本身不能成为新的环境负担。无需 `npm install` 或 `pip install`，克隆即用，冷启动毫秒级，且离线回归套件（`smoke.py`、`capacity_test.py`、`route_test.py`、`eval_suite.py`）可在无网络环境下 100% 验证通过。
