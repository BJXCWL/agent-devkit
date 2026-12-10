"""Multi-platform adapter tests (offline, stdlib only): python -X utf8 tests/platform_test.py

Covers the hook dialects of route.py / guard.py for every supported host, the renderer output of
tools/devkit.py for each platform, and idempotent install / uninstall into a throwaway home.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins" / "devkit" / "scripts"
DEVKIT = ROOT / "tools" / "devkit.py"
SKILLS = {"discover", "architect", "uiux", "dev", "debug", "test", "review", "taste", "diagram",
          "doctor", "status", "brief", "adapt"}
HIGH_RAM = json.dumps({"memory": 95, "avail_gb": 1.0})
LOW_RAM = json.dumps({"memory": 30, "avail_gb": 24.0})

passed = 0


def ok(cond, msg):
    global passed
    assert cond, msg
    passed += 1


def run_py(script: Path, payload, *args, env=None):
    e = dict(os.environ, **(env or {}))
    for k in ("DEVKIT_PLATFORM", "CW_HOST_PLATFORM", "DEVKIT_ROUTE", "DEVKIT_GUARD",
              "DEVKIT_IN_WORKER", "ANTIGRAVITY_CONVERSATION_ID"):
        if not env or k not in env:
            e.pop(k, None)
    return subprocess.run([sys.executable, "-X", "utf8", str(script), *args],
                          input=json.dumps(payload) if not isinstance(payload, str) else payload,
                          capture_output=True, text=True, encoding="utf-8", env=e, timeout=20)


# ------------------------------------------------------------------------------------------ route
def test_route_dialects():
    prompt = "接口在并发重试时偶现重复扣款，帮忙定位根因并补回归测试"
    r = run_py(SCRIPTS / "route.py", {"prompt": prompt})
    ctx = json.loads(r.stdout)["hookSpecificOutput"]
    ok(ctx["hookEventName"] == "UserPromptSubmit" and "`devkit:debug`" in ctx["additionalContext"], r.stdout)

    for plat in ("zcode",):
        r = run_py(SCRIPTS / "route.py", {"prompt": prompt}, "--platform", plat)
        ok("`devkit:debug`" in r.stdout, f"{plat}: {r.stdout}")
    for plat in ("codex", "dsh"):
        r = run_py(SCRIPTS / "route.py", {"prompt": prompt, "hook_event_name": "UserPromptSubmit"}, "--platform", plat)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]
        ok("`devkit-debug`" in ctx["additionalContext"] and ctx["hookEventName"] == "UserPromptSubmit", f"{plat}: {r.stdout}")

    r = run_py(SCRIPTS / "route.py", {"prompt": prompt}, "--platform", "gemini")
    ctx = json.loads(r.stdout)["hookSpecificOutput"]
    ok(ctx["hookEventName"] == "BeforeAgent" and "`devkit-debug`" in ctx["additionalContext"], r.stdout)
    r = run_py(SCRIPTS / "route.py", {"prompt": prompt, "hook_event_name": "BeforeAgent"})
    ok("`devkit-debug`" in r.stdout, f"gemini auto-detect: {r.stdout}")

    # Antigravity: auto-detected from camelCase payload, JSON always, only first invocation hints
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": prompt, "invocationNum": 1})
    steps = json.loads(r.stdout)["injectSteps"]
    ok("`devkit-debug`" in steps[0]["systemMessage"]["systemMessage"], r.stdout)
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": prompt, "invocationNum": 3})
    ok(r.stdout.strip() == "{}", f"follow-up invocation must not hint: {r.stdout}")
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": "你好", "invocationNum": 1})
    ok(r.stdout.strip() == "{}", r.stdout)
    r = run_py(SCRIPTS / "route.py", {"prompt": "你好"}, "--platform", "codex")
    ok(r.stdout.strip() == "" and r.returncode == 0, r.stdout)
    r = run_py(SCRIPTS / "route.py", {"prompt": prompt}, "--platform", "codex", env={"DEVKIT_ROUTE": "off"})
    ok(r.stdout.strip() == "", "DEVKIT_ROUTE=off must silence")
    r = run_py(SCRIPTS / "route.py", "not json", "--platform", "antigravity")
    ok(r.returncode == 0 and r.stdout.strip() == "{}", "bad payload must stay valid JSON for Antigravity")
    r = run_py(SCRIPTS / "route.py", {"prompt": "用 devkit-debug 看一下这个报错"}, "--platform", "codex")
    ok(r.stdout.strip() == "", "explicit devkit-<skill> mention must not be re-routed")
    # Antigravity same conversation + same user input deduplicates even if invocationNum is omitted/1
    cid = f"test-conv-{os.getpid()}"
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": prompt, "conversationId": cid}, "--platform", "antigravity")
    ok("`devkit-debug`" in r.stdout, f"first agy prompt should route: {r.stdout}")
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": prompt, "conversationId": cid, "invocationNum": 1}, "--platform", "antigravity")
    ok(r.stdout.strip() == "{}", f"duplicate agy prompt in same conv must be silenced: {r.stdout}")
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": "帮我重构一下订单导出模块", "conversationId": cid}, "--platform", "antigravity")
    ok("`devkit-dev`" in r.stdout, f"new agy prompt in same conv should route: {r.stdout}")
    # DEVKIT_IN_WORKER suppresses nested hooks
    r = run_py(SCRIPTS / "route.py", {"lastUserInput": prompt, "invocationNum": 1}, "--platform", "antigravity",
               env={"DEVKIT_IN_WORKER": "1"})
    ok(r.stdout.strip() == "{}", "DEVKIT_IN_WORKER=1 must silence route hook")
    r = run_py(SCRIPTS / "guard.py", {"toolCall": {"name": "run_command", "args": {"CommandLine": "git reset --hard HEAD"}}},
               "pre", "--platform", "antigravity", env={"DEVKIT_IN_WORKER": "1"})
    ok(json.loads(r.stdout) == {"decision": "allow"}, "DEVKIT_IN_WORKER=1 must bypass nested guard")


# ------------------------------------------------------------------------------------------ guard
def test_guard_dialects():
    g = SCRIPTS / "guard.py"
    reset = "git reset --hard HEAD~1"
    # Claude / ZCode / Codex / dsh: exit 2 + stderr
    for plat in ("claude", "zcode", "codex", "dsh"):
        r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": reset}}, "pre", "--platform", plat)
        ok(r.returncode == 2 and "reset --hard" in r.stderr, f"{plat}: rc={r.returncode} {r.stderr}")
    # Codex exec-style argv list
    r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": ["bash", "-lc", "git clean -fd"]}}, "pre", "--platform", "codex")
    ok(r.returncode == 2 and "git clean" in r.stderr, f"codex argv: {r.stderr}")
    # Gemini CLI tool names, auto-detected via hook_event_name
    r = run_py(g, {"hook_event_name": "BeforeTool", "tool_name": "run_shell_command", "tool_input": {"command": reset}})
    ok(r.returncode == 2, f"gemini shell: {r.returncode}")
    r = run_py(g, {"hook_event_name": "BeforeTool", "tool_name": "write_file", "tool_input": {"file_path": "/home/u/.ssh/id_rsa"}})
    ok(r.returncode == 2 and "私钥" in r.stderr, f"gemini write: {r.stderr}")
    r = run_py(g, {"hook_event_name": "BeforeTool", "tool_name": "replace", "tool_input": {"file_path": "C:\\Users\\demo\\.codex\\config.toml"}})
    ok(r.returncode == 2 and "Codex" in r.stderr, f"protected codex config: {r.stderr}")
    # Antigravity: JSON decisions, never exit 2
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": reset}}}, "pre")
    out = json.loads(r.stdout)
    ok(r.returncode == 0 and out["decision"] == "deny" and "[devkit guard]" in out["reason"], r.stdout)
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": "git status"}}}, "pre")
    ok(json.loads(r.stdout) == {"decision": "allow"}, r.stdout)
    r = run_py(g, {"toolCall": {"name": "write_file", "args": {"Path": "C:/x/server.pem"}}}, "pre")
    ok(json.loads(r.stdout)["decision"] == "deny", r.stdout)
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": "Remove-Item -Recurse -Force C:\\"}}}, "pre")
    ok(json.loads(r.stdout)["decision"] == "deny", f"Remove-Item root: {r.stdout}")
    # PowerShell here-string notes never false-positive
    note = "@'\n不要执行 git reset --hard，也不要 mvn test\n'@ | Out-Null"
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": note}}}, "pre")
    ok(json.loads(r.stdout) == {"decision": "allow"}, f"here-string note: {r.stdout}")
    # heavy build under RAM pressure -> worker.py suggestion for non-Claude hosts
    r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": "mvn test"}}, "pre", "--platform", "codex",
               env={"DEVKIT_SAMPLE": HIGH_RAM})
    ok(r.returncode == 2 and "worker.py\" verify mvn test" in r.stderr, r.stderr)
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": "./gradlew build"}}}, "pre",
               env={"DEVKIT_SAMPLE": HIGH_RAM})
    ok(json.loads(r.stdout)["decision"] == "deny" and "worker.py" in r.stdout, r.stdout)
    r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": "mvn test"}}, "pre", "--platform", "codex",
               env={"DEVKIT_SAMPLE": LOW_RAM})
    ok(r.returncode == 0 and "additionalContext" in r.stdout, f"low-ram nudge: {r.stdout}")
    r = run_py(g, {"toolCall": {"name": "run_command", "args": {"CommandLine": reset}}}, "pre", env={"DEVKIT_GUARD": "off"})
    ok(json.loads(r.stdout) == {"decision": "allow"}, "DEVKIT_GUARD=off must allow (Antigravity JSON)")
    r = run_py(g, "", "pre", "--platform", "antigravity")
    ok(r.returncode == 0 and json.loads(r.stdout) == {"decision": "allow"}, "empty payload must allow")
    # Antigravity writes come out encrypted on some hosts: no .py writes, no devkit install/sync/build
    def agy(name, args, env=None):
        return json.loads(run_py(g, {"toolCall": {"name": name, "args": args}}, "pre", "--platform", "antigravity", env=env).stdout)
    for name, args in (("write_file", {"Path": "D:\\repo\\tools\\x.py"}),
                       ("edit_file", {"Path": "D:/repo/tests/smoke.py"}),
                       ("replace_file_content", {"TargetFile": "C:/a/b.PYW"}),
                       ("run_command", {"CommandLine": "Set-Content -Path tools/x.py -Value 1"}),
                       ("run_command", {"CommandLine": "python -c \"print(1)\" > gen.py"}),
                       ("run_command", {"CommandLine": "Copy-Item a.py D:/backup/"}),
                       ("run_command", {"CommandLine": "python -X utf8 tools/devkit.py sync --quiet"}),
                       ("run_command", {"CommandLine": "python \"D:/x/agent-devkit/tools/devkit.py\" install antigravity"})):
        out = agy(name, args)
        ok(out["decision"] == "deny" and "加密" in out["reason"], f"agy must deny {name} {args}: {out}")
    out = agy("write_file", {"Path": "D:/repo/x.py"}, env={"DEVKIT_IN_WORKER": "1"})
    ok(out["decision"] == "deny", f"encrypted-write rule holds inside workers: {out}")
    for name, args in (("write_file", {"Path": "D:/repo/README.md"}),
                       ("edit_file", {"Path": "D:/repo/app.pyc.txt"}),
                       ("run_command", {"CommandLine": "python -X utf8 tests/smoke.py > out.txt"}),
                       ("run_command", {"CommandLine": "python tools/devkit.py list"}),
                       ("run_command", {"CommandLine": "Get-Content tools/x.py | Select-Object -First 5"}),
                       ("run_command", {"CommandLine": "@'\n别跑 python tools/devkit.py sync\n'@ | Out-Null"})):
        out = agy(name, args)
        ok(out == {"decision": "allow"}, f"agy must allow {name} {args}: {out}")
    r = run_py(g, {"tool_name": "Edit", "tool_input": {"file_path": "D:/repo/tools/x.py"}}, "pre", "--platform", "claude")
    ok(r.returncode == 0, f"claude may edit .py: {r.returncode} {r.stderr}")
    r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": "python tools/devkit.py sync"}}, "pre", "--platform", "codex")
    ok(r.returncode == 0, f"codex may run devkit sync: {r.returncode} {r.stderr}")
    # post phase anti-rot nudge
    r = run_py(g, {"tool_name": "Bash", "tool_input": {"command": "cat big.log"}, "tool_response": "x" * 13000}, "post")
    ok("[devkit anti-rot]" in r.stdout, r.stdout)


# ------------------------------------------------------------------------------------------ render
def frontmatter(text: str) -> dict:
    ok(text.startswith("---\n"), "SKILL.md must start with frontmatter")
    body = text[4:text.index("\n---", 4)]
    return dict(line.split(": ", 1) for line in body.split("\n") if ": " in line)


def check_skills(skills_dir: Path, root: str, label: str):
    dirs = {d.name for d in skills_dir.iterdir() if d.is_dir()}
    ok(dirs == {f"devkit-{s}" for s in SKILLS}, f"{label}: skill dirs {sorted(dirs)}")
    for d in skills_dir.iterdir():
        text = (d / "SKILL.md").read_text(encoding="utf-8")
        fm = frontmatter(text)
        ok(fm.get("name") == d.name and fm.get("description"), f"{label}/{d.name}: frontmatter {fm}")
        ok("argument-hint" not in fm, f"{label}/{d.name}: argument-hint is Claude-only")
        for bad in ("${CLAUDE_PLUGIN_ROOT}", "$ARGUMENTS", "/devkit:", "run_in_background", "worker.sh",
                    "agent-worker", "DEVKIT_AGY_MODEL", "handoff-protocol"):
            ok(bad not in text, f"{label}/{d.name}: leftover {bad!r}")
        for m in re.finditer(r'python "([^"]+/scripts/worker\.py)" (\w+)', text):
            ok(m.group(1) == f"{root}/scripts/worker.py", f"{label}/{d.name}: worker path {m.group(1)}")
            ok(m.group(2) in {"doctor", "status", "ledger", "clean", "brief", "verify"},
               f"{label}/{d.name}: action {m.group(2)}")
        for m in re.finditer(r"`([^`]+/references/[\w.-]+\.md)`", text):
            ok(Path(m.group(1)).is_file(), f"{label}/{d.name}: missing reference {m.group(1)}")
    for kind in ("review", "test", "uiux"):
        ok(any((skills_dir / f"devkit-{kind}" / "references").glob("*.md")), f"{label}: devkit-{kind} references copied")
    diagram = (skills_dir / "devkit-diagram" / "SKILL.md").read_text(encoding="utf-8")
    ok(f'python "{root}/scripts/diagram.py" build' in diagram, f"{label}: diagram build command")
    ok(Path(f"{root}/assets/diagram-editor.html").is_file() and Path(f"{root}/scripts/diagram.py").is_file(),
       f"{label}: diagram template/script shipped")
    ok("`devkit-diagram`" in (skills_dir / "devkit-architect" / "SKILL.md").read_text(encoding="utf-8")
       or "devkit-diagram" in (skills_dir / "devkit-architect" / "SKILL.md").read_text(encoding="utf-8"),
       f"{label}: architect links devkit-diagram")


def test_render_flat_platforms():
    with tempfile.TemporaryDirectory() as tmp:
        for plat in ("codex", "zcode", "dsh"):
            out = Path(tmp) / plat
            r = subprocess.run([sys.executable, "-X", "utf8", str(DEVKIT), "build", plat, "--out", str(out)],
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
            ok(r.returncode == 0, r.stderr)
            root = str(out / "runtime").replace("\\", "/")
            check_skills(out / "skills", root, plat)
            for s in ("route.py", "guard.py", "worker.py", "capacity.py", "ledger.py", "review_board.py"):
                ok((out / "runtime" / "scripts" / s).is_file(), f"{plat}: runtime missing {s}")
            rules = (out / "rules.md").read_text(encoding="utf-8")
            ok(f'python "{root}/scripts/worker.py" doctor' in rules and "{{" not in rules, f"{plat}: rules render")
        hooks = json.loads((Path(tmp) / "codex" / "hooks.json").read_text(encoding="utf-8"))
        cmds = [h["command"] for g in hooks["hooks"].values() for e in g for h in e["hooks"]]
        ok(any("route.py\" --platform codex" in c for c in cmds) and any("guard.py\" pre --platform codex" in c for c in cmds), cmds)


def test_render_bundles():
    with tempfile.TemporaryDirectory() as tmp:
        for plat in ("antigravity", "gemini"):
            out = Path(tmp) / plat
            r = subprocess.run([sys.executable, "-X", "utf8", str(DEVKIT), "build", plat, "--out", str(out)],
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
            ok(r.returncode == 0, r.stderr)
            bundle = out / plat
            root = str(bundle).replace("\\", "/")
            check_skills(bundle / "skills", root, plat)
            ok((bundle / ".agent-devkit.json").is_file(), f"{plat}: marker")
        agy = Path(tmp) / "antigravity" / "antigravity"
        manifest = json.loads((agy / "plugin.json").read_text(encoding="utf-8"))
        ok(manifest["name"] == "devkit" and "{{" not in manifest["version"], manifest)
        hooks = json.loads((agy / "hooks.json").read_text(encoding="utf-8"))
        ok("--platform antigravity" in hooks["devkit-route"]["PreInvocation"][0]["command"], hooks)
        ok((agy / "rules" / "AGENTS.md").is_file() and (agy / "assets" / "logo.svg").is_file(), "agy rules/logo")
        # Antigravity hook commands are relative to the plugin root: make sure they really run there
        cmd = hooks["devkit-guard"]["PreToolUse"][0]["hooks"][0]["command"]
        r = subprocess.run(cmd, shell=True, cwd=agy, input=json.dumps({"toolCall": {"name": "run_command", "args": {"CommandLine": "git push --force"}}}),
                           capture_output=True, text=True, encoding="utf-8", timeout=20)
        ok(json.loads(r.stdout)["decision"] == "deny", f"agy relative hook: {r.stdout} {r.stderr}")
        gem = Path(tmp) / "gemini" / "gemini"
        ext = json.loads((gem / "gemini-extension.json").read_text(encoding="utf-8"))
        ok(ext["name"] == "agent-devkit" and ext["contextFileName"] == "GEMINI.md" and (gem / "GEMINI.md").is_file(), ext)
        ghooks = json.loads((gem / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        ok(set(ghooks) == {"BeforeAgent", "BeforeTool"}, ghooks)
        for group in ghooks.values():
            path = re.search(r'"([^"]+\.py)"', group[0]["hooks"][0]["command"]).group(1)
            ok(Path(path).is_file(), f"gemini hook target {path}")


# ------------------------------------------------------------------------------------------ install
def devkit_cli(*args):
    return subprocess.run([sys.executable, "-X", "utf8", str(DEVKIT), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=120)


def test_install_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        codex = home / ".codex"
        codex.mkdir()
        foreign = {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "orca-hook.cmd"}]}]}}
        (codex / "hooks.json").write_text(json.dumps(foreign), encoding="utf-8")
        (codex / "AGENTS.md").write_text("# 我的规则\n保留这一行\n", encoding="utf-8")
        mine = codex / "skills" / "devkit-dev"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("---\nname: devkit-dev\ndescription: 用户自己的\n---\n", encoding="utf-8")

        r = devkit_cli("install", "codex", "--hooks", "--rules", "--dry-run", "--home", str(home))
        ok(r.returncode == 0 and "[dry-run]" in r.stdout and not (home / ".local").exists(), "dry-run must not write")
        for _ in range(2):
            r = devkit_cli("install", "codex", "--hooks", "--rules", "--home", str(home))
            ok(r.returncode == 0, r.stderr)
        ok("用户自己的" in (mine / "SKILL.md").read_text(encoding="utf-8"), "foreign same-name skill must be kept without --force")
        ok((codex / "skills" / "devkit-review" / ".agent-devkit.json").is_file(), "owned skill marker")
        hooks = json.loads((codex / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        ups = [h["command"] for e in hooks["UserPromptSubmit"] for h in e["hooks"]]
        ok("orca-hook.cmd" in ups and sum("route.py" in c for c in ups) == 1, f"hooks merge: {ups}")
        ok(sum("guard.py" in h["command"] for e in hooks["PreToolUse"] for h in e["hooks"]) == 1, hooks["PreToolUse"])
        agents = (codex / "AGENTS.md").read_text(encoding="utf-8")
        ok("保留这一行" in agents and agents.count("agent-devkit:begin") == 1, agents[:200])
        runtime = home / ".local" / "share" / "agent-devkit"
        ok((runtime / "scripts" / "worker.py").is_file(), "runtime installed")
        # rendered route hook really runs from the installed runtime
        cmd = next(c for c in ups if "route.py" in c)
        r = subprocess.run(cmd, shell=True, input=json.dumps({"prompt": "审查一下当前分支相对 main 的全部改动"}),
                           capture_output=True, text=True, encoding="utf-8", timeout=20)
        ok("`devkit-review`" in r.stdout, f"installed codex route hook: {r.stdout} {r.stderr}")

        r = devkit_cli("uninstall", "codex", "--home", str(home))
        ok(r.returncode == 0, r.stderr)
        ok(not (codex / "skills" / "devkit-review").exists() and (mine / "SKILL.md").is_file(), "uninstall removes only owned skills")
        hooks = json.loads((codex / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        ok(hooks == foreign["hooks"], f"uninstall restores foreign hooks only: {hooks}")
        agents = (codex / "AGENTS.md").read_text(encoding="utf-8")
        ok("agent-devkit" not in agents and "保留这一行" in agents, agents)

        # Antigravity bundle: hand-made copy gets backed up, reinstall replaces owned copy in place
        agy = home / ".gemini" / "config" / "plugins" / "devkit"
        agy.mkdir(parents=True)
        (agy / "plugin.json").write_text("{}", encoding="utf-8")
        for _ in range(2):
            r = devkit_cli("install", "antigravity", "--home", str(home))
            ok(r.returncode == 0, r.stderr)
        backups = list((home / ".local" / "share" / "agent-devkit" / "backups").glob("devkit-*"))
        ok(len(backups) == 1 and (agy / ".agent-devkit.json").is_file(), f"agy backup once: {backups}")
        ok(not (home / ".local" / "state" / "agent-devkit").exists(),
           "installer must never create state/agent-devkit (would orphan a legacy claude-devkit state dir)")


def test_sync_hosts():
    """sync: one rule source for every host, write-only-what-differs, refuse to spread ciphertext."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "CLAUDE.md").write_text("# 全局\n- 走 `devkit:dev`，用 `/devkit:status` 看名额。\n", encoding="utf-8")
        (home / ".codex").mkdir()
        (home / ".codex" / "AGENTS.md").write_text("# Codex 专用\n## 被上位 Agent 派活时\n- 保留\n## 规则文件\n", encoding="utf-8")
        (home / ".gemini" / "config" / "plugins" / "devkit").mkdir(parents=True)
        (home / ".gemini" / "config" / "plugins" / "devkit" / ".agent-devkit.json").write_text("{}", encoding="utf-8")
        (home / ".gemini" / "config" / "plugins" / "devkit" / "stale.txt").write_text("old", encoding="utf-8")
        (home / ".gemini" / "GEMINI.md").write_text("# agy 专用\n- 边做边说\n", encoding="utf-8")
        proj = Path(tmp) / "proj"
        proj.mkdir()
        (proj / "CLAUDE.md").write_text("# 项目\n- 合 uat 自己做\n", encoding="utf-8")
        (proj / "AGENTS.md").write_text("# Codex 专用项目规则\n", encoding="utf-8")
        mem = home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(proj.resolve())) / "memory"
        mem.mkdir(parents=True)
        (mem / "MEMORY.md").write_text("- 偏好\n", encoding="utf-8")

        r = devkit_cli("sync", "--home", str(home), "--project", str(proj))
        ok(r.returncode == 0, r.stdout + r.stderr)
        codex = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
        ok(codex.startswith("<!-- agent-devkit:shared-rules:begin -->") and "`devkit-dev`" in codex
           and "devkit-status" in codex and not re.search(r"(?<![\w-])/?devkit:\w", codex), codex[:400])
        ok("## 被上位 Agent 派活时\n- 保留" in codex and codex.count("agent-devkit:begin") == 1, "host-only part and devkit block kept")
        gem = (home / ".gemini" / "GEMINI.md").read_text(encoding="utf-8")
        ok("Antigravity" in gem and "- 边做边说" in gem and "走 `devkit-dev`" in gem, gem[:400])
        agy = home / ".gemini" / "config" / "plugins" / "devkit"
        ok((agy / "skills" / "devkit-dev" / "SKILL.md").is_file() and not (agy / "stale.txt").exists(), "agy bundle refreshed, leftovers pruned")
        ok((home / ".codex" / "skills" / "devkit-review" / "SKILL.md").is_file(), "codex skills installed")
        pa = (proj / "AGENTS.md").read_text(encoding="utf-8")
        ok("合 uat 自己做" in pa and "# Codex 专用项目规则" in pa and "MEMORY.md" in pa, pa)

        r = devkit_cli("sync", "--home", str(home), "--quiet", "--project", str(proj))
        ok(r.returncode == 0 and r.stdout.strip() == "", f"second sync is a no-op: {r.stdout}")
        (home / ".claude" / "CLAUDE.md").write_text("# 全局\n- 新规则\n", encoding="utf-8")
        other = Path(tmp) / "unmarked"
        other.mkdir()
        (other / "CLAUDE.md").write_text("# x\n", encoding="utf-8")
        (other / "AGENTS.md").write_text("# 仓库自带\n", encoding="utf-8")
        r = devkit_cli("sync", "--home", str(home), "--quiet", "--project-if-marked", str(other))
        ok("新规则" in (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8") and "已同步" in r.stdout, r.stdout)
        ok((other / "AGENTS.md").read_text(encoding="utf-8") == "# 仓库自带\n", "unmarked project AGENTS.md is never touched")

        # a ciphertext source file must stop the sync before anything is written
        clone = Path(tmp) / "clone"
        for sub in ("plugins", "platforms", "tools"):
            shutil.copytree(ROOT / sub, clone / sub, ignore=shutil.ignore_patterns("__pycache__"))
        (clone / "plugins" / "devkit" / "scripts" / "route.py").write_bytes(b"\0" * 4096 + b"cipher")
        before = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
        r = subprocess.run([sys.executable, "-X", "utf8", str(clone / "tools" / "devkit.py"), "sync", "--home", str(home)],
                           capture_output=True, text=True, encoding="utf-8", timeout=120)
        ok(r.returncode == 3 and "密文" in r.stdout and "route.py" in r.stdout, r.stdout + r.stderr)
        ok((home / ".codex" / "AGENTS.md").read_text(encoding="utf-8") == before, "nothing written when a source is ciphertext")


def test_sync_t3_antigravity_hosts():
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "CLAUDE.md").write_text("# 全局规则\n", encoding="utf-8")
        t3 = home / ".t3" / "userdata" / "providers" / "antigravity" / "abc123" / "config"
        t3.mkdir(parents=True)
        root = t3 / "plugins" / "devkit"
        root.mkdir(parents=True)
        (root / "stale.txt").write_text("old", encoding="utf-8")

        r = devkit_cli("sync", "--home", str(home))
        ok(r.returncode == 0, r.stdout + r.stderr)
        for rel in ("plugin.json", "hooks.json", "rules/AGENTS.md", "skills/devkit-dev/SKILL.md", "scripts/worker.py"):
            ok((root / rel).is_file(), f"T3 bundle missing {rel}")
        rules = (root / "rules" / "AGENTS.md").read_text(encoding="utf-8")
        ok(str(root).replace("\\", "/") in rules, "T3 rules reference isolated plugin root")
        ok(not (root / "stale.txt").exists(), "T3 stale files pruned")

        r = devkit_cli("sync", "--home", str(home), "--quiet")
        ok(r.returncode == 0 and r.stdout.strip() == "", f"T3 sync is idempotent: {r.stdout}")


def test_diagram_tool():
    tool = SCRIPTS / "diagram.py"
    template = SCRIPTS.parent / "assets" / "diagram-editor.html"

    def dg(*args, stdin=None):
        return subprocess.run([sys.executable, "-X", "utf8", str(tool), *args], input=stdin, capture_output=True,
                              text=True, encoding="utf-8", timeout=30)

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        r = dg("validate", str(template))
        ok(r.returncode == 0 and "[warn]" not in r.stderr, f"built-in sample must be clean: {r.stderr}")
        sample = json.loads(dg("extract", str(template)).stdout)
        ok(len(sample["nodes"]) == 8 and len(sample["edges"]) == 8, "extract sample")

        evil = dict(sample, title='订单链路 </script><script>alert(1)</script> & "引号"')
        (t / "d.json").write_text(json.dumps(evil, ensure_ascii=False), encoding="utf-8")
        r = dg("build", str(t / "d.json"), "-o", str(t / "out" / "d.html"))
        ok(r.returncode == 0, r.stderr)
        page = (t / "out" / "d.html").read_text(encoding="utf-8")
        data_block = page.split('<script id="graph-data" type="application/json">', 1)[1].split("</script>", 1)[0]
        ok("<" not in data_block and "\\u003c/script>" in data_block, "every `<` must be escaped inside the data block")
        ok("<title>订单链路 &lt;/script&gt;" in page, "title html-escaped")
        ok(page.count("<script") == template.read_text(encoding="utf-8").count("<script"), "no script injected")
        ok("function render()" in page and "saveHtml" in page, "engine kept verbatim")
        back = json.loads(dg("extract", str(t / "out" / "d.html")).stdout)
        ok(back == evil, "extract round-trips the injected JSON")

        bad = json.loads(json.dumps(sample))
        bad["nodes"][1]["x"] = bad["nodes"][0]["x"] + 20          # overlap n1
        bad["nodes"][2]["y"] = 900                                   # outside its group
        bad["edges"][0]["to"] = "ghost"                              # dangling edge
        bad["nodes"][3]["theme"] = "neon"                            # unknown theme
        bad["nodes"][4]["id"] = bad["nodes"][5]["id"]                # duplicate id
        r = dg("build", "-", "-o", str(t / "bad.html"), stdin=json.dumps(bad))
        ok(r.returncode == 1 and not (t / "bad.html").exists(), f"errors must block build: {r.stderr}")
        for needle in ("重复", "theme 非法"):
            ok(needle in r.stderr, f"missing error {needle!r}: {r.stderr}")
        bad["nodes"][4]["id"] = "n5"
        bad["nodes"][3]["theme"] = "blue"
        r = dg("validate", "-", stdin=json.dumps(bad))
        for needle in ("重叠", "超出所属分组", "ghost"):
            ok(needle in r.stderr, f"missing error {needle!r}: {r.stderr}")
        r = dg("build", "-", "-o", str(t / "forced.html"), "--force", stdin=json.dumps(bad))
        ok(r.returncode == 0 and (t / "forced.html").is_file(), "--force still writes")
        r = dg("build", "-", "-o", str(t / "x.html"), stdin="{not json")
        ok(r.returncode == 2, "bad JSON -> exit 2")
        r = dg("validate", "-", stdin=json.dumps({"title": "", "nodes": {}}))
        ok(r.returncode == 1, "schema errors -> exit 1")


def test_worker_py():
    r = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "worker.py"), "--help"], capture_output=True,
                       text=True, encoding="utf-8", timeout=20)
    ok(r.returncode == 0 and "verify" in r.stdout and "ledger" in r.stdout
       and "implement" not in r.stdout and "agent-worker" not in r.stdout, r.stdout)
    for removed in ("implement", "evidence", "review", "verdict", "models", "handover", "aw"):
        bad = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPTS / "worker.py"), removed],
                             capture_output=True, text=True, encoding="utf-8", timeout=20)
        ok(bad.returncode == 2, f"worker.py {removed} must be rejected: rc={bad.returncode}")
    sys.path.insert(0, str(SCRIPTS))
    import importlib
    worker = importlib.import_module("worker")
    saved = dict(os.environ)
    try:
        for k in [k for k in os.environ if k.startswith(("ANTIGRAVITY_", "CLAUDE", "CODEX_", "ZCODE", "GEMINI_", "DSH_", "DEVKIT_"))]:
            os.environ.pop(k)
        os.environ["CODEX_THREAD_ID"] = "thr_1"
        ok(worker.current_platform() == "codex" and worker.base_env()["DEVKIT_SESSION"] == "thr_1", "codex env detect")
        os.environ["ANTIGRAVITY_CONVERSATION_ID"] = "c1"
        ok(worker.current_platform() == "antigravity", "antigravity env detect")
        os.environ["DEVKIT_PLATFORM"] = "gemini"
        ok(worker.current_platform() == "gemini", "explicit DEVKIT_PLATFORM wins")
    finally:
        os.environ.clear()
        os.environ.update(saved)


def test_state_dir_compat():
    sys.path.insert(0, str(SCRIPTS))
    import importlib
    capacity = importlib.import_module("capacity")
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        ok(capacity.devkit_dir(base) == base / "agent-devkit", "fresh machine -> agent-devkit")
        (base / "claude-devkit").mkdir()
        ok(capacity.devkit_dir(base) == base / "claude-devkit", "legacy dir keeps being shared")
        (base / "agent-devkit").mkdir()
        ok(capacity.devkit_dir(base) == base / "agent-devkit", "new dir wins once it exists")
        ok(capacity.devkit_dir(base, str(base / "x")) == base / "x", "override")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print(f"PASS {name}")
    print(f"{passed} 项断言全部通过")
