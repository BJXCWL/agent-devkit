---
description: 生成单文件交互式 HTML 评审工作台（技术架构方案 + 交互原型双模标注、原地改字 Diff、导出 .excalidraw 与精简 Delta 修订包）
argument-hint: "[plan | prototype <html路径> | demo]"
---
你正在为用户生成 **单文件 HTML 方案与原型评审台**（零常驻进程、离线可用），让人在 30 秒内看懂方案、直接改字/标图/标原型，并一键复制精简 Delta 反馈给 Agent。

### 文字精炼硬约束（生成输入前必须遵守）
- **一句话目标** ≤ 45 字，直说业务结果与核心约束。
- **方案权衡卡**：2–3 个方案，每个方案摘要 1 句话，标清 `effort`（工作量）/ `gain`（收益）/ `reversibility`（可逆性）。
- **架构图**：≤ 12 个节点，每个节点 `label` ≤ 10 字、`sub` ≤ 10 字，连线标签 ≤ 8 字，绝不塞长句。
- **验收标准（AC）与原子任务**：每条严格 1 句话（≤ 30 字），拒绝冗长散文。

### 三种生成入口（按需选用）

1. **架构/方案评审（或「架构 + 原型」双 Tab 合体）**：
   - 将当前讨论的精简方案写为临时 JSON（如 `.devkit-plan.json`，含 `title`、`goal`、`options`、`diagram.nodes/edges`、`items`），调用：
     ```bash
     bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" brief plan .devkit-plan.json -o .devkit-review.html --open
     # 若同时产出了 HTML 交互原型，加 --prototype <原型.html> 自动生成双 Tab 工作台：
     bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" brief plan .devkit-plan.json --prototype prototype.html -o .devkit-review.html --open
     ```
2. **已有 HTML 原型注入零侵入标注浮层**：
   - 给 `uiux` 或 `agent-worker` 生成的任意静态/交互 HTML 原型一键挂上「交互 / 标组件 / 框区域 / 改文案 / 复制 Delta」浮动工具条：
     ```bash
     bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" brief prototype <原型.html> --title "<页面名>" -o .devkit-proto-review.html --open
     ```
3. **体验交互示例**：
   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" brief demo -o .devkit-demo.html --open
   ```

生成后向用户返回 HTML 路径，提示：在浏览器中改字、点节点/组件插图钉批注或框选区域后，点击右上角 **「复制 Delta 修订包」** 粘贴回来即可（绝不贴回整份 HTML，节省额度）；若反馈中体现出稳定的长期偏好，按 `${CLAUDE_PLUGIN_ROOT}/references/taste-loop.md` 询问是否沉淀至本地 `taste.md`。
