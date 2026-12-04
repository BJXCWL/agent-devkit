#!/usr/bin/env python3
"""agent-devkit multi-platform renderer & installer (stdlib only).

The canonical source is the Claude Code plugin in `plugins/devkit` (also consumed as-is by ZCode,
which reads Claude plugin marketplaces). Every other host gets a rendered copy:

  skills   `dev` -> `devkit-dev`, `${CLAUDE_PLUGIN_ROOT}` -> absolute runtime path, bash `worker.sh`
           calls -> cross-platform `python worker.py ...` (PowerShell here-strings on Windows),
           `/devkit:x` commands -> `devkit-x` skills.
  hooks    one route.py / guard.py pair speaks each host's dialect via `--platform`.
  rules    `platforms/rules.md` rendered into the host's rule / context file.

Usage:
  python tools/devkit.py list
  python tools/devkit.py install <platform...|all> [--hooks] [--rules] [--force] [--dry-run] [--home DIR]
  python tools/devkit.py uninstall <platform...> [--dry-run] [--home DIR]
  python tools/devkit.py build <platform> --out DIR
  python tools/devkit.py sync [--quiet] [--project DIR | --project-if-marked [DIR]] [--home DIR]
      Refresh every host already installed on this machine from this checkout (Claude Code plugin cache
      for a local-directory marketplace, Codex runtime/skills/rules block, Antigravity bundle), write only
      what differs, and copy ~/.claude/CLAUDE.md into a marked block of ~/.codex/AGENTS.md and
      ~/.gemini/GEMINI.md (plus a project's CLAUDE.md into its AGENTS.md) so every CLI follows one rule set.
      Refuses to run when a source file is ciphertext (transparent-encryption software), so a broken
      file never spreads to the other hosts.

Platforms: claude, zcode, codex, gemini, antigravity, dsh
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CORE = REPO / "plugins" / "devkit"
PLATFORM_DIR = REPO / "platforms"
MARKER_FILE = ".agent-devkit.json"
RULES_BEGIN = "<!-- agent-devkit:begin -->"
RULES_END = "<!-- agent-devkit:end -->"
HOOK_TAG = "agent-devkit"  # substring present in every hook command we own (via the runtime path)

PLATFORMS = {
    "claude": "Claude Code（官方插件市场，原生命名空间 /devkit:*）",
    "zcode": "ZCode（兼容 Claude 插件市场；本地安装为 ~/.zcode/skills/devkit-*）",
    "codex": "OpenAI Codex CLI / App（~/.codex/skills + hooks.json + AGENTS.md）",
    "gemini": "Gemini CLI（扩展 ~/.gemini/extensions/agent-devkit）",
    "antigravity": "Google Antigravity（插件 ~/.gemini/config/plugins/devkit）",
    "dsh": "DeepSeek Harness（~/.dsh/skills；钩子需 hooks-claude-code 桥接）",
}
LABELS = {
    "claude": "Claude Code", "zcode": "ZCode", "codex": "Codex", "gemini": "Gemini CLI",
    "antigravity": "Antigravity", "dsh": "DeepSeek Harness",
}
SKILL_NAMES = "discover|architect|uiux|dev|debug|test|review|taste|diagram|doctor|status|brief|adapt"
ENV_FLAGS = {"TASK": "--task", "RESUME": "--resume", "MODEL": "--model",
             "EXECUTOR": "--executor", "AGY_MODEL": "--agy-model"}


# ----------------------------------------------------------------------------------------------
# paths
# ----------------------------------------------------------------------------------------------
class Layout:
    def __init__(self, home: Path):
        self.home = home
        xdg_data = os.environ.get("XDG_DATA_HOME") if home == Path.home() else None
        self.runtime = Path(xdg_data) / "agent-devkit" if xdg_data else home / ".local" / "share" / "agent-devkit"
        # Backups live under the data dir, never the state dir: creating `state/agent-devkit` would flip
        # capacity/ledger off a legacy `state/claude-devkit` and hide existing ledgers, Taste and slots.
        self.backups = self.runtime / "backups"
        dsh_home = os.environ.get("DSH_HOME") if home == Path.home() else None
        self.dsh_home = Path(dsh_home) if dsh_home else home / ".dsh"

    def bundle_dir(self, platform: str) -> Path | None:
        if platform == "antigravity":
            return self.home / ".gemini" / "config" / "plugins" / "devkit"
        if platform == "gemini":
            return self.home / ".gemini" / "extensions" / "agent-devkit"
        return None

    def skills_dir(self, platform: str) -> Path | None:
        return {
            "codex": self.home / ".codex" / "skills",
            "zcode": self.home / ".zcode" / "skills",
            "dsh": self.dsh_home / "skills",
        }.get(platform)

    def rules_file(self, platform: str) -> Path | None:
        return {"codex": self.home / ".codex" / "AGENTS.md", "zcode": self.home / ".zcode" / "AGENTS.md"}.get(platform)

    def hooks_file(self, platform: str) -> Path | None:
        return {"codex": self.home / ".codex" / "hooks.json"}.get(platform)

    def root_for(self, platform: str) -> Path:
        return self.bundle_dir(platform) or self.runtime


def version() -> str:
    return json.loads((CORE / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


def posix(p: Path) -> str:
    return str(p).replace("\\", "/")


def default_shell() -> str:
    return "powershell" if os.name == "nt" else "bash"


# ----------------------------------------------------------------------------------------------
# rendering
# ----------------------------------------------------------------------------------------------
class Ctx:
    def __init__(self, platform: str, root: Path, shell: str | None = None):
        self.platform = platform
        self.root = posix(root)
        self.worker = f"{self.root}/scripts/worker.py"
        self.shell = shell or default_shell()


def _env_to_flags(prefix: str) -> tuple[str, str]:
    """`DEVKIT_TASK=T-01 DEVKIT_MODEL=visual ` -> ('--task T-01 --model visual', leftover-env)."""
    flags, rest = [], []
    for key, val in re.findall(r"DEVKIT_([A-Z_]+)=(\S+)", prefix):
        flag = ENV_FLAGS.get(key)
        (flags.append(f"{flag} {val}") if flag else rest.append(f"DEVKIT_{key}={val}"))
    return " ".join(flags), " ".join(rest)


def _convert_heredocs(text: str, ctx: Ctx) -> str:
    """Turn bash heredoc task briefs inside fenced code into PowerShell here-string pipes."""
    if ctx.shell != "powershell":
        return text
    fence = re.compile(r"(?P<ind>[ \t]*)```(?:bash|sh)?\n(?P<body>.*?)\n(?P=ind)```", re.S)
    heredoc = re.compile(r"^(?P<ind>[ \t]*)(?P<cmd>.+?)\s*<<-?\s*'(?P<tag>\w+)'\n(?P<doc>.*?)\n[ \t]*(?P=tag)[ \t]*$", re.S | re.M)

    def fix_block(m: re.Match) -> str:
        body = m.group("body")
        if "<<" not in body:
            return m.group(0)
        new = heredoc.sub(lambda h: f"{h['ind']}@'\n{h['doc']}\n{h['ind']}'@ | {h['cmd']}", body)
        return f"{m.group('ind')}```powershell\n{new}\n{m.group('ind')}```"

    return fence.sub(fix_block, text)


def render_text(text: str, ctx: Ctx) -> str:
    text = text.replace("\r\n", "\n")
    text = text.replace("${CLAUDE_PLUGIN_ROOT}", ctx.root)
    worker_sh = re.escape(f'bash "{ctx.root}/scripts/worker.sh"')
    # env-prefixed worker.sh calls -> python worker.py <action> --flags
    def env_call(m: re.Match) -> str:
        flags, rest = _env_to_flags(m.group("env"))
        head = f"{rest} " if rest else ""
        return f'{head}python "{ctx.worker}" {m.group("act")}' + (f" {flags}" if flags else "")
    text = re.sub(rf"(?P<env>(?:DEVKIT_[A-Z_]+=\S+\s+)+){worker_sh}\s+(?P<act>\w+)", env_call, text)
    text = re.sub(worker_sh, f'python "{ctx.worker}"', text)
    text = _convert_heredocs(text, ctx)
    # agent-worker sub-commands have native worker.py equivalents (no Git Bash shebang trouble)
    text = re.sub(r"agent-worker --task (\S+) --handover", rf'python "{ctx.worker}" handover --task \1', text)
    for sub in ("review", "verdict", "models"):
        text = text.replace(f"agent-worker --{sub}", f'python "{ctx.worker}" {sub}')
    # prose env knobs -> CLI flags
    text = re.sub(r"`DEVKIT_(MODEL|EXECUTOR|AGY_MODEL|TASK|RESUME)=([^`]*)`",
                  lambda m: f"`{ENV_FLAGS[m.group(1)]} {m.group(2)}`", text)
    text = re.sub(r"worker\.sh\b", "worker.py", text)
    # Claude-plugin namespace -> flat skill names
    text = re.sub(r"/devkit:(\w+)", r"devkit-\1", text)
    text = re.sub(r"`devkit:(\w+)`", r"`devkit-\1`", text)
    text = text.replace("$ARGUMENTS", "（用户本轮的请求）")
    # host-specific wording
    if ctx.shell == "powershell":
        text = text.replace("用带单引号的 heredoc，分隔符选不会出现在正文中的",
                            "任务单用 PowerShell 单引号 here-string（`@'` 起、`'@` 顶格收）经管道传入，或写入临时文件传 `--brief-file`")
        text = text.replace("heredoc", "here-string")
    else:
        text = text.replace("用带单引号的 heredoc，分隔符选不会出现在正文中的",
                            "用带单引号的 heredoc（或 `--brief-file`），分隔符选不会出现在正文中的")
    text = text.replace("放 `run_in_background` 跑", "放后台运行").replace("放 `run_in_background` 运行", "后台运行")
    text = text.replace("`run_in_background`", "后台运行")
    text = text.replace("用 Bash 从", "用终端从")
    text = text.replace("Thin-Claude", "Thin-Hub").replace("Claude 主会话", "主会话")
    text = re.sub(r" ?Claude ?(?=仅|上下文|编码上下文|会话|发起|只复核|复核|的每一份额度)", "主会话", text)
    # remaining "Claude as the hub" wording (CLI lists such as "Python、Claude、Codex" stay untouched)
    text = text.replace("多个 Claude Code 会话", "多个 Agent 会话").replace("Claude Code", "主会话 Agent")
    text = re.sub(r"(?<![、\w])Claude(?![\w.\-、])", "主会话", text)
    text = re.sub(r" ?(?:`/clear` 或 `/compact`|`/clear`) ?", "新开会话或压缩上下文", text)
    # sibling-skill references: `discover` -> `devkit-discover`, "先用 discover" -> "先用 devkit-discover"
    # (not inside slash lists such as ledger kinds `backend`/`uiux`/`test`, nor agent-worker modes `plan` / `review`)
    text = re.sub(rf"(?<![/`])(?<!`plan` / )`({SKILL_NAMES})`(?!/)", r"`devkit-\1`", text)
    text = re.sub(rf"(先用|再用|交给|交棒给|进入|用) ({SKILL_NAMES})(?![\w-])", r"\1 devkit-\2", text)
    return text


def _split_frontmatter(text: str) -> tuple[list[str], str]:
    if not text.startswith("---\n"):
        return [], text
    end = text.index("\n---", 4)
    return text[4:end].split("\n"), text[end + 4:].lstrip("\n")


def render_skill_md(text: str, name: str, ctx: Ctx) -> str:
    text = render_text(text, ctx)
    fm, body = _split_frontmatter(text)
    out = [f"name: devkit-{name}"]
    for line in fm:
        if line.startswith(("name:", "argument-hint:")):
            continue
        if line.startswith("description:"):
            line = re.sub(r"\s*不需要用户输入 \S+?。", "", line)
        out.append(line)
    return "---\n" + "\n".join(out) + "\n---\n\n" + body


def render_rules(ctx: Ctx) -> str:
    text = (PLATFORM_DIR / "rules.md").read_text(encoding="utf-8")
    return (text.replace("{{ROOT}}", ctx.root).replace("{{WORKER}}", ctx.worker)
            .replace("{{PLATFORM_LABEL}}", LABELS.get(ctx.platform, ctx.platform)))


def render_template(rel: str, ctx: Ctx) -> str:
    text = (PLATFORM_DIR / rel).read_text(encoding="utf-8")
    return text.replace("{{ROOT}}", ctx.root).replace("{{VERSION}}", version())


# ----------------------------------------------------------------------------------------------
# file operations (all go through Plan so --dry-run can print instead of act)
# ----------------------------------------------------------------------------------------------
class Plan:
    def __init__(self, dry_run: bool):
        self.dry = dry_run
        self.log: list[str] = []

    def note(self, msg: str) -> None:
        self.log.append(msg)
        print(("[dry-run] " if self.dry else "") + msg)

    def write(self, path: Path, content: str) -> None:
        self.note(f"写入 {path}")
        if not self.dry:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")

    def copy(self, src: Path, dst: Path) -> None:
        if not self.dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    def remove_tree(self, path: Path, backup_root: Path | None = None) -> None:
        if not path.exists():
            return
        if backup_root is not None:
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            target = backup_root / f"{path.name}-{stamp}"
            self.note(f"备份 {path} -> {target}")
            if not self.dry:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(target))
            return
        self.note(f"删除 {path}")
        if not self.dry:
            try:
                shutil.rmtree(path)
            except PermissionError:
                # On Windows, a running host (e.g. Antigravity) may hold a directory handle on the
                # plugin root itself; clear children in place so subsequent writes succeed cleanly.
                if path.is_dir():
                    for child in list(path.iterdir()):
                        if child.is_dir() and not child.is_symlink():
                            shutil.rmtree(child, ignore_errors=True)
                        else:
                            try:
                                child.unlink(missing_ok=True)
                            except OSError:
                                pass
                else:
                    raise


def _owned(path: Path) -> bool:
    return (path / MARKER_FILE).is_file()


def _marker(platform: str) -> str:
    return json.dumps({"name": "agent-devkit", "version": version(), "platform": platform,
                       "source": posix(REPO)}, ensure_ascii=False, indent=2) + "\n"


def copy_scripts(plan: Plan, dst: Path) -> None:
    plan.note(f"同步脚本与资源 -> {dst / 'scripts'}, {dst / 'assets'}")
    for sub in ("scripts", "assets"):
        for src in sorted((CORE / sub).iterdir()) if (CORE / sub).is_dir() else []:
            if src.is_file() and src.suffix != ".pyc":
                plan.copy(src, dst / sub / src.name)


def write_references(plan: Plan, dst: Path, ctx: Ctx) -> None:
    for src in sorted((CORE / "references").glob("*.md")):
        plan.write(dst / "references" / src.name, render_text(src.read_text(encoding="utf-8"), ctx))


def skill_sources():
    """Yield (name, SKILL.md text, extra files dir or None) for 9 skills + 4 commands-as-skills."""
    for d in sorted((CORE / "skills").iterdir()):
        if (d / "SKILL.md").is_file():
            yield d.name, (d / "SKILL.md").read_text(encoding="utf-8"), d
    for f in sorted((CORE / "commands").glob("*.md")):
        yield f.stem, f.read_text(encoding="utf-8"), None


def write_skills(plan: Plan, skills_root: Path, ctx: Ctx, force: bool, wipe_owned: bool = True) -> None:
    for name, text, extra in skill_sources():
        target = skills_root / f"devkit-{name}"
        if target.exists():
            if not _owned(target) and not force:
                plan.note(f"跳过 {target}（同名技能不是 agent-devkit 安装的；确认可覆盖后加 --force）")
                continue
            if wipe_owned:
                plan.remove_tree(target)
        plan.write(target / "SKILL.md", render_skill_md(text, name, ctx))
        if extra is not None:
            for f in sorted(extra.rglob("*")):
                if f.is_file() and f.name != "SKILL.md":
                    rel = f.relative_to(extra)
                    if f.suffix == ".md":
                        plan.write(target / rel, render_text(f.read_text(encoding="utf-8"), ctx))
                    else:
                        plan.copy(f, target / rel)
        plan.write(target / MARKER_FILE, _marker(ctx.platform))


def upsert_rules(plan: Plan, path: Path, body: str) -> None:
    block = f"{RULES_BEGIN}\n{body.rstrip()}\n{RULES_END}\n"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    pat = re.compile(re.escape(RULES_BEGIN) + r".*?" + re.escape(RULES_END) + r"\n?", re.S)
    new = pat.sub(lambda _: block, old) if pat.search(old) else (old + ("\n" if old and not old.endswith("\n") else "") + ("\n" if old else "") + block)
    plan.write(path, new)


def strip_rules(plan: Plan, path: Path) -> None:
    if not path.exists():
        return
    old = path.read_text(encoding="utf-8")
    pat = re.compile(r"\n?" + re.escape(RULES_BEGIN) + r".*?" + re.escape(RULES_END) + r"\n?", re.S)
    if pat.search(old):
        plan.write(path, pat.sub("\n", old).rstrip("\n") + "\n")


def _is_ours(hook: dict) -> bool:
    cmd = str(hook.get("command") or "")
    return HOOK_TAG in cmd and ("route.py" in cmd or "guard.py" in cmd)


def merge_hooks(plan: Plan, path: Path, ours: dict, remove_only: bool = False) -> None:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() and path.read_text(encoding="utf-8").strip() else {}
    events = data.setdefault("hooks", {})
    for event in list(events):
        kept = []
        for group in events[event]:
            hooks = [h for h in group.get("hooks", []) if not _is_ours(h)]
            if hooks:
                kept.append({**group, "hooks": hooks})
        events[event] = kept
        if not kept:
            del events[event]
    if not remove_only:
        for event, groups in ours["hooks"].items():
            events.setdefault(event, []).extend(groups)
    if path.exists() and not plan.dry:
        backup = path.with_name(path.name + f".bak-agent-devkit")
        shutil.copy2(path, backup)
        plan.note(f"备份 {path} -> {backup}")
    plan.write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


# ----------------------------------------------------------------------------------------------
# platform installers
# ----------------------------------------------------------------------------------------------
def install_bundle(plan: Plan, layout: Layout, platform: str, force: bool) -> None:
    root = layout.bundle_dir(platform)
    ctx = Ctx(platform, root)
    if root.exists():
        plan.remove_tree(root, None if _owned(root) else layout.backups)
    copy_scripts(plan, root)
    write_references(plan, root, ctx)
    write_skills(plan, root / "skills", ctx, force=True, wipe_owned=False)
    if platform == "antigravity":
        plan.write(root / "plugin.json", render_template("antigravity/plugin.json", ctx))
        plan.write(root / "hooks.json", render_template("antigravity/hooks.json", ctx))
        plan.write(root / "rules" / "AGENTS.md", render_rules(ctx))
        plan.copy(PLATFORM_DIR / "antigravity" / "logo.svg", root / "assets" / "logo.svg")
    else:  # gemini
        plan.write(root / "gemini-extension.json", render_template("gemini/gemini-extension.json", ctx))
        plan.write(root / "hooks" / "hooks.json", render_template("gemini/hooks.json", ctx))
        plan.write(root / "GEMINI.md", render_rules(ctx))
    plan.write(root / MARKER_FILE, _marker(platform))


def install_runtime(plan: Plan, layout: Layout) -> None:
    ctx = Ctx("shared", layout.runtime)
    copy_scripts(plan, layout.runtime)
    write_references(plan, layout.runtime, ctx)
    plan.write(layout.runtime / MARKER_FILE, _marker("shared"))


def install(platform: str, layout: Layout, plan: Plan, hooks: bool, rules: bool, force: bool) -> None:
    print(f"\n== {platform}: {PLATFORMS[platform]}")
    if platform == "claude":
        plan.note("Claude Code 直接装仓库内插件（不经渲染）：")
        plan.note(f"  claude plugin marketplace add \"{posix(REPO)}\"   # 或 BJXCWL/agent-devkit")
        plan.note("  claude plugin install devkit@agent-devkit")
        return
    if platform in ("antigravity", "gemini"):
        install_bundle(plan, layout, platform, force)
        if platform == "gemini":
            plan.note("Gemini CLI：重启后 `/extensions list` 应能看到 agent-devkit；技能与钩子随扩展加载。")
        return
    install_runtime(plan, layout)
    ctx = Ctx(platform, layout.runtime)
    write_skills(plan, layout.skills_dir(platform), ctx, force)
    rf = layout.rules_file(platform)
    if rules and rf:
        upsert_rules(plan, rf, render_rules(ctx))
    elif rf:
        plan.note(f"未写入全局规则（需要时加 --rules，写到 {rf} 的标记块内）")
    hf = layout.hooks_file(platform)
    if hooks and hf:
        merge_hooks(plan, hf, json.loads(render_template(f"{platform}/hooks.json", ctx)))
        if platform == "codex":
            plan.note("Codex：新钩子需在 Codex 中运行 /hooks 审查并信任后才生效。")
    elif hf:
        plan.note(f"未注册钩子（需要时加 --hooks，合并进 {hf}）")
    if platform == "zcode":
        plan.note("ZCode 也可在 设置 → 插件 → 添加市场 BJXCWL/agent-devkit 安装 devkit（含路由钩子）；二选一，避免技能重复。")
    if platform == "dsh":
        plan.note("DeepSeek Harness：技能已放入用户技能根；钩子需挂 hooks-claude-code 桥接插件后复用 Claude 版 hooks.json。")


def uninstall(platform: str, layout: Layout, plan: Plan) -> None:
    print(f"\n== 卸载 {platform}")
    if platform == "claude":
        plan.note("Claude Code：运行 `claude plugin uninstall devkit@agent-devkit`。")
        return
    bundle = layout.bundle_dir(platform)
    if bundle is not None:
        if bundle.exists() and _owned(bundle):
            plan.remove_tree(bundle)
        else:
            plan.note(f"跳过 {bundle}（不存在或不是 agent-devkit 安装的）")
        return
    sd = layout.skills_dir(platform)
    for d in sorted(sd.glob("devkit-*")) if sd and sd.exists() else []:
        if _owned(d):
            plan.remove_tree(d)
    if layout.rules_file(platform):
        strip_rules(plan, layout.rules_file(platform))
    hf = layout.hooks_file(platform)
    if hf and hf.exists():
        merge_hooks(plan, hf, {"hooks": {}}, remove_only=True)


def build(platform: str, out: Path) -> None:
    """Render one platform's tree into `out` (paths inside point at `out`); used by tests and packaging."""
    plan = Plan(dry_run=False)
    if platform in ("antigravity", "gemini"):
        layout = Layout(out)
        fake = out / ("antigravity" if platform == "antigravity" else "gemini")
        layout.bundle_dir = lambda p, _f=fake: _f  # type: ignore[assignment]
        install_bundle(plan, layout, platform, force=True)
    else:
        ctx = Ctx(platform, out / "runtime")
        copy_scripts(plan, out / "runtime")
        write_references(plan, out / "runtime", ctx)
        write_skills(plan, out / "skills", ctx, force=True)
        plan.write(out / "rules.md", render_rules(ctx))
        if (PLATFORM_DIR / platform / "hooks.json").is_file():
            plan.write(out / "hooks.json", render_template(f"{platform}/hooks.json", ctx))


# ----------------------------------------------------------------------------------------------
# sync: keep every installed host identical to this repo + the user's Claude Code rules
# ----------------------------------------------------------------------------------------------
SHARED_BEGIN = "<!-- agent-devkit:shared-rules:begin -->"
SHARED_END = "<!-- agent-devkit:shared-rules:end -->"
AGY_RULE_CAP = 24_000  # Antigravity truncates a single rule file beyond this many bytes


def _encrypted(path: Path) -> bool:
    """Transparent-encryption software may rewrite files as 4096 zero bytes + ciphertext."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(16)
    except OSError:
        return False
    return len(head) == 16 and head == b"\0" * 16


class SyncPlan(Plan):
    """Plan that only writes what differs and prunes leftovers instead of wiping trees first."""

    def __init__(self, quiet: bool):
        super().__init__(dry_run=False)
        self.quiet = quiet
        self.changed: list[Path] = []
        self.touched: set[Path] = set()
        self.prune_roots: set[Path] = set()
        self.bad_writes: list[Path] = []

    def note(self, msg: str) -> None:
        if not self.quiet:
            print(msg)

    def _land(self, path: Path, data: bytes) -> None:
        self.touched.add(Path(os.path.abspath(path)))
        if path.is_file() and path.read_bytes() == data:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.changed.append(path)
        if data[:16] != b"\0" * 16 and _encrypted(path):
            self.bad_writes.append(path)
        self.note(f"更新 {path}")

    def write(self, path: Path, content: str) -> None:
        self._land(path, content.replace("\r\n", "\n").encode("utf-8"))

    def copy(self, src: Path, dst: Path) -> None:
        self._land(dst, src.read_bytes())

    def remove_tree(self, path: Path, backup_root: Path | None = None) -> None:
        if backup_root is not None:  # not ours: keep the installer's back-up-and-replace behaviour
            return super().remove_tree(path, backup_root)
        self.prune_roots.add(Path(os.path.abspath(path)))

    def prune(self, keep_dirs: tuple[str, ...] = ("backups", "__pycache__")) -> None:
        for root in sorted(self.prune_roots):
            if not root.is_dir():
                continue
            for f in sorted(root.rglob("*"), reverse=True):
                if any(part in keep_dirs for part in f.relative_to(root).parts):
                    continue
                if f.is_file() and Path(os.path.abspath(f)) not in self.touched:
                    f.unlink()
                    self.changed.append(f)
                    self.note(f"删除多余文件 {f}")
                elif f.is_dir() and not any(f.iterdir()):
                    f.rmdir()


def _sources_encrypted() -> list[Path]:
    roots = [CORE, PLATFORM_DIR, REPO / "tools"]
    return [p for r in roots for p in r.rglob("*") if p.is_file() and "__pycache__" not in p.parts and _encrypted(p)]


def _claude_cache_dirs(home: Path) -> list[Path]:
    """Claude Code install dirs of devkit whose marketplace is this very checkout (local-directory source)."""
    try:
        markets = json.loads((home / ".claude" / "plugins" / "known_marketplaces.json").read_text(encoding="utf-8"))
        installed = json.loads((home / ".claude" / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    ours = {name for name, m in markets.items()
            if (m.get("source") or {}).get("source") == "directory"
            and os.path.normcase(os.path.abspath((m["source"].get("path") or ""))) == os.path.normcase(str(REPO))}
    dirs = []
    for key, entries in (installed.get("plugins") or {}).items():
        plugin, _, market = key.partition("@")
        if plugin == "devkit" and market in ours:
            for e in entries:
                p = Path(e.get("installPath") or "")
                if p.is_dir() and (home / ".claude" / "plugins" / "cache") in p.parents:
                    dirs.append(p)
    return dirs


def render_shared_rules(text: str, source: Path, label: str, worker: str, memory_index: Path | None) -> str:
    text = text.replace("\r\n", "\n").strip("\n")
    text = re.sub(r"/devkit:(\w+)", r"devkit-\1", text)
    text = re.sub(r"\bdevkit:(\w+)", r"devkit-\1", text)
    pre = [
        f"> 本段由 `{posix(source)}` 自动同步（`python tools/devkit.py sync`），改规则改源文件，不改这里。",
        f"> 原文写给 Claude Code，在 {label} 里按同义理解：Read / Grep / Glob 指本工具的读文件与搜索；"
        "`run_in_background` 指后台运行；技能（Skill）指同名技能，devkit 技能叫 `devkit-<阶段>`，"
        f"`worker.sh <动作>` 用 `python \"{worker}\" <动作>`；子 Agent 没有就自己做。",
        "> 被上位 Agent 派活时（提示开头写明），以派活边界为准：本段里主会话的派工、合并、验收、ONES 流转等职责不适用。",
    ]
    if memory_index is not None and memory_index.is_file():
        pre.append(f"> Claude Code 在本项目记下的偏好与事实：`{posix(memory_index)}`（一行一条，开工按需读相关条目，照做）。")
    return "\n".join(pre) + "\n\n" + text


def upsert_block(plan: Plan, path: Path, begin: str, end: str, body: str, top: bool) -> None:
    block = f"{begin}\n{body.rstrip()}\n{end}\n"
    old = path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.exists() else ""
    pat = re.compile(re.escape(begin) + r".*?" + re.escape(end) + r"\n?", re.S)
    if pat.search(old):
        new = pat.sub(lambda _: block, old)
    elif top:
        new = block + ("\n" + old if old else "")
    else:
        new = old + ("\n" if old and not old.endswith("\n") else "") + ("\n" if old else "") + block
    plan.write(path, new)


def _claude_memory_index(home: Path, project: Path) -> Path:
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(project))
    return home / ".claude" / "projects" / slug / "memory" / "MEMORY.md"


def sync(layout: Layout, plan: SyncPlan, project: Path | None, project_if_marked: bool) -> list[str]:
    """Bring Claude Code's plugin cache, Codex and Antigravity up to date; returns warnings."""
    warn: list[str] = []
    home = layout.home
    # 1) Claude Code's own copy (installed from this checkout as a local-directory marketplace)
    for cache in _claude_cache_dirs(home):
        for src in CORE.rglob("*"):
            if src.is_file() and "__pycache__" not in src.parts:
                plan.copy(src, cache / src.relative_to(CORE))
    out = io.StringIO()
    with contextlib.redirect_stdout(out if plan.quiet else sys.stdout):
        # 2) Codex: runtime + flat skills + rules block (hooks are trusted per-definition in Codex: left alone)
        if (home / ".codex").is_dir():
            install("codex", layout, plan, hooks=False, rules=(home / ".codex" / "AGENTS.md").exists(), force=False)
            plan.prune_roots.add(Path(os.path.abspath(layout.runtime)))
        # 3) Antigravity bundle
        if (home / ".gemini" / "config" / "plugins" / "devkit").is_dir():
            install("antigravity", layout, plan, hooks=False, rules=False, force=False)
    # 4) one set of personal rules for every host
    src = home / ".claude" / "CLAUDE.md"
    if src.is_file():
        text = src.read_text(encoding="utf-8")
        targets = []
        if (home / ".codex").is_dir():
            targets.append((home / ".codex" / "AGENTS.md", "Codex", posix(layout.runtime / "scripts" / "worker.py")))
        if (home / ".gemini").is_dir():
            agy_root = layout.bundle_dir("antigravity")
            targets.append((home / ".gemini" / "GEMINI.md", "Antigravity（agy）", posix(agy_root / "scripts" / "worker.py")))
        for dst, label, worker in targets:
            upsert_block(plan, dst, SHARED_BEGIN, SHARED_END, render_shared_rules(text, src, label, worker, None), top=True)
    # 5) project rules: CLAUDE.md -> AGENTS.md (read by Codex and Antigravity)
    if project is not None:
        psrc, pdst = project / "CLAUDE.md", project / "AGENTS.md"
        marked = pdst.is_file() and SHARED_BEGIN in pdst.read_text(encoding="utf-8")
        if psrc.is_file() and (marked or not project_if_marked):
            body = render_shared_rules(psrc.read_text(encoding="utf-8"), psrc, "Codex / Antigravity",
                                       posix(layout.runtime / "scripts" / "worker.py"), _claude_memory_index(home, project))
            upsert_block(plan, pdst, SHARED_BEGIN, SHARED_END, body, top=True)
            if pdst.is_file() and pdst.stat().st_size > AGY_RULE_CAP:
                warn.append(f"{pdst} 有 {pdst.stat().st_size} 字节，超过 Antigravity 单个规则文件 {AGY_RULE_CAP} 字节上限，尾部会被截断")
    plan.prune()
    if plan.bad_writes:
        warn.append("这些文件写完后被加密软件改成了密文，对应工具读不了：" + "、".join(map(str, plan.bad_writes[:5]))
                    + "（不要从 Antigravity 会话里跑同步；在 Claude Code 里重跑 `python tools/devkit.py sync`）")
    return warn


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="devkit.py", description="agent-devkit 多平台渲染与安装")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="列出支持的平台与本机检测结果")
    for name in ("install", "uninstall"):
        p = sub.add_parser(name)
        p.add_argument("platforms", nargs="+", help="平台名或 all")
        p.add_argument("--dry-run", action="store_true")
        p.add_argument("--home", default=str(Path.home()), help="目标家目录（测试用）")
        if name == "install":
            p.add_argument("--hooks", action="store_true", help="合并钩子到共享配置（Codex）")
            p.add_argument("--rules", action="store_true", help="写全局规则标记块（Codex / ZCode）")
            p.add_argument("--force", action="store_true", help="覆盖非本工具安装的同名技能")
    b = sub.add_parser("build")
    b.add_argument("platform", choices=sorted(PLATFORMS))
    b.add_argument("--out", required=True)
    s = sub.add_parser("sync", help="把本仓与 ~/.claude/CLAUDE.md 同步到已安装的 Claude Code 缓存、Codex、Antigravity")
    s.add_argument("--home", default=str(Path.home()))
    s.add_argument("--quiet", action="store_true", help="没变化不输出（会话开始钩子用）")
    s.add_argument("--project", help="项目目录：把其 CLAUDE.md 同步进同目录 AGENTS.md 的共用段")
    s.add_argument("--project-if-marked", nargs="?", const="", default=None,
                   help="同 --project，但只在 AGENTS.md 已有共用段时更新；不给目录时取 CLAUDE_PROJECT_DIR 或当前目录")
    args = ap.parse_args(argv)

    if args.cmd == "sync":
        bad = _sources_encrypted()
        if bad:
            print("devkit sync 已停止：源目录里这些文件是密文（被加密软件改写），同步会把坏文件扩散到各工具："
                  + "、".join(posix(p.relative_to(REPO)) for p in bad[:6])
                  + "。先用 git 历史或会话记录还原明文再同步。")
            return 3
        layout = Layout(Path(args.home).resolve())
        plan = SyncPlan(args.quiet)
        project, if_marked = None, False
        if args.project:
            project = Path(args.project).resolve()
        elif args.project_if_marked is not None:
            project = Path(args.project_if_marked or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
            if_marked = True
        warn = sync(layout, plan, project, if_marked)
        if plan.changed:
            print(f"devkit sync：{len(plan.changed)} 个文件已同步到 Claude Code / Codex / Antigravity（v{version()}）")
        for w in warn:
            print("devkit sync 警告：" + w)
        return 2 if warn else 0

    if args.cmd == "list":
        layout = Layout(Path.home())
        import shutil as _sh
        home = Path.home()
        probes = {"claude": (home / ".claude").exists() or bool(_sh.which("claude")),
                  "zcode": (home / ".zcode").exists(),
                  "codex": (home / ".codex").exists() or bool(_sh.which("codex")),
                  "gemini": bool(_sh.which("gemini")) or (home / ".gemini" / "settings.json").exists(),
                  "antigravity": (home / ".gemini" / "config").exists() or bool(_sh.which("agy")),
                  "dsh": layout.dsh_home.exists() or bool(_sh.which("dsh"))}
        for name, desc in PLATFORMS.items():
            print(f"{name:<12} {'已检测到' if probes[name] else '未检测到'}  {desc}")
        return 0
    if args.cmd == "build":
        out = Path(args.out).resolve()
        build(args.platform, out)
        return 0

    names = list(PLATFORMS) if args.platforms == ["all"] else args.platforms
    bad = [n for n in names if n not in PLATFORMS]
    if bad:
        ap.error(f"未知平台: {', '.join(bad)}（可选：{', '.join(PLATFORMS)}）")
    layout = Layout(Path(args.home).resolve())
    plan = Plan(args.dry_run)
    for name in names:
        if args.cmd == "install":
            install(name, layout, plan, args.hooks, args.rules, args.force)
        else:
            uninstall(name, layout, plan)
    return 0


if __name__ == "__main__":
    sys.exit(main())
