"""Which tools exist and what can be done with each. No Qt here.

A tool is a git branch named like ``Audio04_QMeiaPlayer`` or a launcher script.
"""

from __future__ import annotations

import ast
import json
import platform
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from toolbox_core import discover_tools

BRANCH_NAME = re.compile(r"^([A-Za-z]+?)(\d*)_\w+$")
READY, SETUP, INSTALL, SOURCE = "ready", "setup", "install", "source"


@dataclass
class Tool:
    name: str                      # branch name == launcher stem
    category: str
    number: str
    title: str
    summary: str
    can: list = field(default_factory=list)
    glyph: str = ""
    state: str = SOURCE
    script: object = None          # toolbox_core.ToolScript
    ref: str = ""                  # git ref holding the source


def git(root: Path, *args: str) -> str:
    """Output of a git command, or an empty string if it fails."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def branches(root: Path) -> dict[str, str]:
    """Tool branches, local first, as {name: full ref}."""
    found: dict[str, str] = {}
    for prefix in ("refs/heads/", "refs/remotes/origin/"):
        for ref in git(root, "for-each-ref", "--format=%(refname)", prefix).split():
            name = ref[len(prefix):]
            if BRANCH_NAME.match(name):
                found.setdefault(name, ref)
    return found


def packageable(root: Path) -> set[str]:
    """Branches the packager can build: the BRANCHES table in packaging/package.py."""
    try:
        tree = ast.parse((root / "packaging/package.py").read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "BRANCHES":
                return set(ast.literal_eval(node.value).values())
    except (OSError, SyntaxError, ValueError):
        pass
    return set()


def release_dir(root: Path, name: str, system: str) -> Path:
    if system.startswith("win"):
        return root / "tools" / name / "windows-x86_64"
    return root / "tools" / name / f"linux-{platform.machine()}"


def state_of(root: Path, name: str, has_script: bool, can_build: bool, system: str) -> str:
    release = release_dir(root, name, system)
    windows = system.startswith("win")
    if has_script:
        manifest = release / "build-manifest.json"
        try:
            runtime = json.loads(manifest.read_text(encoding="utf-8")).get("runtime", "")
        except (OSError, ValueError):
            runtime = None
        if windows and release.is_dir():
            return READY
        if runtime is not None:
            # "../.." means a per-tool virtual environment that has to exist on this machine.
            if runtime.startswith("..") and not (release / runtime / ".venv/bin/python").exists():
                return SETUP
            return READY
        if not (root / "tools").is_dir():
            return READY           # a plain script folder without releases
    return INSTALL if can_build and not windows else SOURCE


def readme_summary(root: Path, ref: str) -> str:
    """First ordinary paragraph line of a branch's README."""
    for line in git(root, "show", f"{ref}:README.md").splitlines():
        line = line.strip()
        if line and line[0].isalnum():
            return line[:160]
    return "No description yet. Add a README.md to the branch."


def icon_bytes(root: Path, ref: str) -> bytes:
    """icon.png or icon.svg from the top of the tool's branch, if it has one."""
    if not ref:
        return b""
    for name in ("icon.png", "icon.svg"):
        try:
            done = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{name}"], capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return b""
        if done.returncode == 0:
            return done.stdout
    return b""


def load_tools(root: Path, code_dir: Path, system: str | None = None) -> list[Tool]:
    system = system or sys.platform
    try:
        known = json.loads((code_dir / "tool_catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    scripts = {script.name: script for script in discover_tools(code_dir, system)}
    refs = branches(root)
    buildable = packageable(root)
    tools = []
    for name in sorted(set(scripts) | set(refs), key=str.casefold):
        match = BRANCH_NAME.match(name)
        category, number = match.groups() if match else ("Other", "")
        info = known.get(name, {})
        ref = refs.get(name, "")
        tools.append(Tool(
            name=name, category=category, number=category + number,
            title=info.get("title") or (name.split("_", 1)[-1] if match else name),
            summary=info.get("summary") or readme_summary(root, ref),
            can=info.get("can", []), glyph=info.get("glyph", ""),
            state=state_of(root, name, name in scripts, name in buildable, system),
            script=scripts.get(name), ref=ref))
    return tools


def source_dir(root: Path, tool: Tool) -> Path:
    """Where the branch is (or will be) checked out."""
    for block in git(root, "worktree", "list", "--porcelain").split("\n\n"):
        fields = dict(line.split(" ", 1) for line in block.splitlines() if " " in line)
        if fields.get("branch") == f"refs/heads/{tool.name}" and Path(fields.get("worktree", "")).is_dir():
            return Path(fields["worktree"])
    return root / ".worktrees" / tool.name


def checkout_command(root: Path, tool: Tool) -> list[str] | None:
    """git command that checks the branch out, or None if it already is."""
    target = source_dir(root, tool)
    if target.is_dir():
        return None
    add = ["git", "-C", str(root), "worktree", "add", "-f"]  # -f: replace a stale registration
    if tool.ref.startswith("refs/heads/"):
        return add + [str(target), tool.name]
    return add + ["--track", "-b", tool.name, str(target), f"origin/{tool.name}"]


def prepare_command(root: Path, tool: Tool) -> str:
    """Shell line for the Set up / Install button."""
    if tool.state == SETUP:
        return shlex.join(["python3", str(root / "Envsetup/setup_tools.py"), tool.name])
    steps = [step for step in [checkout_command(root, tool)] if step]
    steps.append([str(root / "package.sh"), tool.name, "--setup"])
    return " && ".join(shlex.join(step) for step in steps)
