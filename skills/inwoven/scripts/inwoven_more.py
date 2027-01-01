"""Accept, reopen, slice, split, lesson and impact-link commands for Inwoven product files.

Python 3.9+, standard library only, no network. Loaded by inwoven.py from its own folder; commands receive
inwoven's own names as `app`, and the row helpers and the guard come from the sibling inwoven_ops.
"""
import contextlib
import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PAD = " \t"
CHIP_MAX = 20
ACCEPTED = re.compile(r"Accepted: (\d{4}-\d{2}-\d{2}) by ([^<|]+?)(?=\s*(?:<br>|\||$))")
LESSONS = "---\ntitle: \"Team learnings\"\nupdated: 2026-10-21\n---\n# Learnings\n\n| Lesson | Enforced by | Item | Date |\n|---|---|---|---|\n"


def padded(original, value):
    """`value` in place of the cell's text, its padding kept; an all-blank cell divides its padding once."""
    left = len(original) - len(original.lstrip(PAD))
    if not original.strip(PAD):
        left = len(original) // 2
    right = min(len(original) - len(original.rstrip(PAD)), len(original) - left)
    return original[:left] + value + (original[len(original) - right:] if right else "")


def refuse(message, code=2):
    print(message, file=sys.stderr)
    return code


def need(args, flag, why):
    if getattr(args, flag):
        return 0
    return refuse("inwoven: " + why + "; pass --" + flag + " once the person has asked.")


def single(app, text, ident, change):
    ops = app.ops()
    parts = ops.table(app, text)
    ops.status_cell(parts[1], ops.at_id(app, parts[1], ident), change)
    return ops.put(parts)


def open_row(app, text, ident, want_done):
    ops = app.ops()
    rows = ops.table(app, text)[1]
    token = rows[ops.at_id(app, rows, ident)].split("|")[4].partition("<br>")[0].strip()
    if ops.is_done(app, token) != want_done:
        raise ops.Refused(ident + (" is not Done; reopen needs a Done item." if want_done else " is already Done; this needs an open item."), 1)
    return token


# ---- accept and reopen: the cell rewrites of the app's edit_cells, byte for byte ----
def accept_cell(app, cell, date, name):
    body, tail = app.ops().split_tail(cell)
    token, sep, notes = body.partition("<br>")
    kept = [n for n in notes.split("<br>") if not n.strip().startswith(("Waiting on:", "Accepted:", "From:"))] if sep else []
    return (padded(token, "Done") + "<br>Accepted: " + date + " by " + name + "<br>From: " + (token.strip() or "To Do")
            + "".join("<br>" + n for n in kept) + tail)


def accept_text(app, text, ident, date, name):
    return single(app, text, ident, lambda cell: accept_cell(app, cell, date, name))


def git_name(path):
    out = subprocess.run(["git", "-C", str(path), "config", "user.name"], capture_output=True, text=True, encoding="utf-8")
    return " ".join(out.stdout.split()) if out.returncode == 0 else ""


def accept(app, args):
    if need(args, "requested", "accept only on the person's explicit request"):
        return 2
    name = " ".join((args.by or "").split())
    if args.by is not None and not app.allowed_text(name, 80):
        return refuse("inwoven: --by must be 1 to 80 characters on one line, no `|` or `<br>`.", 1)
    ops = app.ops()
    today = app.as_today(args.today).isoformat()

    def edit(text, folder):
        open_row(app, text, args.id, False)
        who = name or git_name(folder) or ("unnamed user" if args.unnamed else "")
        if not who:
            raise ops.Refused("Ask the person for their name, then pass --by <name> (or --unnamed if they gave none).")
        if not app.allowed_text(who, 80):
            raise ops.Refused("inwoven: acceptor name must be 1 to 80 characters on one line, no `|` or `<br>`.", 1)
        return accept_text(app, text, args.id, today, who)
    return ops.mutate(app, args, "accept " + args.id, edit)


def reopen_cell(app, cell, status):
    token, sep, rest = cell.partition("<br>")
    found = ACCEPTED.match(rest) if sep and token.strip() == "Done" else None
    tail = rest[found.end():] if found else ""
    if found and (tail == "" or tail.startswith("<br>") or not tail.strip(PAD)):
        before = ""
        if tail.startswith("<br>"):
            seg, more, after = tail[4:].partition("<br>")
            if seg.strip().startswith("From:"):
                before = seg.strip()[5:].strip()
                before = "" if before.casefold() == "done" else before
                tail = more + after if more else seg[len(seg.rstrip(PAD)):]
        want = before or status or "In Progress"
        cell = padded(token, "" if want == "To Do" else want) + tail
        head, sep, rest = cell.partition("<br>")
        if "Reopened" in [n.strip() for n in rest.split("<br>") if n.strip()]:
            return cell
        return (head.rstrip(PAD) or " ") + "<br>Reopened" + (sep + rest if sep else " ")
    kept, before, after = [], "", False  # a Done row the app's accept never wrote
    for note in (n.strip() for n in rest.split("<br>") if n.strip()):
        if note.startswith("Accepted:"):
            after = True
            continue
        if after and note.startswith("From:"):
            before = before or note[5:].strip()
        else:
            kept.append(note)
        after = False
    want = ("" if before.casefold() == "done" else before) or status or "In Progress"
    notes = kept if "Reopened" in kept else ["Reopened"] + kept
    return " " + ("" if want == "To Do" else want) + "".join("<br>" + n for n in notes) + " "


def reopen_text(app, text, ident, status):
    return single(app, text, ident, lambda cell: reopen_cell(app, cell, status))


def reopen(app, args):
    if need(args, "requested", "reopen only on the person's explicit request"):
        return 2

    def edit(text, folder):
        open_row(app, text, args.id, True)
        if args.status:
            ops = app.ops()
            rows = ops.table(app, text)[1]
            notes = [n.strip() for n in rows[ops.at_id(app, rows, args.id)].split("|")[4].split("<br>")[1:] if n.strip()]
            prior = next((n[5:].strip() for n in notes if n.startswith("From:")), "")
            if prior and prior.casefold() != "done" and prior != args.status:
                raise ops.Refused("inwoven: " + args.id + " has From: " + prior + "; omit --status to restore " + prior + " (reopen restores From: first, then change status separately).", 1)
        return reopen_text(app, text, args.id, args.status)
    return app.ops().mutate(app, args, "reopen " + args.id, edit)


# ---- slice and split ----
def split_status(app, cell, first):
    word = cell.partition("<br>")[0].strip()
    rest = cell.partition("<br>")[2]
    chip = []
    if first and word not in ("", "To Do", "In Progress", "Done", "Ready"):
        keep = len(word) <= CHIP_MAX or word.startswith(app.PREFIXES)
        chip = [word if keep else word[:CHIP_MAX - 1] + "\u2026"]
    sprint = [n.strip() for n in rest.split("<br>") if n.strip().startswith("Sprint:")][:1]
    return " " + (word if word in ("In Progress", "To Do") else "") + "".join("<br>" + n for n in chip + sprint) + " "


def slice_at(rows):
    tokens = [row.split("|")[4].partition("<br>")[0].strip() for row in rows]
    todo = next((n for n, t in enumerate(tokens) if t not in ("In Progress", "Done")), None)
    if todo is not None:
        return todo
    return max((n + 1 for n, t in enumerate(tokens) if t == "In Progress"), default=len(tokens))


def op_slice(app, text, folder, ident, title, state):
    ops = app.ops()
    open_row(app, text, ident, False)
    ops.row_cell(app, "title", title, 80, True)
    parts = ops.table(app, text)
    prefix, rows, endings, suffix, newline = parts
    new = ops.mint_ids(app, folder, 1, text)[0]
    row = "| " + new + ". " + " ".join(title.split()) + " |  |  |  |  |"
    at = slice_at(rows)
    if at == len(rows) and endings and not endings[-1]:
        endings[-1] = newline
        rows.append(row)
        endings.append("")
    else:
        rows.insert(at, row)
        endings.insert(at, newline)
    state["subject"] = "backlog: slice " + new + " off " + ident
    return ops.put(parts)


def slice_item(app, args):
    state = {}
    return app.ops().mutate(app, args, "slice " + args.id, lambda text, folder: op_slice(app, text, folder, args.id, args.title, state),
                            lambda text: state["subject"])


def impact_rewrite(app, text, original, ids, goals):
    """(new text or None, skipped codes): each leaf of `original` becomes one per id, where it was; closed goals' maps stay."""
    lines, errors = text.splitlines(keepends=True), []
    sections = app.read_impact(text.splitlines(), errors)
    if errors:
        return None, ["bad_map"] if original in text else []
    edits, skipped = {}, []
    for section in sections:
        if any(g["closed"] and app.owns(g, section) for g in goals):
            continue
        for actor in section["actors"]:
            for change in actor["children"]:
                found = [leaf for leaf in change["children"] if leaf["kind"] == "item" and leaf["text"] == original]
                for n, leaf in enumerate(found):
                    raw = lines[leaf["line"] - 1].rstrip("\r\n")
                    bullet = re.fullmatch(r"( *[-*+] )(\S+)\s*", raw)
                    ending = lines[leaf["line"] - 1][len(raw):]
                    if not bullet:
                        skipped.append("leaf_text")
                    elif n == 0 and len(change["children"]) - len(found) + len(ids) > 30:
                        skipped.append("too_many")
                    else:
                        edits[leaf["line"] - 1] = [bullet.group(1) + i + ending for i in ids] if n == 0 else []
    if not edits:
        return None, skipped
    return "".join(piece for n, line in enumerate(lines) for piece in edits.get(n, [line])), skipped


def wardley_rewrite(app, text, original, ids):
    lines, errors = text.splitlines(keepends=True), []
    nodes = app.read_wardley(text.splitlines(), errors)
    if errors:
        return None, ["bad_map"] if original in text else []
    skipped, changed = [], False
    for node in nodes:
        if node["kind"] != "components" or original not in node["items"]:
            continue
        if len(node["items"]) + len(node["gaps"]) - 1 + len(ids) > 50 or any(i in node["items"] for i in ids):
            skipped.append("too_many")
            continue
        line = lines[node["line"] - 1]
        raw = line.rstrip("\r\n")
        cells = raw.split("|")
        idx = 6 if raw.lstrip().startswith("|") else 5
        if idx >= len(cells):
            skipped.append("bad_map")
            continue
        entries = cells[idx].split(",")
        at = next((n for n, e in enumerate(entries) if e.strip() == original), None)
        if at is None:
            skipped.append("bad_map")
            continue
        lead = entries[at][:len(entries[at]) - len(entries[at].lstrip())]
        trail = entries[at][len(entries[at].rstrip()):]
        entries[at:at + 1] = [lead + ids[0]] + [" " + i for i in ids[1:]]
        entries[at + len(ids) - 1] += trail
        cells[idx] = ",".join(entries)
        lines[node["line"] - 1] = "|".join(cells) + line[len(raw):]
        changed = True
    return ("".join(lines) if changed else None), skipped


def split_text(app, text, ident, titles, ids):
    """The backlog after `ident` is replaced, in place, by one row per title (ids minted by the caller)."""
    ops = app.ops()
    prefix, rows, endings, suffix, newline = parts = ops.table(app, text)
    index = ops.at_id(app, rows, ident)
    cells = rows[index].split("|")
    if app.sibling("inwoven_brief").parse_controls(app, cells[2].strip())[1]:
        head, _, data = cells[2].rpartition("Inwoven controls: ")
        cells[2] = f"{head}Former controls for {ident}: {data}"
    pieces = ["|".join(["", " " + i + ". " + t + " ", cells[2] if n == 0 else "  ", cells[3] if n == 0 else "  ",
                        split_status(app, cells[4], n == 0), cells[5], ""]) for n, (i, t) in enumerate(zip(ids, titles))]
    rows[index:index + 1] = pieces
    endings[index:index + 1] = [newline] * (len(pieces) - 1) + [endings[index]]
    return ops.put(parts)


def split(app, args):
    ops = app.ops()
    titles = [" ".join(t.split()) for t in args.title or []]
    if not 2 <= len(titles) <= 20:
        return refuse("inwoven: split needs 2 to 20 --title values.", 1)
    path = Path(args.file) if args.file else ops.resolve_root(args.root) / "backlog.md"
    folder, state = path.parent, {}
    try:
        text = path.read_bytes().decode("utf-8")
        open_row(app, text, args.id, False)
    except ops.Refused as refused:
        print(refused)
        return refused.code
    for t in titles:
        ops.row_cell(app, "title", t, 80, True)
    ids = ops.mint_ids(app, folder, len(titles), text)
    changes = [(path, "backlog", text, split_text(app, text, args.id, titles, ids))]
    goals = app.load(folder, "goals")[0] or [] if (folder / "goals.md").exists() else []
    skipped = []
    for kind, rewrite in (("impact", lambda t: impact_rewrite(app, t, args.id, ids, goals)),
                          ("wardley", lambda t: wardley_rewrite(app, t, args.id, ids))):
        sibling = folder / (kind + ".md")
        if sibling.exists():
            old = sibling.read_bytes().decode("utf-8")
            new, why = rewrite(old)
            skipped += [kind + ".md: skipped: " + w for w in why]
            if new is not None:
                changes.append((sibling, kind, old, new))
    code = ops.commit(app, "split " + args.id, changes, app.as_today(args.today).isoformat(), args.if_match_sha,
                      "backlog: split " + args.id + " into " + ", ".join(ids))
    if code == 0 and skipped:
        print("\n".join(skipped))
    return code


# ---- lessons: appended rows and renewed dates, never an edit of the words ----
def lesson(app, args):
    ops = app.ops()
    if need(args, "approved", "a lesson is written only with the person's approval"):
        return 2
    path = args.file if args.file is not None else ops.resolve_root(args.root) / "learnings.md"
    today = app.as_today(args.today).isoformat()
    old = path.read_bytes().decode("utf-8") if path.exists() else None
    text = old if old is not None else LESSONS
    lines = text.splitlines(keepends=True)
    rows, _ = app.parse(old, "learnings", today) if old is not None else ([], [])
    rows = rows or []
    newline = next((x[len(x.rstrip("\r\n")):] for x in lines if x.endswith(("\n", "\r"))), "\n")
    if args.action == "renew":
        if not args.match:
            return refuse("inwoven: lesson renew requires --match with the lesson's exact words.", 1)
        want = app.key(args.match).casefold()
        hit = [r for r in rows if app.key(r["lesson"]).casefold() == want]
        if len(hit) != 1:
            return refuse("inwoven: " + ("no lesson reads " if not hit else "more than one lesson reads ") + repr(args.match) + "; pass its exact words.", 1)
        drop = None
        if args.retire:
            retire_key = app.key(args.retire).casefold()
            drops = [r for r in rows if app.key(r["lesson"]).casefold() == retire_key]
            if len(drops) != 1 or drops[0] is hit[0]:
                return refuse("inwoven: --retire must match the exact words of another lesson.", 1)
            drop = drops[0]
        elif not hit[0]["live"] and sum(1 for r in rows if r["live"]) >= app.LIVE_CAP:
            oldest = min((r for r in rows if r["live"]), key=lambda r: r["date"])
            return refuse("There are " + str(app.LIVE_CAP) + " live lessons. Ask the person whether to retire \"" + oldest["lesson"] + "\" ("
                          + oldest["date"] + "), then pass --retire with its words.", 2)
        n = hit[0]["line"] - 1
        lines[n] = re.sub(r"\d{4}-\d{2}-\d{2}(\s*\|\s*)$", lambda m: today + m.group(1), lines[n].rstrip("\r\n")) + lines[n][len(lines[n].rstrip("\r\n")):]
        if drop:
            del lines[drop["line"] - 1]
    else:
        if not args.text:
            return refuse("inwoven: lesson add requires --text with the lesson words.", 1)
        words = " ".join(args.text.split())
        if not app.allowed_text(words) or (args.enforced and not app.allowed_text(args.enforced)) or (args.item and not re.fullmatch(app.ID, args.item)):
            return refuse("inwoven: lesson and enforced-by text must be on one line, up to 200 characters, no `|` or `<br>`; item is one id.", 1)
        if any(app.key(r["lesson"]).casefold() == words.casefold() for r in rows):
            return refuse(words + " is already a lesson. Use `lesson renew --match` to refresh its date.", 2)
        drop = None
        if args.retire:
            retire_key = app.key(args.retire).casefold()
            hit = [r for r in rows if app.key(r["lesson"]).casefold() == retire_key]
            if len(hit) != 1:
                return refuse("inwoven: --retire must match the exact words of one lesson.", 1)
            drop = hit[0]
        elif sum(1 for r in rows if r["live"]) >= app.LIVE_CAP:
            oldest = min((r for r in rows if r["live"]), key=lambda r: r["date"])
            return refuse("There are " + str(app.LIVE_CAP) + " live lessons. Ask the person whether to retire \"" + oldest["lesson"] + "\" ("
                          + oldest["date"] + "), then pass --retire with its words.", 2)
        if drop:
            del lines[drop["line"] - 1]
            rows = [r for r in rows if r is not drop]
        end = max([r["line"] - (1 if drop and r["line"] > drop["line"] else 0) for r in rows], default=0)
        if not rows:
            end = next((n + 2 for n, x in enumerate(lines[:-1]) if x.rstrip() == app.HEADERS["learnings"]), len(lines))
        if end and not lines[end - 1].endswith(("\n", "\r")):
            lines[end - 1] += newline
        lines.insert(end, "| " + " | ".join([words, args.enforced or "", args.item or "", today]) + " |" + newline)
    new = "".join(lines)
    if new == old:
        print("lesson: no change")
        return 0
    return ops.commit(app, "lesson " + args.action, [(path, "learnings", old, new)], today, args.if_match_sha)


# ---- link an item under an existing actor and change in impact.md ----
def link(app, args):
    if not re.fullmatch(app.ID, args.id):
        return refuse("inwoven: invalid item id " + repr(args.id) + "; use one allowed letter and three digits, for example K417.", 1)
    ops = app.ops()
    folder = args.file.parent if args.file is not None else ops.resolve_root(args.root)
    path = args.file if args.file is not None else folder / "impact.md"
    today = app.as_today(args.today).isoformat()
    text = path.read_bytes().decode("utf-8")
    if (folder / "backlog.md").exists() and args.id not in (app.backlog_ids(folder) or {args.id}):
        return refuse("inwoven: " + args.id + " is not in backlog.md; add the item first.", 1)
    errors = []
    lines, sections = text.splitlines(keepends=True), app.read_impact(text.splitlines(), errors)
    if errors:
        return refuse("inwoven: impact.md does not pass check; fix it first (run check).", 1)
    wanted = args.goal.strip()
    hits = [s for s in sections if (s["id"] == wanted if re.fullmatch(r"goal-[1-9][0-9]*", wanted) else app.key(s["goal"]).casefold() == app.key(wanted).casefold())]
    if len(hits) != 1:
        return refuse("inwoven: " + ("no map" if not hits else "more than one map") + " for " + repr(wanted) + "; use the goal-<n> id or the heading.", 1)
    goals = (app.load(folder, "goals")[0] or []) if (folder / "goals.md").exists() else []
    if any(g["closed"] and app.owns(g, hits[0]) for g in goals):
        return refuse("Closed goal: its map is frozen; do not edit it", 1)
    actor = [a for a in hits[0]["actors"] if app.key(a["text"]).casefold() == app.key(args.actor).casefold()]
    change = [c for a in actor for c in a["children"] if app.key(c["text"]).casefold() == app.key(args.impact).casefold()]
    if len(change) != 1:
        return refuse("inwoven: that actor and change are not in the map; ask the person before adding them.", 1)
    leaves = change[0]["children"]
    if any(x["kind"] == "item" and x["text"] == args.id for x in leaves):
        return refuse("inwoven: " + args.id + " is already linked under that change.", 1)
    if len(leaves) >= 30:
        return refuse("inwoven: that change already has 30 leaves.", 1)
    after = (leaves[-1] if leaves else change[0])["line"]
    ref = lines[after - 1]
    body = ref.rstrip("\r\n")
    shape = re.fullmatch(r"( *)([-*+]) .*", body)
    indent = shape.group(1) + ("" if leaves else "  ")
    newline = next((x[len(x.rstrip("\r\n")):] for x in lines if x.endswith(("\n", "\r"))), "\n")
    ending = ref[len(body):]
    if not ending:
        lines[after - 1] += newline
    lines.insert(after, indent + shape.group(2) + " " + args.id + (ending if ending else ""))
    return ops.commit(app, "link " + args.id, [(path, "impact", text, "".join(lines))], today, args.if_match_sha)


def add_commands(commands, today_arg):
    """Register the commands of this module; returns {command: handler(app, args)}."""
    def make(name, help, requested=None):
        p = commands.add_parser(name, help=help)
        p.add_argument("--root", type=Path, help="product files directory; default: found by `locate`")
        p.add_argument("--today", type=today_arg, help="today as YYYY-MM-DD; default: the local date")
        p.add_argument("--if-match-sha", help="refuse (exit 2) unless the file's sha256 is this")
        if requested:
            p.add_argument("--" + requested, action="store_true", help="the person asked for this")
        return p

    def item(name, help, requested=None, backlog=True):
        p = make(name, help, requested)
        p.add_argument("id")
        if backlog:
            p.add_argument("--file", type=Path, help="the backlog.md to edit; default: backlog.md in the product folder")
        return p
    p = item("accept", "Mark an item Done on the person's request", "requested")
    who = p.add_mutually_exclusive_group()
    who.add_argument("--by", help="the person's name; default: git config user.name")
    who.add_argument("--unnamed", action="store_true", help="the person gave no name")
    p = item("reopen", "Reopen a Done item on the person's request", "requested")
    p.add_argument("--status", choices=("In Progress", "To Do"), help="fallback status when the item has no From note; default: In Progress (refuses if From differs)")
    item("slice", "Add a new item below the work in progress").add_argument("--title", required=True)
    item("split", "Replace an item with several").add_argument("--title", action="append", help="repeat 2 to 20 times")
    p = make("lesson", "Add or renew a lesson in learnings.md", "approved")
    p.add_argument("action", choices=("add", "renew"))
    p.add_argument("--file", type=Path, help="the learnings.md to edit; default: learnings.md in the product folder")
    p.add_argument("--text")
    p.add_argument("--enforced")
    p.add_argument("--item")
    p.add_argument("--retire", help="words of the lesson to retire when 30 are live")
    p.add_argument("--match", help="the exact words of the lesson to renew")
    p = item("link", "Link an item under an existing actor and change in impact.md", backlog=False)
    p.add_argument("--file", type=Path, help="the impact.md to edit; default: impact.md in the product folder")
    p.add_argument("--goal", required=True)
    p.add_argument("--actor", required=True)
    p.add_argument("--impact", required=True)
    return {"accept": accept, "reopen": reopen, "slice": slice_item, "split": split, "lesson": lesson, "link": link}
