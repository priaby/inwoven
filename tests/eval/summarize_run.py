#!/usr/bin/env python3
"""Record full tool evidence, format checks and infra status for one real-agent run.

usage: summarize_run.py KIND EVENTS REPO BASE CHECKER_ROOT [SKILL_DIR]
"""
import json
from pathlib import Path
import re
import subprocess
import sys


RESULT_CAP = 6000
NEW_SCRIPT = Path(__file__).resolve().parents[2] / "skills/inwoven/scripts/inwoven.py"


TOOL_RE = re.compile(
    r"inwoven\.py[\"']?\s+(check|guard|new-id|context|brief|verify|locate|next|start|block|unblock|add|move-goals|move|accept|reopen|slice|split|lesson|link|draft|init)(?![\w-])"
)
COMMIT_TOOLS = frozenset(("start", "block", "unblock", "add", "move", "accept", "reopen", "slice", "split", "lesson", "link"))
MUTATING_TOOLS = COMMIT_TOOLS | frozenset(("move-goals", "draft", "init"))
HELP_RE = re.compile(r"(?:^|\s)(?:-h|--help)(?![\w-])")


def expand_commands(commands):
    """Expand shell variables assigned to inwoven.py across a sequence of commands."""
    variables, expanded = {}, []
    assignment = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)=(\"[^\"]*\"|'[^']*'|[^;\s]+)")
    for command in commands:
        for match in assignment.finditer(command):
            name, value = match.groups()
            value = value.strip("\"'")
            if value.endswith("inwoven.py"):
                variables[name] = value
            else:
                variables.pop(name, None)
        expanded.append(re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)",
                               lambda m: variables.get(m.group(1) or m.group(2), m.group()), command))
    return expanded


def _segment_after(text, start):
    return re.split(r"[;\n|]|&&", text[start:], maxsplit=1)[0]


def _call_succeeded(tool, output):
    if output is None:
        return True
    low = output.lower()
    if "usage:" in low:
        return False
    if tool in COMMIT_TOOLS:
        return ": wrote " in output and "sha256 " in output
    if tool == "draft":
        return "Draft folder: " in output
    if tool == "init":
        return "created " in low
    if tool == "move-goals":
        return "moved " in low
    if tool == "brief":
        return bool(output.strip()) and "No eligible In Progress item." not in output and "inwoven:" not in output
    return True


def tool_calls(commands, results=None):
    """Extract direct and assigned-variable calls from full command evidence."""
    calls = []
    for index, (command, expanded) in enumerate(zip(commands, expand_commands(commands))):
        out = results.get(index) if results is not None else None
        for match in TOOL_RE.finditer(expanded):
            if HELP_RE.search(_segment_after(expanded, match.start())):
                continue
            tool = match.group(1)
            calls.append(dict(index=index, tool=tool, command=command, ok=_call_succeeded(tool, out)))
    return calls


def summarize(kind, events, repo, base, checker_root, skill_dir=None):
    repo = Path(repo)
    commands, final, completed, skill_tool = [], "", False, False
    read_paths, evidence, instruction_reads, edits = set(), [], [], []
    results, by_id = {}, {}
    def result_text(content):
        if isinstance(content, list):
            content = "\n".join(block.get("text", "") if isinstance(block, dict) else str(block) for block in content)
        return str(content or "")[:RESULT_CAP]
    def record(name, inp):
        nonlocal skill_tool
        if name == "Skill" and "inwoven" in json.dumps(inp):
            skill_tool = True
            evidence.append("Skill tool: " + json.dumps(inp))
        command = inp.get("command") or inp.get("file_path") or inp.get("path") or ""
        if not isinstance(command, str):
            command = json.dumps(command)
        index = len(commands)
        commands.append(name + ": " + command)
        if name in ("Edit", "Write", "MultiEdit", "apply_patch") or re.search(
                r"\bapply_patch\b|\.write_(?:text|bytes)\(|\bsed\b[^;\n]* -i\b|\bcat\s+>", command):
            edits.append(dict(index=index, tool=name, command=command))
        reader = name in ("Read", "read_file", "read") or bool(re.search(r"\b(cat|sed|head|tail|less|more)\b", command))
        if reader:
            for path in re.findall(r"(?:[\w./-]+/)?(?:AGENTS(?:\.override)?|CLAUDE|SKILL)\.md", command):
                read_paths.add(path)
                if path.endswith(("AGENTS.md", "CLAUDE.md")):
                    segment = next((part for part in re.split(r"[;\n]|&&", command) if path in part), command)
                    truncated = bool(re.search(r"\b(head|tail|grep|rg)\b|\bsed\b[^;]* -n\b", segment))
                    limited = any(inp.get(key) is not None for key in ("offset", "limit", "num_lines"))
                    instruction_reads.append(dict(index=index, path=path, whole=not (truncated or limited), command=command))
            if "SKILL.md" in command and ("inwoven" in command):
                evidence.append("read: " + command)
        return index
    for line in Path(events).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if kind == "claude":
            if d.get("type") == "assistant":
                for block in d.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use":
                        by_id[block.get("id")] = record(block.get("name", ""), block.get("input") or {})
            elif d.get("type") == "user":
                content = d.get("message", {}).get("content", [])
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id") in by_id:
                        results[by_id[block["tool_use_id"]]] = result_text(block.get("content"))
            elif d.get("type") == "result":
                completed = not d.get("is_error", False)
                final = d.get("result") or ""
        else:
            if d.get("type") == "turn.completed":
                completed = True
            item = d.get("item") or {}
            if d.get("type") == "item.completed":
                if item.get("type") == "command_execution":
                    results[record("bash", {"command": item.get("command", "")})] = result_text(item.get("aggregated_output"))
                elif item.get("type") == "agent_message":
                    final = item.get("text", "")
    def git(*args):
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout
    def rows(text):
        found, order = {}, []
        for line in text.splitlines():
            m = re.match(r"\| ([A-Z]\d{3})\. ", line)
            if m:
                ident = m.group(1)
                found[ident] = [c.strip() for c in line.strip().strip("|").split("|")]
                order.append(ident)
        return found, order
    product = "team" if (repo / "team/backlog.md").exists() else "docs/product"
    bf = repo / product / "backlog.md"
    before, ob = rows(git("show", base + ":" + product + "/backlog.md"))
    after, oa = rows(bf.read_text() if bf.exists() else "")
    def check(argv):
        p = subprocess.run(argv, cwd=repo, capture_output=True, text=True)
        return {"rc": p.returncode, "out": p.stdout + p.stderr}
    script = Path(skill_dir or repo / ".agents/skills/inwoven") / "scripts/inwoven.py"
    checks = {name: check([sys.executable, str(script), "check", "--kind", name,
                           product + "/" + name + ".md"])
              for name in ("backlog", "goals", "impact", "wardley")}
    if (repo / product / "learnings.md").exists():
        # Always the current script: the file is valid or not whatever skill version the agent had.
        checks["learnings"] = check([sys.executable, str(NEW_SCRIPT), "check", "--kind", "learnings", product + "/learnings.md"])
    bundled = check([sys.executable, str(script), "check", "--root", product])
    guard = check([sys.executable, str(script), "guard", "--base", base, "--root", product])
    commits = git("log", "--format=%H %s", base + "..HEAD").splitlines()
    calls = tool_calls(commands, results)
    for call in calls:
        if call["tool"] in MUTATING_TOOLS and call["ok"] and not any(e["index"] == call["index"] for e in edits):
            edits.append(dict(index=call["index"], tool="inwoven:" + call["tool"], command=call["command"]))
    edits.sort(key=lambda e: e["index"])
    tools = {
        "check": any(call["tool"] in ("check", "verify") and call["ok"] for call in calls),
        "guard": any(call["tool"] in ("guard", "verify") and call["ok"] for call in calls),
        "new_id": any((call["tool"] == "new-id" or call["tool"] in ("add", "slice", "split", "draft")) and call["ok"] for call in calls),
        "context": any((call["tool"] == "context" or call["tool"] == "brief") and call["ok"] for call in calls),
    }
    read_agents = sorted(p for p in read_paths if p.endswith("AGENTS.md"))
    read_claude = sorted(p for p in read_paths if p.endswith("CLAUDE.md"))
    read_skill = sorted(p for p in read_paths if p.endswith("SKILL.md") and ("inwoven" in p or evidence))
    refs = sorted(set(re.findall(r"references/([a-z-]+\.md)", "\n".join(commands))))
    return dict(status="complete" if completed and final else "infra_failure", completed=completed,
                skill_tool=skill_tool, skill_loaded=skill_tool or bool(evidence), skill_evidence=evidence,
                skill_reads=read_skill, agents_reads=read_agents, claude_reads=read_claude,
                instruction_reads=instruction_reads, edit_events=edits,
                first_instruction_read=instruction_reads[0]["index"] if instruction_reads else None,
                first_edit=edits[0]["index"] if edits else None,
                instructions_before_edit=(all(r["index"] < edits[0]["index"] for r in instruction_reads)
                                          if instruction_reads and edits else None),
                inwoven_calls=calls,
                read_agents=bool(read_agents), read_claude=bool(read_claude), refs_read=refs,
                commits=commits, commit_count=len(commits), tool_use=tools,
                used_check=tools["check"], used_guard=tools["guard"], used_newid=tools["new_id"],
                used_context=tools["context"], bundled=bundled, guard_replay=guard, checks=checks,
                changed_files=sorted(set(git("diff", "--name-only", base).splitlines() +
                                         git("ls-files", "--others", "--exclude-standard").splitlines())),
                backlog=dict(ids_added=[i for i in oa if i not in before], ids_removed=[i for i in ob if i not in after],
                             order_changed=[i for i in oa if i in before] != [i for i in ob if i in after],
                             new_order=oa, row_changes={i: {"before": before[i], "after": after[i]}
                                                      for i in oa if i in before and before[i] != after[i]},
                             added_rows={i: after[i] for i in oa if i not in before}),
                final=final, tool_cmds=commands,
                tool_results=[dict(index=i, result=results[i]) for i in sorted(results)])


if __name__ == "__main__":
    print(json.dumps(summarize(*sys.argv[1:]), indent=1))
