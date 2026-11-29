---
name: review
description: 独立审查——在没有自带审查规定的项目里，开发流程交付前或用户要求审查当前改动、某个提交或分支时，自己调用本技能：读真实 diff 和受影响的调用方，按需取 agent-worker --review 的独立意见，测试经共享执行名额运行。项目 CLAUDE.md 已规定审查方式（如已指定 /code-review 与 agent-worker --review 流程）时不调用。不需要用户输入 /devkit:review。
argument-hint: "[目标提交或验收条件]"
---
审查目标为 $ARGUMENTS （自己触发时为本次开发的改动）。项目自己的审查规则优先。默认审查当前工作区的暂存、未暂存变更和任务相关新增文件。若指定提交，先解析目标并核对比较基线。读取项目约定、真实 diff 和被影响的调用方，先复述目标，再核对覆盖关键行为的现有检查及结果。优先核查行为回归、兼容性、错误处理和未验证的验收条件。
要一份不受你结论影响的独立意见时，放 `run_in_background` 跑 `agent-worker --review <工作树> [基线分支] ["关注点"]`，核实后再采纳。要查证具体材料时，从项目目录运行 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" evidence`，通过带单引号的 heredoc 输入具体问题与文件路径；难的兼容性或推理问题在命令前加 `DEVKIT_AGY_MODEL=deep`（档位见 dev 技能）。将可复现的问题按影响排序，给出文件行号、触发条件、实际和期望行为。无阻塞问题时给出审查结论与测试结果。此命令只审查，保持工作区原有改动。

## 多会话运行
需要跑测试时用 `bash "${CLAUDE_PLUGIN_ROOT}/scripts/worker.sh" verify <命令> [参数...]`，与其他会话共用一个执行名额；项目规定了验证脚本的（如 `.ai/verify.ps1`）直接用项目脚本，它自己排队。返回 75 表示等待超时，用 /devkit:status 查看名额，不紧密重试。
复用 /devkit:status 中本目录最近的验证前，确认工作树、代码版本、命令、依赖与环境都匹配且退出码为 0；无法确认就补跑。
