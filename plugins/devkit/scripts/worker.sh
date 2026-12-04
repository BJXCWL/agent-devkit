#!/usr/bin/env bash
# 原生 Windows + Git Bash 版。实现走 agent-worker；查证先用 agy，没装或 Gemini 额度冷却时用 agent-worker --plan（都只读）。
set -eo pipefail

die() { echo "$1" >&2; exit "${2:-2}"; }
need() { command -v "$1" >/dev/null 2>&1 || die "找不到 $1，请安装并完成该 CLI 的登录。" 127; }

PY=""
for p in python python3; do
  if command -v "$p" >/dev/null 2>&1; then PY=$p; break; fi
done
export DEVKIT_SESSION="${DEVKIT_SESSION:-${CLAUDE_CODE_SESSION_ID:-${CODEX_THREAD_ID:-${ANTIGRAVITY_CONVERSATION_ID:-}}}}"

# 各平台共用的状态目录：DEVKIT_STATE_DIR 优先；旧版 claude-devkit 目录已存在且无新目录时沿用，保证多版本共用同一名额池
state_base="${XDG_STATE_HOME:-$HOME/.local/state}"
if [[ -n ${DEVKIT_STATE_DIR:-} ]]; then state_dir=$DEVKIT_STATE_DIR
elif [[ ! -e $state_base/agent-devkit && -d $state_base/claude-devkit ]]; then state_dir=$state_base/claude-devkit
else state_dir=$state_base/agent-devkit; fi

# Python 起的是 Windows 进程：脚本类 CLI（agent-worker、npm 的 sh 垫片）要经 Git Bash 执行，给 Windows 路径。
native() {
  local path first
  path=$(command -v "$1") || die "找不到 $1，请安装并完成该 CLI 的登录。" 127
  IFS= read -r -n2 first < "$path" || true
  if [[ "$first" == '#!' ]]; then
    printf '%s\n%s\n' "$(cygpath -w "$BASH")" "$(cygpath -w "$path")"
  else
    cygpath -w "$path"
  fi
}

runner="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -W)/capacity.py"
board="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -W)/review_board.py"
ledger="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -W)/ledger.py"
action=${1:-}

agy_cmd() {  # 输出 agy 的可执行路径（每行一个参数），没装则不输出
  if command -v agy >/dev/null 2>&1; then native agy
  elif [[ -x "${LOCALAPPDATA:-}/agy/bin/agy.exe" ]]; then cygpath -w "$LOCALAPPDATA/agy/bin/agy.exe"  # 装好后 PATH 要新终端才生效
  fi
}

agy_models() {  # 当前账号可用的模型 ID，缓存一天（agy models 要联网，几秒）
  local cache="$state_dir/agy-models.txt"
  if [[ -s $cache && -n $(find "$cache" -mmin -1440 2>/dev/null) ]]; then cat "$cache"; return; fi
  local list
  list=$("$@" models 2>/dev/null | awk -F'\t' 'NF >= 2 && $1 ~ /^[a-z0-9][a-z0-9.\-]*$/ {print $1}') || true
  [[ -n $list ]] || return 0
  mkdir -p "$(dirname "$cache")" && printf '%s\n' "$list" > "$cache"
  printf '%s\n' "$list"
}

# 档位：quick 简单定位 → Gemini 4 Hydrogen Medium；default 截图/设计稿/长文档 → Gemini 4 Neon High；deep 跨模块推理 → Gemini 4 Neon XHigh
# （Neon 是 Gemini 4 里编码和看图都最强的；没有 Neon 时退到任一非 Flash 的同档；不用 Flash）
agy_pick() {  # $1 = 档位或模型 ID，其余 = 可用模型列表；输出模型 ID，档位无匹配时不输出
  local want=$1; shift
  local list; list=$(printf '%s\n' "$@")
  case "$want" in
    quick) grep -E '^gemini-.*hydrogen-medium$' <<<"$list" | head -1 ;;
    default) { grep -E '^gemini-.*neon-high$' <<<"$list"; grep -E '^gemini-.*-high$' <<<"$list" | grep -v flash; } | head -1 ;;
    deep) { grep -E '^gemini-.*neon-xhigh$' <<<"$list"; grep -E '^gemini-.*-xhigh$' <<<"$list" | grep -v flash; } | head -1 ;;
    *) grep -Fx -- "$want" <<<"$list" | head -1 ;;
  esac
  return 0
}

agy_resolve() {  # 把 DEVKIT_AGY_MODEL（档位或模型 ID，空 = default）解析成 --model 参数；模型 ID 原样传，认不认由 agy 自己报（agy models 的列表会落后）
  local want=${DEVKIT_AGY_MODEL:-default} models picked
  mapfile -t models < <(agy_models "$@")
  if [[ ${#models[@]} -eq 0 ]]; then  # 拿不到列表（离线等）：档位交给 agy 默认，模型 ID 原样传
    case "$want" in quick|default|deep) echo "取不到 agy 模型列表，档位 $want 改用 agy 默认模型" >&2 ;; *) echo "$want" ;; esac
    return 0
  fi
  picked=$(agy_pick "$want" "${models[@]}")
  if [[ -z $picked ]]; then
    case "$want" in
      quick|default|deep) echo "agy 没有匹配档位 $want 的模型，改用 agy 默认模型" >&2; return 0 ;;
      *) echo "$want"; return 0 ;;
    esac
  fi
  echo "$picked"
}
case "$action" in
  doctor)
    for cli in git python claude codex agent-worker kimi ocr agy; do
      if [[ $cli == agent-worker ]] && command -v "$cli" >/dev/null 2>&1; then
        printf '%s: 已找到\n' "$cli"
      elif command -v "$cli" >/dev/null 2>&1; then
        if version=$("$cli" --version 2>&1 | head -1); then
          printf '%s: %s\n' "$cli" "${version:-已找到}"
        else
          printf '%s: 已找到，版本检查失败\n' "$cli"
        fi
      else
        printf '%s: 未找到\n' "$cli"
      fi
    done
    mapfile -t ag < <(agy_cmd)
    if [[ ${#ag[@]} -gt 0 ]]; then
      echo '查证路线: Antigravity CLI（agy，只读计划模式）'
      mapfile -t models < <(agy_models "${ag[@]}")
      if [[ ${#models[@]} -gt 0 ]]; then
        for tier in quick default deep; do
          printf 'agy 档位 %s: %s\n' "$tier" "$(agy_pick "$tier" "${models[@]}" | grep . || echo '无匹配，用 agy 默认')"
        done
        printf 'agy 可用模型: %s\n' "$(IFS=' '; echo "${models[*]}")"
      else
        echo 'agy 模型列表: 取不到（未登录或离线）'
      fi
    else echo '查证路线: 未装 agy，改用 agent-worker --plan 只读调查'; fi
    route="$HOME/.local/bin/agent-worker-route.py"
    if [[ -f $route && -n $PY ]]; then
      echo '执行者状态（agent-worker --models）:'
      "$PY" "$(cygpath -w "$route")" status "${AGENT_WORKER_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/agent-worker}" 2>&1 | head -6 | sed 's/^/  /'
    fi
    if git rev-parse --is-inside-work-tree 2>/dev/null | grep -qx true; then
      echo 'Git 工作区: 就绪'
    else
      echo 'Git 工作区: 请在目标仓库内启动开发任务'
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
  implement|evidence) ;;
  *) die '用法: bash worker.sh doctor | status | ledger <init|add|start|rework|done|fact|stats|capsule|status|clear> ... | clean [--apply] | brief <plan|prototype|demo> ... | verify 命令 [参数] | implement | evidence（派工单经标准输入传入）' ;;
esac
[[ -n $PY ]] || die '找不到 python。' 127
need git
# 实现必须在 Git 工作区；查证只读，可在非 Git 目录（如多仓的项目组根）运行
if ! repo=$(git rev-parse --show-toplevel 2>/dev/null); then
  [[ "$action" == evidence ]] || die '请在目标 Git 工作区内运行。'
  repo=$(pwd)
fi
cd "$repo"
[[ ! -t 0 ]] || die '请通过标准输入提供任务单。'
brief=$(cat)
brief=${brief//$'\r'/}
[[ -n ${brief//[[:space:]]/} ]] || die '任务单为空。'
repo_w=$(cygpath -w "$repo")
mapfile -t cw < <(native agent-worker)
task_args=()
[[ -z ${DEVKIT_TASK:-} ]] || task_args+=(--task "$DEVKIT_TASK")
# 实现的执行者和模型交给 agent-worker：DEVKIT_EXECUTOR=auto|codex|kimi|deepseek|gemini（默认按额度自动选），DEVKIT_MODEL=档位或模型 ID
[[ -z ${DEVKIT_EXECUTOR:-} ]] || task_args+=(--executor "$DEVKIT_EXECUTOR")
[[ -z ${DEVKIT_MODEL:-} ]] || task_args+=(--model "$DEVKIT_MODEL")

if [[ "$action" == implement ]]; then
  # 审查按整块功能做一次（做完后主会话跑 agent-worker --task <号> --review），派工默认不带并行审查；DEVKIT_WITH_REVIEW=1 才带
  [[ "${DEVKIT_WITH_REVIEW:-0}" != 1 ]] || task_args+=(--with-review)
  if [[ -n ${DEVKIT_RESUME:-} ]]; then
    exec "$PY" "$runner" implement "${cw[@]}" "${task_args[@]}" --resume "$DEVKIT_RESUME" "$repo_w" "$brief"
  fi
  if ! msg=$(printf '%s' "$brief" | "$PY" "${runner%/*}/brief_check.py"); then
    die "$msg" 2
  fi
  has_gate=0
  if [[ "${DEVKIT_CHECK:-}" != "-" ]]; then
    if [[ -n "${DEVKIT_CHECK:-}" ]]; then
      has_gate=1
    else
      d="$repo"
      while [[ -n "$d" ]]; do
        if [[ -f "$d/.devkit-check" ]] && grep -qE '^[[:space:]]*[^#[:space:]]' "$d/.devkit-check" 2>/dev/null; then
          has_gate=1; break
        fi
        p="$(dirname "$d")"; [[ "$p" == "$d" ]] && break; d="$p"
      done
    fi
  fi
  if [[ "$has_gate" == 1 ]]; then
    instruction="优先直接打开任务单给出的锚点文件:行号与相关测试，避免整仓宽搜无关目录。测试优先用单 worker 参数（如 jest --runInBand、vitest run --maxWorkers=1）跑受影响的聚焦单测与 lint 即可，不要在内部重复跑全量 typecheck / 构建 / 裸跑全量 mvn -am（交回后外层 .devkit-check 自检闸门会在交回版本上跑全量，避免重复耗时）；项目验证脚本可以跑，在你这里会自动只跑相关测试与改动文件检查（环境变量 DEVKIT_IN_EXECUTOR=1）。聚焦测试直接同步跑完或等结束通知，不要反复轮询日志唤醒上下文。复用本工作树已在运行的开发服务。交回严格精简（≤30行）：起止代码版本、改动文件清单（每文件1行）、聚焦自测命令与退出码摘要、剩余风险，勿贴全量源码或长日志。"
  else
    instruction="测试优先用项目现有入口和单 worker 参数（如 jest --runInBand、vitest run --maxWorkers=1、playwright test --workers=1）；项目规定了验证脚本的用它。复用本工作树已在运行的开发服务。交回前自行跑通验收测试；交回严格精简（≤30行）：起止代码版本、改动文件清单（每文件1行）、自测命令与退出码摘要、剩余风险，勿贴全量源码或长日志。"
  fi
  exec "$PY" "$runner" implement "${cw[@]}" "${task_args[@]}" "$repo_w" "$instruction
$brief"
fi

prompt="你是只读调查员。根据任务打开指定材料。只返回精炼结论、精确文件:行号、复现步骤与证据缺口（勿贴整段源码或长日志）。未能读取的素材须声明。保持只读。
$brief"
# agent-worker 记下 Gemini 额度用完且冷却未到期时，跳过 agy，直接交给 agent-worker --plan（它按额度选执行者）
gemini_ok=1
if "$PY" - "${AGENT_WORKER_ROOT:-${XDG_STATE_HOME:-$HOME/.local/state}/agent-worker}/_quota.json" <<'PY'
import json, sys, time
try:
    until = json.load(open(sys.argv[1], encoding='utf-8')).get('gemini', {}).get('until', 0)
except (OSError, ValueError):
    until = 0
sys.exit(0 if until > time.time() else 1)
PY
then
  gemini_ok=0; echo '查证：Gemini 额度用完未恢复，改用 agent-worker --plan' >&2
fi
mapfile -t ag < <(agy_cmd)
if [[ $gemini_ok == 1 && ${#ag[@]} -gt 0 ]]; then
  model=$(agy_resolve "${ag[@]}") || exit $?
  model_args=()
  if [[ -n $model ]]; then model_args+=(--model "$model"); echo "查证模型：$model" >&2; fi
  # 无人值守的 agy 不能弹权限确认，读文件、跑命令会被自动拒绝而空跑。
  # agy 的命令规则带参数时只认逐字全等（通配符一律判 unallowed_subcommand_flag），只能整体放行命令；
  # 写入靠计划模式（改动前要批准，无人批准即不执行）和 --sandbox 兜住。
  settings=$(cygpath -w "$(dirname "${BASH_SOURCE[0]}")/agy-readonly.json")
  rc=0
  out=$("$PY" "$runner" evidence "${ag[@]}" --print "$prompt" --mode plan --sandbox --output-format text --settings "$settings" "${model_args[@]}" </dev/null 2>&1) || rc=$?
  printf '%s\n' "$out"
  # agy 被拒权限时退出码仍是 0、只在错误输出打一行 "no output produced"：当失败处理，改走 agent-worker --plan
  if [[ $rc == 0 && ( $out == *"no output produced"* || -z ${out//[[:space:]]/} ) ]]; then
    echo '查证：agy 因权限被拒或空交回，改用 agent-worker --plan' >&2
    exec "$PY" "$runner" evidence "${cw[@]}" "${task_args[@]}" --plan "$repo_w" "$prompt" </dev/null
  fi
  exit $rc
fi
exec "$PY" "$runner" evidence "${cw[@]}" "${task_args[@]}" --plan "$repo_w" "$prompt" </dev/null
