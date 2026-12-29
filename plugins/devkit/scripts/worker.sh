#!/usr/bin/env bash
# 原生 Windows + Git Bash / POSIX 入口：本地验证限流、任务切片账本、单文件评审台与环境诊断。
set -eo pipefail

die() { echo "$1" >&2; exit "${2:-2}"; }

PY=""
for p in python python3; do
  if command -v "$p" >/dev/null 2>&1; then PY=$p; break; fi
done
export DEVKIT_SESSION="${DEVKIT_SESSION:-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-${ANTIGRAVITY_CONVERSATION_ID:-}}}}"

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && (pwd -W 2>/dev/null || pwd))"
runner="$script_dir/capacity.py"
board="$script_dir/review_board.py"
ledger="$script_dir/ledger.py"
action=${1:-}

case "$action" in
  doctor)
    for cli in git python claude codex gemini zcode dsh; do
      if command -v "$cli" >/dev/null 2>&1; then
        if version=$("$cli" --version 2>&1 | head -1); then
          printf '%s: %s\n' "$cli" "${version:-已找到}"
        else
          printf '%s: 已找到，版本检查失败\n' "$cli"
        fi
      else
        printf '%s: 未找到\n' "$cli"
      fi
    done
    if git rev-parse --is-inside-work-tree 2>/dev/null | grep -qx true; then
      echo 'Git 工作区: 就绪'
    else
      echo 'Git 工作区: 当前目录非 Git 仓库'
    fi
    echo "确定性护栏 (Hooks): 就绪（DEVKIT_GUARD=${DEVKIT_GUARD:-enforce}）"
    exit 0 ;;
  status)
    [[ -n $PY ]] || die '找不到 python。' 127
    "$PY" "$runner" status
    rc=$?
    "$PY" "$ledger" status --quiet-empty 2>/dev/null || true
    exit $rc ;;
  ledger)
    shift
    [[ -n $PY ]] || die '找不到 python。' 127
    exec "$PY" "$ledger" "$@" ;;
  clean)
    shift
    [[ -n $PY ]] || die '找不到 python。' 127
    exec "$PY" "$runner" clean "$@" ;;
  brief)
    shift
    [[ -n $PY ]] || die '找不到 python。' 127
    exec "$PY" "$board" "$@" ;;
  verify)
    shift
    [[ "$#" -gt 0 ]] || die 'verify 后需要一个一次性验证命令及其参数。'
    # 项目自带的验证脚本已跨会话排队、限内存，直接跑，不再套一层名额
    for a in "$@"; do [[ $a == *verify.ps1 ]] && exec "$@"; done
    [[ -n $PY ]] || die '找不到 python。' 127
    exec "$PY" "$runner" verify "$@" ;;
  *) die '用法: bash worker.sh doctor | status | ledger <init|add|start|rework|done|fact|pending|stats|capsule|status|clear> ... | clean [--apply] | brief <plan|prototype|demo> ... | verify 命令 [参数]' ;;
esac
