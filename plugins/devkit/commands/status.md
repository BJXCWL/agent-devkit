---
description: 显示正在执行、排队的验证任务、多切片账本进度、同类任务耗时统计和本目录最近的验证结果
---
在当前项目目录运行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" status`，按输出报告活动任务、会话、命令、PID、目录、等待时长、运行时长及当前仓库的任务切片账本与累计耗时（若有 `.devkit/tasks.md`）；若用户询问同类任务耗时考核或提速瓶颈，加跑 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" ledger stats [--all-repos]` 输出各类型 P50/P90、排队等待、一次通过率与优化建议。空闲时列出主机采样及启动判断。若有本目录的验证记录，附上命令摘要、退出码、耗时和执行前后 Git 版本。
