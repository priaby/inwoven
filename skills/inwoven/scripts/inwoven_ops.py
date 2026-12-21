"""Change classification, discovery, safe row edits and offline drafts for Inwoven product files.

Python 3.9+, standard library only, no network. Loaded by inwoven.py from its own folder; commands receive
inwoven's own names as `app`.
"""
import bisect
import collections
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TAG_KINDS = (("Accepted:", "Accepted"), ("Reopened", "Reopened"))


def has_tag(tags, prefix):
    return [t for t in tags if (t.startswith(prefix) if prefix.endswith(":") else t == prefix)]


def moved_ids(before, after):
    """Ids of the rows both lists hold that left their place: all but a longest run kept in order."""
    old = {r["id"] for r in before}
    new = {r["id"] for r in after}
    before_order = [r["id"] for r in before if r["id"] in new]
    after_order = [r["id"] for r in after if r["id"] in old]
    # Unique ids reduce LCS to an increasing subsequence of old positions.
    ranks = {ident: n for n, ident in enumerate(before_order)}
    tails, indices, parents = [], [], []
    for n, ident in enumerate(after_order):
        position = bisect.bisect_left(tails, ranks[ident])
        parents.append(indices[position - 1] if position else -1)
        if position == len(tails):
            tails.append(ranks[ident])
            indices.append(n)
        else:
            tails[position], indices[position] = ranks[ident], n
    unchanged = set()
    cursor = indices[-1] if indices else -1
    while cursor >= 0:
        unchanged.add(after_order[cursor])
        cursor = parents[cursor]
    return [ident for ident in after_order if ident not in unchanged]


def row_changes(before, after):
    """[(event, id)] for backlog rows (from read_backlog) before and after an edit. Events: added, newly Done, left Done,
    Accepted removed, Reopened removed, newly Accepted, newly Reopened, deleted, moved."""
    old, new = {r["id"]: r for r in before}, {r["id"]: r for r in after}
    found = []
    for ident, row in new.items():
        was = old.get(ident)
        if was is None:
            found.append(("added", ident))
        if row["status"] == "Done" and (was is None or was["status"] != "Done"):
            found.append(("newly Done", ident))
        if was is not None:
            if was["status"] == "Done" and row["status"] != "Done":
                found.append(("left Done", ident))
            for prefix, name in TAG_KINDS:
                if any(t not in row["tags"] for t in has_tag(was["tags"], prefix)):
                    found.append((name + " removed", ident))
        for prefix, name in TAG_KINDS:
            if any(was is None or t not in was["tags"] for t in has_tag(row["tags"], prefix)):
                found.append(("newly " + name, ident))
    found.extend(("deleted", ident) for ident in old if ident not in new)
    found.extend(("moved", ident) for ident in moved_ids(before, after))
    return found


def lesson_changes(before, after):
    """(action, lesson) per changed row: added, renewed, edited, deleted. Rows pair by folded lesson,
    then by equal other cells (a reworded lesson)."""
    fold = lambda text: " ".join(text.split()).casefold()
    old = {fold(r["lesson"]): r for r in before}
    new = {fold(r["lesson"]): r for r in after}
    changes = []
    for folded, row in new.items():
        was = old.get(folded)
        if was is None or (was["lesson"], was["enforced"], was["item"], was["date"]) == (
                row["lesson"], row["enforced"], row["item"], row["date"]):
            continue
        same = (was["lesson"], was["enforced"], was["item"]) == (row["lesson"], row["enforced"], row["item"])
        changes.append(("renewed" if same else "edited", row["lesson"]))
    gone = [r for k, r in old.items() if k not in new]
    fresh = [r for k, r in new.items() if k not in old]
    for row in list(fresh):
        twin = next((g for g in gone if (g["enforced"], g["item"], g["date"]) == (row["enforced"], row["item"], row["date"])), None)
        if twin:
            gone.remove(twin)
            fresh.remove(row)
            changes.append(("edited", row["lesson"]))
    changes.extend(("added", r["lesson"]) for r in fresh)
    changes.extend(("deleted", r["lesson"]) for r in gone)
    return changes


# ---- guard, moved here from inwoven.py: findings are (line, tokens); a token is what `--expect` names ----
NOT_FOUND = "inwoven: guard needs git on PATH. Install git and add it to PATH, then run `inwoven.py guard --base <rev>` again."


def token(event):
    return event.casefold().replace(" ", "-")


def backlog_findings(app, before_text, after_text, today, per_moved=False):
    """([(line, tokens)], problems) for two backlog.md texts; None is an absent file."""
    before, problems = app.parse(before_text, "backlog") if before_text is not None else ([], [])
    after, issues = app.parse(after_text, "backlog") if after_text is not None else ([], [])
    if problems or issues:
        return [], problems + issues
    old, new = {r["id"] for r in before}, {r["id"] for r in after}
    found, moved = [], []
    updated = app.metadata((after_text or "").splitlines()).get("updated", "")
    if ((before_text or "") != (after_text or "") and updated and updated != today
            and updated == app.metadata((before_text or "").splitlines()).get("updated")):
        found.append(("updated: unchanged; set updated to " + today + " after this edit", ["updated"]))
    for event, ident in row_changes(before, after):
        if event == "moved":
            moved.append(ident)
        else:
            found.append((event + ": " + ident, [token(event) + ":" + ident]))
    if moved:
        if per_moved:
            for ident in moved:
                found.append(("moved: " + ident, ["moved:" + ident, "reordered"]))
        else:
            found.append(("reordered: " + ", ".join(r["id"] for r in after if r["id"] in old),
                          ["reordered"] + ["moved:" + i for i in moved]))
    rows_old, rows_new = {r["id"]: r for r in before}, {r["id"]: r for r in after}
    deleted, added = old - new, new - old
    exact = False
    for ident in sorted(deleted):
        for other in sorted(added):
            if [rows_old[ident]["title"]] + rows_old[ident]["cells"][1:] == [rows_new[other]["title"]] + rows_new[other]["cells"][1:]:
                found.append(("ids changed: " + ident + " -> " + other, ["ids-changed:" + ident]))
                exact = True
    if deleted and added and not exact:
        found.append(("ids changed (possible replacements): " + ", ".join(sorted(deleted)) + " -> " + ", ".join(sorted(added)),
                      ["ids-changed"]))
    return found, []


def lesson_findings(app, before_text, after_text, today):
    """([(line, tokens)], [(n, message)]) for two learnings.md texts; None is an absent file."""
    before, problems = app.parse(before_text, "learnings", today) if before_text is not None else ([], [])
    after, issues = app.parse(after_text, "learnings", today) if after_text is not None else ([], [])
    found = [("lesson " + action + ": " + lesson[:60], ["lesson-" + action + ":" + lesson[:60], "lesson-" + action])
             for action, lesson in lesson_changes(before, after)]
    if issues:
        found.append(("lesson rows unreadable: " + app.plural(len(issues), "format error") + "; run check", ["lessons-unreadable"]))
    return found, problems + issues


def expectation(found, expect):
    """Lines to print and the exit code when findings must equal the --expect specs (1-to-1, except `reordered` covers all moves)."""
    specs = [s.strip() for s in expect]
    if "none" in specs and len(specs) > 1:
        raise ValueError("--expect none cannot be combined with another spec")
    remaining = collections.Counter(s for s in specs if s != "none")
    reordered_allowed = remaining.pop("reordered", 0) > 0
    reordered_used = False
    surplus = []
    for line, tokens in found:
        if "none" in specs:
            surplus.append(line)
            continue
        matched = next((t for t in tokens if t != "reordered" and remaining[t] > 0), None)
        if matched is not None:
            remaining[matched] -= 1
        elif reordered_allowed and "reordered" in tokens:
            reordered_used = True
        else:
            surplus.append(line)
    missing = [s for s, count in sorted(remaining.items()) for _ in range(count)]
    if reordered_allowed and not reordered_used:
        missing.append("reordered")
    lines = ["surplus: " + s for s in sorted(surplus)] + ["missing: " + m for m in sorted(missing)]
    if any(" " in m and not m.startswith(("lesson-added:", "lesson-edited:", "lesson-deleted:")) for m in missing):
        lines.append("hint: pass each --expect token as its own argument, e.g. --expect added:K419 moved:K417")
    return (lines or ["guard matches the expected changes."]), 1 if lines else 0


def guard_run(app, root, base, today=None, expect=(), before=None, after=None, kind="backlog"):
    today = app.as_today(today).isoformat()
    if before is not None:  # two files, no git
        read = lambda name: Path(name).read_text(encoding="utf-8")
        jobs = [(kind, read(before), read(after), Path(after))]
    else:
        if not shutil.which("git"):
            print(NOT_FOUND, file=sys.stderr)
            return 2
        repo = Path(app.git(root, "rev-parse", "--show-toplevel").strip()).resolve()
        app.git(root, "rev-parse", "--verify", base + "^{commit}")  # an absent base file is not an invalid revision

        def pair(name):
            rel = (root / name).resolve().relative_to(repo).as_posix()
            had = app.git(repo, "ls-tree", "--full-tree", "--name-only", base, "--", rel).strip()
            path = root / name
            return (app.git(root, "show", base + ":" + rel) if had else None,
                    path.read_text(encoding="utf-8") if path.exists() else None, path)
        jobs = [("backlog",) + pair("backlog.md"), ("learnings",) + pair("learnings.md")]
    found = []
    for name, old, new, path in jobs:
        if name == "learnings" and old is None and new is None:
            continue
        part, problems = (backlog_findings(app, old, new, today, per_moved=bool(expect))
                          if name == "backlog" else lesson_findings(app, old, new, today))
        for n, message in problems:
            print("{}:{}: {}".format(path, n, message), file=sys.stderr)
        if problems and name == "backlog":
            return app.failed(2)
        found.extend(part)
    if expect:
        lines, code = expectation(found, expect)
        print("\n".join(lines))
        return code
    if found:
        print("\n".join(sorted(line for line, _ in found)))
        print("Confirm each line against the request. Nothing was changed.")
    return 1 if found else 0


def mint_ids(app, root, count, extra=""):
    if count < 1:
        raise ValueError("count must be positive")
    used = set(re.findall(r"\b" + app.ID + r"\b", extra))
    for kind in ("backlog", "impact", "wardley", "learnings"):
        path = root / (kind + ".md")
        if path.exists():
            used.update(re.findall(r"\b" + app.ID + r"\b", path.read_text(encoding="utf-8")))
    try:  # history prevents reuse of ids deleted from the current documents
        used.update(re.findall(r"\b" + app.ID + r"\b", app.git(root, "log", "--all", "--format=", "-p", "--", ".")))
    except (subprocess.CalledProcessError, OSError):
        pass  # a non-git product folder is supported too
    available = [letter + str(number) for letter in app.ALPHABET for number in range(100, 1000)
                 if letter + str(number) not in used]
    if count > len(available):
        raise ValueError("not enough unused ids")
    return [available.pop(app.secrets.randbelow(len(available))) for _ in range(count)]


# ---- discovery ----
def repo_top(path="."):
    try:
        return Path(subprocess.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"], check=True, capture_output=True,
                                   text=True, encoding="utf-8").stdout.strip()).resolve()
    except (subprocess.CalledProcessError, OSError):
        return None


def resolve_root(root):
    if root is not None:
        return Path(root)
    here = Path("docs/product")
    if (here / "backlog.md").is_file():
        return here
    top = repo_top()
    if top and (top / "docs/product/backlog.md").is_file():
        return top / "docs/product"
    tracked = []
    if top:
        listed = subprocess.run(["git", "-C", str(top), "ls-files", "-z", "--", "backlog.md", "*/backlog.md"], capture_output=True,
                                text=True, encoding="utf-8").stdout.split("\0")
        tracked = [Path(p).parent for p in listed if p]
    if len(tracked) == 1:
        return top / tracked[0]
    if tracked:
        raise ValueError("more than one backlog.md (" + ", ".join(str(p / "backlog.md") for p in tracked) + "); pass --root <folder>")
    raise ValueError("no backlog.md found under docs/product or in this repository; pass --root <folder> or run init")


def locate(app, args):
    root = resolve_root(args.root).resolve()
    top = repo_top(root) or root
    print("product folder: " + str(root))
    print("backlog: " + str(root / "backlog.md") + (" (exists)" if (root / "backlog.md").is_file() else " (missing)"))
    print("repository: " + (str(top) if top != root or repo_top(root) else "none"))
    names = []
    for folder in [p for p in (root, *root.parents) if p == top or top in p.parents][::-1]:
        first = "AGENTS.override.md" if (folder / "AGENTS.override.md").is_file() else "AGENTS.md"
        names.extend(folder / n for n in (first, "CLAUDE.md") if (folder / n).is_file())
    print("instructions (read in this order):" + ("" if names else " none"))
    for path in names:
        print("  " + (path.relative_to(top).as_posix() if top in path.parents else str(path)))
    return 0


def next_item(app, root):
    rows, _ = app.load(root, "backlog")
    return next((r for r in rows or [] if r["status"] == "In Progress" and not any(t.startswith("Waiting on:") for t in r["tags"])), None)


def show_next(app, args):
    row = next_item(app, resolve_root(args.root))
    if row is None:
        print("No eligible In Progress item.")
        return 0
    print(row["id"] + ". " + row["title"])
    print("Status: " + row["status"] + "; tags: " + (", ".join(row["tags"]) or "none"))
    return 0


def brief(app, args):
    root = resolve_root(args.root)
    ident = args.id
    if not ident:
        row = next_item(app, root)
        if row is None:
            print("No eligible In Progress item.")
            return 0
        ident = row["id"]
    code = app.context(root, ident, args.today)
    print("Recent commits mentioning " + ident + ":")
    if not shutil.which("git") or not repo_top(root):
        print("skipped: no git repository here.")
        return code
    log = subprocess.run(["git", "-C", str(root), "log", "-n", "20", "--grep", ident, "--date=short", "--format=%h %ad %s%n%b"],
                         capture_output=True, text=True, encoding="utf-8").stdout.strip()
    print(log or "none")
    return code


def verify(app, args):
    root, today, base = resolve_root(args.root), args.today, args.base or "HEAD"
    codes, texts = {}, {}
    for name, call in (("check", lambda: app.check(root, [], None, today, base)),
                       ("guard", lambda: guard_run(app, root, base, today, args.expect))):
        out, err = io.StringIO(), io.StringIO()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                codes[name] = call()
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or str(exc)).strip()
            codes[name], err = 2, io.StringIO(detail)
        except (OSError, ValueError) as exc:
            codes[name], err = 2, io.StringIO(str(exc))
        texts[name] = [x for x in (out.getvalue() + err.getvalue()).splitlines() if x and x != app.CLOSING]
    for name in ("check", "guard"):
        print(name + ": exit " + str(codes[name]))
        if codes[name]:  # a clean run needs no detail
            print("\n".join("  " + x for x in texts[name]))
    ok = codes["check"] == 0 and codes["guard"] == 0
    print("verify: " + ("ok" if ok else "failed"))
    return 0 if ok else 1


# ---- safe row edits: pure text in, text out; line endings and every other byte stay ----
class Refused(Exception):
    """A refusal with its own exit code and message (the person decides)."""
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def table(app, text):
    lines = text.splitlines(keepends=True)
    start = next((n for n, line in enumerate(lines) if app.ROW.match(line)), -1)
    if start < 0:
        start = next((n + 2 for n, line in enumerate(lines[:-1]) if line.rstrip() == app.HEADERS["backlog"]
                      and app.separator(lines[n + 1], 5)), -1)
    if start < 0:
        raise ValueError("no backlog table; restore the header `" + app.HEADERS["backlog"] + "` and its separator")
    end = start
    while end < len(lines) and app.ROW.match(lines[end]):
        end += 1
    rows = [line.rstrip("\r\n") for line in lines[start:end]]
    endings = [line[len(row):] for line, row in zip(lines[start:end], rows)]
    newline = next((line[len(line.rstrip("\r\n")):] for line in lines if line[len(line.rstrip("\r\n")):]), "\n")
    return lines[:start], rows, endings, lines[end:], newline


def put(parts):
    prefix, rows, endings, suffix = parts[:4]
    return "".join(prefix) + "".join(r + e for r, e in zip(rows, endings)) + "".join(suffix)


def at_id(app, rows, ident):
    for n, row in enumerate(rows):
        if app.ROW.match(row).group(1) == ident:
            return n
    raise ValueError("no row for " + ident + " in backlog.md")


def status_cell(rows, n, change):
    cells = rows[n].split("|")
    if len(cells) != 7:
        raise ValueError("row " + str(n + 1) + " is not five cells")
    cells[4] = change(cells[4])
    rows[n] = "|".join(cells)


def split_tail(cell):
    """Body and trailing padding of a Status cell, as the app splits it; an all-blank cell splits in half."""
    body = cell.rstrip(" \t")
    if not body.strip(" \t"):
        return cell[:len(cell) // 2], cell[len(cell) // 2:]
    return body, cell[len(body):]


def is_done(app, word):
    return app.STATUS_FORMS.get(re.sub(r"[\s_-]+", "", word).casefold()) == "Done"


def op_start(app, text, ident):
    parts = table(app, text)
    def change(cell):
        word, _, rest = cell.partition("<br>")
        word, notes = word.strip(), [x.strip() for x in rest.split("<br>") if x.strip()]
        if is_done(app, word):
            raise ValueError(ident + " is Done; start does not reopen it")
        if word == "In Progress":
            return cell
        if word == "Ready":
            notes = notes if "Ready" in notes else ["Ready"] + notes
        elif word and word.casefold() not in ("to do", "todo"):
            notes = [word] + notes
        return " In Progress" + "".join("<br>" + n for n in notes) + " "
    status_cell(parts[1], at_id(app, parts[1], ident), change)
    return put(parts)


def waiting_text(app, reason):
    reason = " ".join(str(reason).split())
    if not app.allowed_text(reason):
        raise ValueError("reason must be 1 to 200 characters on one line, no `|` or `<br>`")
    return "Waiting on: " + reason


def op_block(app, text, ident, reason):
    parts, note = table(app, text), waiting_text(app, reason)
    def change(cell):
        body, tail = split_tail(cell)
        segs = body.split("<br>")
        if is_done(app, segs[0].strip()):
            raise ValueError(ident + " is Done; block does not edit Done items")
        return cell if note in [p.strip() for p in segs[1:]] else "<br>".join(segs + [note]) + tail
    status_cell(parts[1], at_id(app, parts[1], ident), change)
    return put(parts)


def op_unblock(app, text, ident):
    parts = table(app, text)
    def change(cell):
        body, tail = split_tail(cell)
        first, *rest = body.split("<br>")
        if is_done(app, first.strip()):
            raise ValueError(ident + " is Done; unblock does not edit Done items")
        return "<br>".join([first] + [p for p in rest if not p.strip().startswith("Waiting on:")]) + tail
    status_cell(parts[1], at_id(app, parts[1], ident), change)
    return put(parts)


def position(app, rows, spec):
    spec = spec or "bottom"
    if spec == "top":
        return 0
    if spec == "bottom":
        return len(rows)
    if spec.startswith(("before:", "after:")):
        side, _, other = spec.partition(":")
        return at_id(app, rows, other) + (side == "after")
    if spec.isdigit() and 1 <= int(spec) <= len(rows) + 1:
        return int(spec) - 1
    raise ValueError("--at must be top, bottom, before:ID, after:ID or a row number from 1 to " + str(len(rows) + 1))


def op_move(app, text, ident, spec):
    prefix, rows, endings, suffix, newline = table(app, text)
    row = rows.pop(at_id(app, rows, ident))
    if spec.startswith(("before:", "after:")) and spec.partition(":")[2] == ident:
        raise ValueError("a row cannot move next to itself")
    rows.insert(position(app, rows, spec), row)  # line endings stay in place: the last row keeps its missing one
    return put((prefix, rows, endings, suffix))


def row_cell(app, label, value, limit, required=False):
    value = " ".join(str(value).split())
    if (required or value) and not app.allowed_text(value, limit):
        raise ValueError(label + " must be 1 to " + str(limit) + " characters on one line, no `|` or `<br>`")
    if len(value) > limit:
        raise ValueError(label + " has " + str(len(value)) + " characters; maximum " + str(limit))
    return value


def new_row(app, ident, item):
    status = item.get("status") or ""
    if status not in ("", "To Do", "In Progress"):
        raise ValueError("status must be empty, To Do or In Progress; the person marks Done")
    return "| {}. {} |  | {} | {} | {} |".format(ident, row_cell(app, "title", item.get("title", ""), 80, True),
                                                row_cell(app, "context", item.get("context", ""), 280),
                                                status, row_cell(app, "driver", item.get("driver", ""), 80))


def op_add(app, text, root, args):
    parts = table(app, text)
    prefix, rows, endings, suffix, newline = parts
    row_cell(app, "title", args.title, 80, True)
    title = " ".join(args.title.split())
    folded = title.casefold()
    for row in app.read_backlog(text.splitlines(), []):
        if " ".join(row["title"].split()).casefold() == folded and not args.allow_duplicate:
            raise Refused(row["id"] + " " + row["title"] + " already exists. Add another " + title + " item anyway?")
    at = position(app, rows, args.at)
    row = new_row(app, mint_ids(app, root, 1, text)[0], dict(title=args.title, context=args.context, driver=args.driver, status=args.status))
    if at < len(rows):
        rows.insert(at, row)
        endings.insert(at, newline)
    else:
        ending = newline
        if endings and not endings[-1]:  # the last row's missing line ending moves to the new row
            endings[-1], ending = newline, ""
        elif not rows and prefix and not prefix[-1].endswith(("\r", "\n")):
            prefix[-1] += newline
            ending = ""
        rows.append(row)
        endings.append(ending)
    return put(parts)


def touch(text, today):
    """`updated:` in an existing front matter becomes today; a file without one is not given one."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return text
    for n in range(1, len(lines)):
        body = lines[n].rstrip("\r\n")
        if body == "---":
            break
        if body.startswith("updated:"):
            lines[n] = "updated: " + today + lines[n][len(body):]
            break
    return "".join(lines)


def commit(app, label, changes, today, if_match=None, subject=""):
    """Write [(path, kind, old text or None, new text)] together: every result passes check and every file still holds
    the bytes read, before the first replace. `if_match` is the sha256 the first file must hold."""
    staged = []
    try:
        for n, (path, kind, old, new) in enumerate(changes):
            expected = hashlib.sha256(old.encode("utf-8")).hexdigest() if old is not None else ""
            now = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
            if n == 0 and if_match and if_match.lower() != expected:
                print("inwoven: " + str(path) + " changed (sha256 " + (now or "none") + "); read it again and redo " + label + ".", file=sys.stderr)
                return 2
            if now != expected:
                print("inwoven: " + str(path) + " changed during " + label + " (sha256 " + (now or "none") + "); read it again and redo " + label + ".", file=sys.stderr)
                return 2
            payload = touch(new, today).encode("utf-8")
            fd, name = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
            staged.append((path, Path(name), expected, payload, kind))
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
            diagnostics = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(diagnostics):
                invalid = app.check(path.parent, [name], kind, today)
            if invalid:
                print(label + ": refused; the result would not pass check. Nothing was written.", file=sys.stderr)
                print("\n".join(x for x in diagnostics.getvalue().splitlines() if x != app.CLOSING), file=sys.stderr)
                return 1
        for path, scratch, expected, payload, kind in staged:
            current = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
            if current != expected:
                print("inwoven: " + str(path) + " changed during " + label + " (sha256 " + (current or "none") + "); read it again and redo " + label + ".", file=sys.stderr)
                return 2
        for path, scratch, expected, payload, kind in staged:
            if path.exists():
                shutil.copymode(path, scratch)
            os.replace(scratch, path)
    finally:
        for _, scratch, _, _, _ in staged:
            scratch.unlink(missing_ok=True)
    for (path, kind, old, new), (_, _, expected, payload, _) in zip(changes, staged):
        after = hashlib.sha256(payload).hexdigest()
        print(label + ": wrote " + str(path))
        print("sha256 " + (expected or "none") + " -> " + after)
        find = {"backlog": backlog_findings, "learnings": lesson_findings}.get(kind)
        for line, _tokens in sorted(find(app, old, payload.decode("utf-8"), today)[0] if find else []):
            print("guard: " + line)
    if subject:
        print("subject: " + subject)
    return 0


def mutate(app, args, label, edit, subject=lambda text: ""):
    path = Path(args.file) if args.file else resolve_root(args.root) / "backlog.md"
    data = path.read_bytes()
    text = data.decode("utf-8")
    try:
        new = edit(text, path.parent)
    except Refused as refused:
        print(refused)
        return refused.code
    if new == text:
        print(label + ": no change; " + str(path) + " sha256 " + hashlib.sha256(data).hexdigest())
        return 0
    return commit(app, label, [(path, "backlog", text, new)], app.as_today(args.today).isoformat(), args.if_match_sha, subject(new))


# ---- offline draft ----
DRAFT_LIMIT = 256 * 1024


def draft(app, args):
    out, cwd = Path(args.out).resolve(), Path.cwd().resolve()
    if out == cwd or cwd in out.parents or any((p / ".git").exists() for p in (out, *out.parents)):
        raise ValueError("--out must be outside the current folder and outside any git repository: " + str(out))
    data = json.loads(sys.stdin.read() if args.stdin else Path(args.input).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items", []), list):
        raise ValueError("draft input must be an object with a title and an items list")
    name = row_cell(app, "title", data.get("title", ""), 80, True)
    today = app.as_today(args.today).isoformat()
    raw_items = data.get("items", [])
    if not all(isinstance(i, dict) for i in raw_items):
        raise ValueError("each entry in items must be an object")
    items = raw_items
    if len(items) > 500:
        raise ValueError("at most 500 items in a draft")
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    ids = mint_ids(app, out, len(items)) if items else []
    header = app.HEADERS["backlog"]
    files["backlog.md"] = ('---\ntitle: "' + name.replace("\\", "\\\\").replace('"', '\\"') + ' backlog"\nupdated: ' + today +
                           "\n---\n# " + name + " backlog\n\n" + header + "\n|---|---|---|---|---|\n" +
                           "".join(new_row(app, i, item) + "\n" for i, item in zip(ids, items)))
    goal = data.get("goal")
    if goal is not None:
        if not isinstance(goal, dict):
            raise ValueError("goal must be an object with title and optional measure")
        goal_title = row_cell(app, "goal", goal.get("title", ""), 200, True)
        block = dict(goals=[("Now", goal_title, row_cell(app, "measure", goal.get("measure", ""), 200))], set_on=today, previous=[], title=name)
        files["goals.md"] = app.goals_with_block(None, block, name, today)[0]
        text = "---\ntitle: \"" + name.replace("\\", "\\\\").replace('"', '\\"') + ' impact maps"\nupdated: ' + today + "\n---\n# Impact maps\n\n"
        text += "## " + goal_title + "\n<!-- goal-1 -->\n"
        actors = changes = 0
        raw_impact = data.get("impact")
        if raw_impact is not None and not isinstance(raw_impact, list):
            raise ValueError("impact must be a list of actor objects")
        for actor in raw_impact or []:
            if not isinstance(actor, dict):
                raise ValueError("each entry in impact must be an object")
            actors += 1
            text += "- " + row_cell(app, "actor", actor.get("actor", ""), 80, True) + "\n"
            raw_changes = actor.get("changes")
            if raw_changes is not None and not isinstance(raw_changes, list):
                raise ValueError("actor changes must be a list of objects")
            for change in raw_changes or []:
                if not isinstance(change, dict):
                    raise ValueError("each change entry must be an object")
                changes += 1
                text += "  - " + row_cell(app, "change", change.get("text", ""), 80, True) + "\n"
                raw_refs = change.get("items")
                if raw_refs is not None and not isinstance(raw_refs, list):
                    raise ValueError("change items must be a list of item indices")
                for index in raw_refs or []:
                    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(ids):
                        raise ValueError("impact items are item numbers from 0 to " + str(len(ids) - 1))
                    text += "    - " + ids[index] + "\n"
                raw_gaps = change.get("gaps")
                if raw_gaps is not None and not isinstance(raw_gaps, list):
                    raise ValueError("change gaps must be a list of strings")
                for gap in raw_gaps or []:
                    text += "    - GAP: " + row_cell(app, "gap", gap, 80, True) + "\n"
        files["impact.md"] = text
    if any(len(t.encode("utf-8")) > DRAFT_LIMIT for t in files.values()):
        raise ValueError("a draft file is over 256 KiB")
    existing = [f for f in files if (out / f).exists() or (out / f).is_symlink()]
    if existing:
        raise ValueError("--out already holds " + ", ".join(existing) + "; use an empty folder")
    written = []
    try:
        for f, t in files.items():
            with (out / f).open("xb") as handle:
                handle.write(t.encode("utf-8"))
            written.append(f)
    except FileExistsError as exc:
        for f in written:
            (out / f).unlink(missing_ok=True)
        raise ValueError("--out already holds " + Path(exc.filename).name + "; use an empty folder") from None
    diagnostics = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(diagnostics):
        invalid = app.check(out, [], None, today)
    if invalid:
        for f in files:
            (out / f).unlink(missing_ok=True)
        raise ValueError("the draft would not pass check:\n" + diagnostics.getvalue())
    print("Draft folder: " + str(out))
    print("backlog.md: " + app.plural(len(items), "item"))
    if "goals.md" in files:
        print("goals.md: 1 goal")
        print("impact.md: " + app.plural(actors, "actor") + ", " + app.plural(changes, "change"))
    return 0


def add_commands(commands, today_arg):
    """Register the commands of this module; returns {command: handler(app, args)}."""
    def make(name, help, mutator=False, text=True):
        p = commands.add_parser(name, help=help)
        p.add_argument("--root", type=Path, help="product files directory; default: found by `locate`")
        if mutator:
            p.add_argument("--file", type=Path, help="the backlog.md to edit; default: backlog.md in the product folder")
            p.add_argument("--if-match-sha", help="refuse (exit 2) unless the file's sha256 is this")
        if text:
            p.add_argument("--today", type=today_arg, help="today as YYYY-MM-DD; default: the local date")
        return p
    make("locate", "Find the product folder and the instruction files above it", text=False)
    make("next", "Print the highest In Progress item that is not waiting", text=False)
    make("brief", "Context and recent commits for an item (default: next)").add_argument("id", nargs="?")
    p = make("verify", "Run check and guard in one receipt (fails on authority changes unless --expect matches)")
    p.add_argument("--base", help="git revision to compare; default: HEAD")
    p.add_argument("--expect", action="extend", nargs="+", default=[], help="one or more expected changes, such as added:K419; repeatable")
    make("start", "Set an item to In Progress", True).add_argument("id")
    p = make("block", "Add a Waiting on note", True)
    p.add_argument("id")
    p.add_argument("--reason", required=True)
    make("unblock", "Remove the Waiting on notes", True).add_argument("id")
    p = make("add", "Add an item", True)
    p.add_argument("--title", required=True)
    for flag in ("context", "driver", "status"):
        p.add_argument("--" + flag, default="")
    p.add_argument("--at", help="top, bottom (default), before:ID, after:ID or a row number")
    p.add_argument("--allow-duplicate", action="store_true", help="add it although an item has the same title")
    p = make("move", "Move an item", True)
    p.add_argument("id")
    where = p.add_mutually_exclusive_group(required=True)
    where.add_argument("--top", action="store_const", const="top", dest="to")
    where.add_argument("--bottom", action="store_const", const="bottom", dest="to")
    where.add_argument("--before", dest="to", type=lambda v: "before:" + v)
    where.add_argument("--after", dest="to", type=lambda v: "after:" + v)
    where.add_argument("--at", dest="to", help="the row number the item ends at")
    p = commands.add_parser("draft", help="Write a draft product folder outside any repository")
    p.add_argument("--out", type=Path, required=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--stdin", action="store_true")
    p.add_argument("--today", type=today_arg, help="today as YYYY-MM-DD; default: the local date")
    return {
        "locate": locate, "next": show_next, "brief": brief, "verify": verify, "draft": draft,
        "start": lambda a, x: mutate(a, x, "start " + x.id, lambda t, r: op_start(a, t, x.id)),
        "block": lambda a, x: mutate(a, x, "block " + x.id, lambda t, r: op_block(a, t, x.id, x.reason)),
        "unblock": lambda a, x: mutate(a, x, "unblock " + x.id, lambda t, r: op_unblock(a, t, x.id)),
        "add": lambda a, x: mutate(a, x, "add", lambda t, r: op_add(a, t, r, x)),
        "move": lambda a, x: mutate(a, x, "move " + x.id, lambda t, r: op_move(a, t, x.id, x.to)),
    }
