"""Gate for new implement briefs: an executor that gets exact anchors, an acceptance check, no open questions and
(for backend work) the real data cases plus a runnable done command finishes in one round.

Usage: python brief_check.py < brief.txt   -> exit 0 when fine, 2 with the reasons on stdout otherwise.
Only new tasks are checked (rework / handover briefs are free-form). DEVKIT_BRIEF_CHECK=0 turns it off.
"""
from __future__ import annotations

import os
import re
import sys

# path-ish token with an extension, then :line  (src/a/b.vue:120, Foo.java:88, D:\x\y.ts:3-9)
ANCHOR = re.compile(r"[\w./\\-]+\.[A-Za-z]{1,6}:\d+")
ACCEPT = re.compile(r"验收|自测|测试|用例|断言|复现|预期|\btests?\b|\bassert|\bverify\b", re.I)
# 没定的点：执行者遇到会停下、一行不改就交回，白跑一轮
OPEN = re.compile(r"待定|待确认|未定|还没定|没定好|拿不准|\bTBD\b|[?？]\s*$", re.I)
CODE_FENCE = re.compile(r"```.*?```", re.S)
# 动后端的单：测试数据照真实数据的样子造，执行者自己能跑完成命令，UAT 才不会再报
BACKEND = re.compile(r"[\w./\\-]+\.(java|kt|sql)\b|Mapper\.xml", re.I)
DATA = re.compile(r"数据情况|数据场景|真实数据|真实单据")
DONE_CMD = re.compile(r"完成命令|`[^`\n]*(verify\.ps1|mvn|gradle|pnpm|npm|pytest|python|node)\b[^`\n]*`", re.I)


def open_points(brief: str) -> list[str]:
    text = CODE_FENCE.sub("", brief)
    return [ln.strip()[:60] for ln in text.splitlines() if OPEN.search(ln.strip())]


def problems(brief: str) -> list[str]:
    out = []
    pts = open_points(brief)
    if pts:
        out.append("有没定的点，执行者会停下零改动交回：先查清或定好再派（不影响结果的写明「按 X 做，标【假设】」）："
                   + "；".join(f"「{p}」" for p in pts[:3]))
    if not ANCHOR.search(brief):
        out.append("缺少精确位置：至少写一个 `文件:行号`（要改的地方，或要照着写的现有实现），"
                   "执行者就不用从零全仓搜索")
    if not ACCEPT.search(brief):
        out.append("缺少验收：写明怎么算做完（要补或要跑的测试 / 用例、预期结果）")
    if BACKEND.search(brief):
        if not DATA.search(brief):
            out.append("动后端缺「数据情况」：列出测试要覆盖的真实数据情况（如币种组合、退回重提、同一对象多张单、空值），"
                       "用例照这些造数据，别只用一条理想数据")
        if not DONE_CMD.search(brief):
            out.append("动后端缺「完成命令」：写一条执行者自己能跑、跑过就算做完的命令（用反引号包起来）")
    return out


def main() -> int:
    if os.environ.get("DEVKIT_BRIEF_CHECK") == "0":
        return 0
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    p = problems(sys.stdin.read())
    if not p:
        return 0
    print("派工单没过检查（补上再派；确实不适用时设 DEVKIT_BRIEF_CHECK=0）：")
    for x in p:
        print(f"- {x}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
