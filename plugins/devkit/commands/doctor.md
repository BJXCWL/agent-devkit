---
description: 检查 Git、Python、宿主平台、共享名额池、确定性护栏与当前工作区状态
---
在当前项目运行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" doctor`。按实际输出报告当前宿主平台、Git / Python 与本地开发 CLI 可用情况、Git 工作区是否就绪以及确定性护栏（`DEVKIT_GUARD`）模式。此命令不调用任何外部模型。
