"""devkit 技能自动路由（UserPromptSubmit 钩子）的离线测试：python -X utf8 tests/skill_route_test.py"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins/devkit/scripts/route.py"
HOOKS = ROOT / "plugins/devkit/hooks/hooks.json"

CASES = [
    ("帮我调研一下给订单模块加批量导出需要考虑哪些边界和验收标准", "discover"),
    ("设计一下把单机缓存迁到分布式锁的技术方案和回滚策略", "architect"),
    ("照这张设计稿重构筛选栏和表格空态，注意暗色模式和移动端", "uiux"),
    ("接口在并发重试时偶现重复扣款，帮忙定位根因并补回归测试", "debug"),
    ("按刚才确认的方案实现批量导出并跑完相关测试", "dev"),
    ("帮我跑一遍编译构建、核心模块单测，并用 Playwright 浏览器自动化把登录和下单链路测通", "test"),
    ("审查一下当前分支相对 main 的全部改动", "review"),
    ("保存按钮点了没反应，控制台报错 500", "debug"),
    ("给供应商列表加个导出按钮", "dev"),
    ("你好", None),
    ("/devkit:doctor", None),
    ("用 devkit:debug 看一下这个问题", None),
    ("用可编辑 HTML 画一张企业知识库 RAG 与权限校验架构图", "diagram"),
    ("把发布审批流程画成泳道图", "diagram"),
    ("今天天气怎么样", None),
]


def run(prompt):
    out = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT)], input=json.dumps({"prompt": prompt}),
                         capture_output=True, text=True, encoding="utf-8", timeout=10)
    assert out.returncode == 0, out.stderr
    if not out.stdout.strip():
        return None
    ctx = json.loads(out.stdout)["hookSpecificOutput"]
    assert ctx["hookEventName"] == "UserPromptSubmit"
    return ctx["additionalContext"].split("devkit:")[1].split("`")[0]


def main():
    fails = [(p, want, got) for p, want in CASES if (got := run(p)) != want]
    for p, want, got in fails:
        print(f"FAIL {p!r}: 期望 {want}，实际 {got}")
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]
    cmds = [h["command"] for e in hooks.get("UserPromptSubmit", []) for h in e["hooks"]]
    if any("route.py" in c for c in cmds):
        fails.append("hooks.json 注册了 route.py")
        print("FAIL Claude 插件 hooks.json 不注册 UserPromptSubmit → route.py（Claude Code / ZCode 不做提示词路由，技能靠描述自动匹配）")
    print(f"{len(CASES) - len(fails)}/{len(CASES)} 通过" if not fails else f"失败 {len(fails)} 条")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
