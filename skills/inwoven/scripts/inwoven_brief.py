"""One read-only item brief from the local product files (`brief ID [--json]`). Python 3.9+, standard library only.

The controls parser and the goal and map matching repeat the hosted product's rules; tests hold them together.
"""
import json
import re
import shutil
import subprocess
import unicodedata

MARKER = "Inwoven controls: "
ACTIONS = ("view-impact", "start-work", "done", "rename", "move-top", "add-item", "save", "goals", "connect",
           "choose-item", "copy-id", "open-related")
LINK = re.compile(r"https?://[^\s<>\"'`|\\\[\]{}]+", re.I)
# read_impact messages after which the hosted parser reads that goal's whole section as no map
BROKEN = ("use list lines", "empty text", "indentation matches", "deeper than", "leaf must be", "empty or duplicate goal")


def parse_controls(app, cell):
    """A trimmed Core Job cell as (visible job, ((key, hint), ...)); any invalid part keeps the whole cell as text."""
    head, marker, tail = cell.rpartition(MARKER)
    if head.startswith(MARKER) or "<br>" + MARKER in head:
        return cell, ()
    if not marker or (head and not head.endswith("<br>")) or len(tail) > 12000:
        return cell, ()
    try:
        pairs = json.loads(tail)
    except (ValueError, RecursionError):
        return cell, ()
    if not isinstance(pairs, list) or not 0 < len(pairs) <= len(ACTIONS):
        return cell, ()
    result, kinds = [], set()
    for pair in pairs:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(x, str) for x in pair)):
            return cell, ()
        name, hint = pair
        kind, colon, target = name.partition(":")
        if (kind not in ACTIONS or kind in kinds or (kind == "open-related") != bool(colon)
                or (colon and not re.fullmatch(app.ID, target)) or len(hint) > 120
                or any(unicodedata.category(c) in ("Cc", "Cs", "Cf") and c != "\u200d" for c in hint)):
            return cell, ()
        kinds.add(kind)
        result.append((name, hint.strip()))
    return head[:-4] if head else "", tuple(result)


def links(*texts):
    found = []
    for text in texts:
        for url in LINK.findall(text):
            while url[-1] in ".,;:!?*_~" or (url[-1] == ")" and url.count(")") > url.count("(")):
                url = url[:-1]
            if not url.endswith("://"):
                found.append(url)
    return list(dict.fromkeys(found))


def read_lines(root, name):
    try:
        return (root / name).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def goal_rows(app, root):
    """(goals, complete). Goals of an older table get the ids its next write would give them, as the hosted product reads them."""
    errors = []
    goals = app.read_goals(read_lines(root, "goals.md").splitlines(), errors)
    number = max((int(g["id"][5:]) for g in goals if re.fullmatch(r"goal-[1-9][0-9]{0,8}", g["id"])), default=0)
    unwritten = set()
    for goal in sorted(goals, key=lambda g: g["line"]):
        if not goal["id"]:
            number += 1
            goal["id"] = "goal-" + str(number)
            unwritten.add(goal["line"])
        if goal["closed"] and not goal["horizon"]:
            goal["horizon"] = "Now"
    problems = [e for e in errors if not (e[1] == "Id must be goal-<number>" and e[0] in unwritten)]
    return goals, bool(goals or not errors) and not problems


def item_paths(app, root, ident):
    """(paths, goals readable, map complete) for one exact id: goal order, then map order."""
    goals, goals_ok = goal_rows(app, root) if (root / "goals.md").is_file() else ([], False)
    text = read_lines(root, "impact.md")
    if not (root / "goals.md").is_file() or not text:
        return [], goals_ok, False
    lines, errors = re.split(r"\r\n|\r|\n", text), []
    sections = app.read_impact(lines, errors)
    ends = [s["line"] for s in sections[1:]] + [len(lines) + 1]
    readable = [s for s, end in zip(sections, ends)
                if not any(s["line"] <= n < end and message.startswith(BROKEN) for n, message in errors)]
    tagged = {s["id"]: s for s in readable if s["id"]}
    legacy = {app.key(s["goal"]): s for s in readable if not s["id"]}
    owners = {}
    for goal in sorted(goals, key=lambda g: (int(g["id"][5:]) if re.fullmatch(r"goal-[1-9][0-9]{0,8}", g["id"])
                                             else 10 ** 12, g["line"])):
        owners.setdefault(app.key(goal["title"]), goal)
    ids = [g["id"] for g in goals]
    paths, matched = [], 0
    for goal in goals:
        if not re.fullmatch(r"goal-[1-9][0-9]{0,8}", goal["id"]) or ids.count(goal["id"]) != 1:
            continue
        section = tagged.get(goal["id"])
        if section is None and owners[app.key(goal["title"])] is goal:
            section = legacy.get(app.key(goal["title"]))
        if section is None:
            continue
        matched += 1
        target = {name: goal[name] for name in ("id", "title", "measure", "horizon", "closed", "outcome")}
        paths += [dict(goal=target, actor=actor["text"], change=change["text"]) for actor in section["actors"]
                  for change in actor["children"] for leaf in change["children"]
                  if leaf["kind"] == "item" and leaf["text"] == ident]
    complete = bool(sections or "# Impact maps" in lines) and goals_ok and matched == len(sections)
    return paths, goals_ok, complete


def build(app, root, ident):
    """The canonical brief, or {"error": ...} when the id names no row or several."""
    if not (root / "backlog.md").is_file():
        raise ValueError("no backlog.md in " + str(root) + "; pass --root <folder> or run init")
    errors = []
    rows = app.read_backlog((root / "backlog.md").read_text(encoding="utf-8").splitlines(), errors)
    if errors and not rows:
        raise ValueError("cannot read " + str(root / "backlog.md") + ": " + errors[0][1])
    found = [r for r in rows if r["id"] == ident]
    if len(found) != 1:
        return dict(error="ambiguous_item" if found else "unknown_item")
    row = found[0]
    core_job, controls = parse_controls(app, row["cells"][1])
    description = row["cells"][2]
    paths, goals_ok, complete = item_paths(app, root, ident)
    missing = [name for name, absent in (("goals", not goals_ok), ("impact", not complete or not paths),
                                         ("measure", any(not p["goal"]["measure"] for p in paths))) if absent]
    item = dict(id=ident, title=row["title"], core_job=core_job, description=description, status=row["status"] or "To Do",
                tags=row["tags"], driver=row["cells"][4], links=links(core_job, description))
    return dict(item=item, controls=[dict(action=a, hint=h) for a, h in controls], paths=paths,
                impact="linked" if paths else "none" if complete else "unavailable", ambiguous=len(paths) > 1,
                missing=missing)


def context_impact(app, documents, ident):
    """The goal paths `context` prints."""
    goals = documents["goals"] or []
    maps = sorted(documents["impact"] or [], key=lambda m: not any(app.owns(g, m) and not g["closed"] for g in goals))
    linked = False
    for section in maps:
        for actor in section["actors"]:
            for change in actor["children"]:
                if any(leaf["kind"] == "item" and leaf["text"] == ident for leaf in change["children"]):
                    linked = True
                    print("Goal: " + section["goal"])
                    goal = next((g for g in goals if app.owns(g, section)), None)
                    print("Measure: " + ((goal["measure"] or "missing") if goal else "missing goal in goals.md"))
                    if goal and goal["closed"]:
                        print("Closed goal (" + goal["outcome"] + "): its map is frozen; do not edit it")
                    print("Actor: " + actor["text"] + "; change: " + change["text"])
    if not linked:
        print("No impact link for " + ident + ". Ask the person before adding " + ident + " in impact.md.")


def print_impact(data):
    """The same paths as `--json`, for a person or an agent reading text."""
    ident = data["item"]["id"]
    print("Links: " + (", ".join(data["item"]["links"]) or "none"))
    print("Controls (data only; reading runs nothing):" + ("" if data["controls"] else " none"))
    for control in data["controls"]:
        print("  " + control["action"] + (": " + control["hint"] if control["hint"] else ""))
    for path in data["paths"]:
        goal = path["goal"]
        print("Goal: " + goal["title"] + " (" + goal["id"] + ", " + goal["horizon"] + ")")
        print("Measure: " + (goal["measure"] or "missing"))
        if goal["closed"]:
            print("Closed goal (" + goal["outcome"] + "): its map is frozen; do not edit it")
        print("Actor: " + path["actor"] + "; change: " + path["change"])
    if data["impact"] == "none":
        print("No impact link for " + ident + ". Ask the person before adding " + ident + " in impact.md.")
    elif data["impact"] == "unavailable":
        print("Impact unavailable for " + ident + ": goals.md or impact.md is missing or incomplete. Do not assume it is unlinked.")
    if data["ambiguous"]:
        print("Ambiguous: " + str(len(data["paths"])) + " impact paths; ask which one applies.")
    if data["missing"]:
        print("Missing: " + ", ".join(data["missing"]))


def brief(app, args):
    root, ident = app.ops().resolve_root(args.root), args.id
    if not ident:
        row = app.ops().next_item(app, root)
        if row is None:
            print("No eligible In Progress item.", file=app.sys.stderr if args.json else app.sys.stdout)
            return 1 if args.json else 0
        ident = row["id"]
    if not args.json and not re.fullmatch(app.ID, ident):
        app.context(root, ident, args.today)  # raises with the id format
    data = build(app, root, ident)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
        return 1 if "error" in data else 0
    if "error" in data:
        print(("Several rows use " + ident + "; run `inwoven.py check` and give each item its own id."
               if data["error"] == "ambiguous_item" else
               "No row for " + ident + " in backlog.md. Check the id and the product folder (--root)."), file=app.sys.stderr)
        return 1
    code = app.context(root, ident, args.today, lambda *_: print_impact(data))
    print("Recent commits mentioning " + ident + ":")
    if not shutil.which("git") or not app.ops().repo_top(root):
        print("skipped: no git repository here.")
        return code
    log = subprocess.run(["git", "-C", str(root), "log", "-n", "20", "--grep", ident, "--date=short", "--format=%h %ad %s%n%b"],
                         capture_output=True, text=True, encoding="utf-8").stdout.strip()
    print(log or "none")
    return code
