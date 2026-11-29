---
description: 检查 Git、Python、Claude、Codex、agent-worker、Kimi、OCR、agy、各执行者额度状态与当前工作区
---
在当前项目运行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" doctor`。按实际结果说明可用路线：写代码经 agent-worker 按额度在 Codex、Kimi、DeepSeek、Gemini 间选，独立审查默认交给 OCR（open-code-review）；查证先用 agy，没装时用 agent-worker --plan，都是只读，Gemini 额度冷却期间直接走 agent-worker --plan。输出里的「执行者状态」来自 `agent-worker --models`：哪些执行者可用、哪些在冷却以及冷却到什么时候。装了 agy 时还列出它的可用模型和 quick / default / deep 三档各对应哪个模型（读 `agy models`，缓存一天）。此命令不实际调用模型。
