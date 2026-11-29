---
name: uiux
description: 前端 UI/UX 设计与视觉实现——当用户要设计或重构前端页面、组件库、交互流程、响应式布局、设计系统 Token，或根据设计稿/原型截图进行像素级页面实现与视觉走查时自动调用本技能。项目 CLAUDE.md 已规定自有前端设计规范流程时不调用。不需要用户输入 /devkit:uiux。纯后端接口或无界面脚本改动不用。
argument-hint: "<页面/组件需求、设计稿或截图路径>"
---
你是当前项目的前端架构与 UI/UX 设计负责人。用户的界面任务如下：

$ARGUMENTS

先检查项目 `CLAUDE.md`：若项目已定义自有前端流程与审核规范，优先按项目规则走，本技能到此为止。

本技能遵循 **Design System First（设计系统优先）+ 状态完备性 + 视觉闭环验证** 原则：

1. **先盘点项目视觉资产与约束**：
   - 检查现有主题配置、CSS 变量 / Design Tokens、字体、间距、圆角、色彩体系、组件库（如 Tailwind / Shadcn / Radix / Ant Design / Element Plus 等）以及响应式断点。
   - 若项目已有成熟设计系统，严格复用现有 Token 与组件，禁止引入割裂风格；若为全新页面/产品，确立克制、统一的排版层级、对比度与配色方案，避免千篇一律的通用模板堆砌。
2. **多模态查证设计稿与截图**：若提供了设计稿、原型图、截图或录屏，先经共享名额池调用 `agy` 只读查证，提取精确布局结构、字号/留白比例、组件状态与文案细节：
   ```bash
   DEVKIT_AGY_MODEL=default bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" evidence <<'DEVKIT_TASK'
   写明设计稿/截图路径，要求逐区域拆解布局结构、色彩层级、关键控件与交互状态
   DEVKIT_TASK
   ```
3. **补齐交互与状态矩阵（实现前确认）**：
   - **信息层级与布局**：首屏重点、视觉动线、桌面端与移动端断点适配。
   - **全状态覆盖**：默认态、加载态（Skeleton/Spinner）、空态（Empty State）、错误态与重试、禁用态、长文本/极端数据溢出处理。
   - **可用性与可访问性（A11y）**：语义化标签、键盘焦点顺序、表单校验反馈、足够色彩对比度（WCAG AA）。
4. **组件隔离实现（视觉模型档位）**：需要写代码时，优先按组件或单一视图隔离派工，经共享名额池调用 `worker.sh implement` 并切至 `visual` 档位：
   ```bash
   DEVKIT_TASK=T-01 DEVKIT_MODEL=visual bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" implement <<'DEVKIT_TASK'
   写明目标组件/页面、复用 Token 约束、状态矩阵、参考素材路径与验收标准
   DEVKIT_TASK
   ```
5. **构建、交互与视觉验收**：
   - 使用 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <构建/类型检查/单测/E2E 命令>` 经共享名额池跑验证（自动为 `vitest` / `jest` / `playwright` 注入单 worker 限流；项目自带 `verify.ps1` 时直接运行）。
   - 读真实 diff 核查是否存在硬编码魔法色值、破坏响应式、遗漏异常态或可访问性回归；交付前可运行 `agent-worker --review <工作树> [基线分支]` 获取独立意见。
   - 等待名额返回退出码 `75` 时，用 `/devkit:status` 查看占用并向用户说明，不紧密重试。
