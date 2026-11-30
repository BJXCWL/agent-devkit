---
name: diagram
description: 离线可编辑 HTML 架构图——用户要画架构图、系统拓扑、C4 上下文/容器/组件图、部署图、业务流程或泳道图，且需要双击用浏览器打开后拖拽节点、改字换色、加连线、再保存或导出 PNG/SVG 时自动调用本技能。模板与数据分离：只生成 GRAPH_DATA JSON，经 diagram.py 校验后注入模板。不需要用户输入 /devkit:diagram。时序图、状态机、ER 图用 Mermaid，图上批注评审先用 brief，不用本技能。
argument-hint: "<要画的系统或流程、输出文件名>"
---
你负责把架构或流程画成一份**离线可编辑**的 HTML 图。用户的画图需求如下：

$ARGUMENTS

编辑器引擎固定在 `${CLAUDE_PLUGIN_ROOT}/assets/diagram-editor.html`（拖拽节点与分组、拖角改分组大小、双击改字换色、连线模式、撤销、Ctrl+S 保存可再编辑的 HTML、导出 2x PNG / SVG，全离线）。**你只写 JSON，不重写 HTML/CSS/JS 引擎**，除非用户明确要求改编辑器本身。要画哪种图、每类文档配哪张图，见 `${CLAUDE_PLUGIN_ROOT}/references/sdlc-templates.md` §3.5。

## 流程
1. **先定这张图回答什么问题**：标题就是结论（如「订单写入只经网关与订单服务两跳」），一张图只回答一个问题；按 C4 选层级——上下文（本系统 + 外部用户/系统）、容器（应用/服务/库/队列）、组件（单个容器内部），层级混画就拆图。
2. **列分组、节点、连线**：分组 = 分层、信任域、环境或泳道；节点 = 部署单元或步骤，框里只写名字 + 一行技术栈或作用；连线写「传什么 / 协议」。节点 ≤ 12（超过 20 个必须拆图）。
3. **写 `GRAPH_DATA` JSON**（结构见下）并存为临时文件，如 `.devkit-diagram.json`。
4. **校验并注入**（错误必须修完，警告酌情处理）：
   ```bash
   python "${CLAUDE_PLUGIN_ROOT}/scripts/diagram.py" build .devkit-diagram.json -o <名称>.html
   ```
   只校验用 `validate`；用户改过并保存的图要接着改时，先 `extract <名称>.html -o .devkit-diagram.json` 取回最新 JSON 再改，不要凭记忆重写。
5. **交付**：返回 HTML 路径，告诉用户双击用 Chrome / Edge 打开即可编辑；Ctrl+S 或「保存 HTML」首次选择位置后会直接覆盖同一文件（其他浏览器下载新文件）；插入文档或 PPT 用「导出 PNG」（2 倍清晰度）。

## GRAPH_DATA 结构
```json
{
  "title": "结论式标题",
  "groups": [{ "id": "g1", "title": "接入层", "x": 40, "y": 40, "w": 720, "h": 130, "theme": "slate" }],
  "nodes": [{ "id": "n1", "groupId": "g1", "title": "API 网关", "subtitle": "Go / 鉴权限流", "x": 80, "y": 84, "w": 180, "h": 64, "theme": "blue" }],
  "edges": [{ "id": "e1", "from": "n1", "to": "n2", "label": "HTTPS", "dashed": false }]
}
```

## 布局规则（`diagram.py` 会校验）
- **坐标**：原点在左上，x / w 取 10 的倍数；从左到右、从上到下表达主流向。
- **分组**：标题栏占顶部 36px，子节点 `y ≥ group.y + 44`；左右下内边距 24–30px；相邻分组间隔 40–60px 给连线标签留位；节点必须完整落在 `groupId` 指向的分组内。
- **节点**：标准 `w: 180`（长标题 200）、`h: 64`；同排间隔 40–60px；节点不得重叠。
- **主题**：`blue` 核心服务 / API / 网关 · `purple` AI / LLM / RAG / Agent · `green` 数据库 / 向量库 / 缓存 / 存储 · `amber` 队列 / 调度 / 异步任务 / 外部触发 · `rose` 监控 / 安全 / 鉴权 / 告警 · `slate` 中性容器 / 基础设施 / 客户端。本期改动可单独用 `rose` 标出 1–3 处。
- **连线**：标签精简（`gRPC`、`SQL`、`Pub/Sub`、`写入向量`，≤ 16 字）；异步、回调、监控、可选依赖用 `"dashed": true`；`from` / `to` 必须是已存在的节点 id；按先后可在标签前加序号「①」「②」。
- **泳道 / 阶段流程**：分组横向并排当泳道或生命周期阶段，节点为步骤，回退与异步用虚线。
- **命名一致**（ASD-STE100，见 `sdlc-templates.md` §0.1）：同一组件在图、方案正文、代码里用同一个名字；步骤节点用动词开头的短句。

## 验收
- `diagram.py build` 退出码 0 才算产出；把校验警告中仍保留的项向用户说明理由。
- 不能在浏览器里实际打开时如实说明「未做视觉检查」，不要声称已目测。
- 若为 `architect` 方案配图，图与方案里的核心机制 K1…Kn 一一对应，图里标出 K 落在哪一跳。
