#!/usr/bin/env bash
# Deterministic effect-boundary guard for Bash-based hosts (Claude Code / ZCode); delegates to guard.py.
set -uo pipefail

[[ "${DEVKIT_GUARD:-enforce}" == "off" || "${DEVKIT_GUARD:-enforce}" == "0" ]] && exit 0

PY=""
for p in python python3; do
  if command -v "$p" >/dev/null 2>&1; then PY=$p; break; fi
done
[[ -n "$PY" ]] || exit 0

dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && (pwd -W 2>/dev/null || pwd))"
err_file="$(mktemp 2>/dev/null || echo "${TMPDIR:-/tmp}/devkit-guard-$$.err")"
"$PY" -X utf8 "$dir/guard.py" "${1:-pre}" 2>"$err_file"
rc=$?
if [[ $rc -eq 2 ]]; then
  cat "$err_file" >&2
  rm -f "$err_file"
  exit 2
fi
rm -f "$err_file"
exit 0
