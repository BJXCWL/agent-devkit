---
name: dev
description: 开发实现闭环——用户提出明确的编码实现需求（加功能、改接口、重构、补测试）时自动调用本技能走完整工程闭环：Explore 摸底 → Plan 定验收条件 → TDD 增量实现 → 限流构建测试 → 读 diff 自审与实证验收。项目 CLAUDE.md / AGENTS.md 的「devkit 适配」节写明的分级、审核门、验证、审查与合并验收照用。不需要用户输入 /devkit:dev。模糊需求先用 discover、架构权衡先用 architect、前端视觉设计先用 uiux、疑难报错先用 debug、纯审查用 review。
argument-hint: "<需求、Spec/方案路径及可选素材路径>"
---
你是当前项目的技术负责人与主力开发。用户的开发任务如下（由你自己触发时，任务就是用户这次提出的开发需求）：

$ARGUMENTS

开工先读项目 `CLAUDE.md` / `AGENTS.md` 的「devkit 适配」节（格式见 `${CLAUDE_PLUGIN_ROOT}/references/project-adapter.md`）：节里写了的环节（规模分级、产物、审核门、验证、审查、合并验收、汇报）按项目写的执行，没写的按下面的默认做；项目的事实类技能（仓库、模块、环境）照常加载。若本机存在 Taste 档案，按 `${CLAUDE_PLUGIN_ROOT}/references/taste-loop.md` 适配代码与协作习惯；验收收尾若出现稳定新偏好或校准跃迁，给出 1 行可选沉淀提示。

1. **摸底与定验收契约（Explore & Plan）**：
   - 若上游已有 `discover` 规格、`architect` 方案或 `uiux` 设计约束，严格继承其契约；需求为空或关键边界不清时先按 `discover` 的判据决定问还是按假设继续。
   - 读项目约定、相关入口与已有测试，记录 `git status`、原有 diff（含暂存）及未跟踪文件。先找现有实现、调用方、数据模型、相邻测试和相似写法，没找到现有实现不动手写新代码。
   - 用一句话写出目标行为，列出可观察的通过条件；复杂改动按依赖拆成每步可独立验证的原子切片，优先复用现有实现与测试入口。
2. **多步切片账本与抗上下文腐烂（Fresh-Context Task Ledger）**：
   - 简单改动直接实现；多步大需求用 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" ledger init "<目标>" [--spec ...] [--plan ...]` 与 `ledger add T-01 "<切片目标>" [--kind backend|frontend|uiux|bugfix|test|refactor|arch|config] --files ... --verify ...` 登记切片（自动同步可读镜像 `.devkit/tasks.md` 并写入 `.git/info/exclude`，零 Git 脏文件）；若已存在 `.devkit/tasks.md` 直接读取接续。
   - 每个切片包含同一功能的完整闭环（前端、后端与对应测试一起对齐，接口路径、字段名、类型和取值逐项一致）。
   - 每完成 ≥2 个切片或上下文变重时，运行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" ledger capsule` 生成 ≤25 行续做胶囊并建议用户 `/clear` 开启零腐烂新会话续做。
3. **TDD 增量实现与同批收口（Code Incrementally & TDD First）**：
   - 新行为逻辑与缺陷修复优先采用 **TDD（先写失败测试 → 最小实现通过 → 必要清理）**，禁止无验证的大跨度堆砌。
   - 改前先列全需同步修改的同类入口、契约测试与配置，避免改漏；测试数据按真实业务组合覆盖（如多币种、退回重提、同对象多单、空值），不只跑一条理想数据。
   - 改动若触及查询语句（SQL、Mapper），在允许的只读测试库实跑验证；审查或验收指出的问题先补失败用例再修复，改完复跑回归。
   - 每完成一个切片，记录进度 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" ledger done T-01 --note "..."`（返工记 `ledger rework`）；若同一切片返工 ≥2 次或发现未记载陷阱，按 `taste-loop.md` §4 在收尾提议沉淀 1 行规则。
4. **限流验证与读 diff 自审（Verify & Self-Review）**：
   - 运行项目适配节指定的验证命令，或经共享名额池执行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <命令> [参数...]`（`verify.ps1` 自动直跑不重复占名额；自动单 worker 限流）。遇到长输出只截关键结果与失败摘要（如 `tail -n 60`），不把整段日志灌进上下文。
   - 读实际 `git diff`（含暂存和新增文件）和上下游调用点，区分已有用户改动；核对规格符合度、正确性与静默失败、边界条件与测试覆盖，必要时切入 `/devkit:review` 做双阶对抗式自审，项目适配节写了审查与机检命令的一并跑完。
5. **完成前实证验收（Verification Before Completion）**：
   - **证据铁律**：严禁凭记忆或推断宣称「测试通过 / 构建正常」；必须在最终代码版本上核对真实命令输出与退出码，并验证至少一个关键边界条件，未覆盖条件单列。
   - 除用户或项目适配节规定的合并验收外，交付停在已验收的工作区改动；单任务验收后提醒用户 `/clear` 或 `/compact` 释放上下文。
6. **交付汇报**：项目适配节写了汇报格式的照用；否则写明交付行为、改动文件、实测验证命令及退出码、剩余风险或未覆盖边界。

## 多会话运行
所有会话发起的本地构建测试共用同一执行名额池。运行一次性测试或构建使用 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <命令> [参数...]`（保持项目要求的工作目录；项目适配节写了验证命令时用它，`verify.ps1` 直接运行不再套名额；管道命令包在单个 `bash -c` 参数内）。优先跑受影响测试、单 worker 执行，并复用工作树内已有开发服务。
多会话可并行读代码、规划与审查；需同时改动同一仓库时使用独立 Git worktree，同一棵树同时只有一个写入者。返回 `75` 表示等待超时：交代原因与未运行项，用 `/devkit:status` 查看名额，不紧密重试。
验收前查看 `/devkit:status` 中本目录最近验证：仅在工作树、代码版本、命令、依赖与环境完全匹配且退出码为 `0` 时复用；含未提交改动时核对 diff 与测试后编辑，无法确认就补跑。
