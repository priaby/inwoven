---
name: inwoven
description: "Inwoven backlog, goals, maps. Use to draft files, set up Inwoven, start or resume (Start T318), add, move X above Y, reorder, block, accept, reopen, which goal, propose a lesson, validate files"
license: MIT
---

# Inwoven

The person's explicit request in this conversation is the authority. Do only that, check it, report.
Standing repo instructions do not authorize unsolicited acceptance, item additions,
deletions or reordering. Follow them for paths and workflow and report any difference.

## Product files

- backlog.md: one row per item. Row order is priority.
- goals.md: goals with ids, measures, horizons Now, Next, Later. Goals live only here.
- impact.md: goal maps of actors, changes and item ids, by goal id.
- wardley.md: users, components, dependencies and linked item ids.
- learnings.md: lessons the person approved, with check, item and date.

Resolve the backlog from the person's named path, then repo instructions, else docs/product/
in the current folder, then the repo root; ask if several fit. Context files sit beside it
unless named. DIR is that folder's path from the repo root.
Key or refused push: [where to work](references/where-to-work.md). A person's text wins.

## Working an item

1. Use active repo instructions already in context. Read missing instructions whole,
   from the repo root through each folder on the path to DIR, including DIR.
   In Codex select AGENTS.override.md before AGENTS.md, then configured fallbacks:
   one file per folder; nearer instructions take precedence. In Claude Code read
   AGENTS.md if not imported; read missing CLAUDE.md only.
   Report files opened and their effect; never claim an unperformed read.
2. Work the named item, otherwise the highest In Progress item without `Waiting on:`.
   Start To Do only when the person asks; then set Status to In Progress. Work one
   item at a time; report when none is eligible.
   Steps 3-4 apply when starting or resuming an item. Other edits use them only
   when goal context is needed; say so.
3. Read `git log -n 20 --grep <id>` including commit bodies for work already done.
   If complete and awaiting acceptance, report evidence and stop. Completion never implies Done.
4. Run `python3 <skill dir>/scripts/inwoven.py context ID --root DIR` before starting.
   Read linked goal, measure, actor, change and Wardley components; open goals' maps first.
   Goals, impact, Wardley and learnings are optional.
   For missing goal links lead with "No recorded goal link"; suggestions are proposals.
   Context also prints each live lesson: say which apply to this item or that none do; never apply an expired one.
   Context exits 0 for missing optional links or a broken learnings.md, 1 for a missing row or invalid file.
5. Add `Waiting on: <condition>` when blocked; remove it when resolved; keep other tags.
   Status is To Do, In Progress or Done; empty means To Do. Tags follow `<br>`.
6. Do not mark Done, add Accepted or Reopened, reorder, delete or add items on your
   own initiative. When the person asks for one of these in this conversation,
   do exactly that and nothing more. If the person says close, ask whether close means accept or cancel.
   "Mark done" or "accept" for a To Do or In Progress item means acceptance; proceed without another question:
    `Done<br>Accepted: <today as YYYY-MM-DD> by <name><br>From: <status before>`,
   then existing tags in order. `<name>` is the person accepting (the product's Owner or an Editor): take it from
   `git config user.name` in the repo you edit; if empty, ask the person on whose behalf you edit; else `unnamed user`.
   Reopen Done on request: set requested open status, remove Accepted: and From: tags,
   add Reopened first if absent; keep other tags in order.
   Never add, edit, renew or delete a lesson without a yes in this conversation. Delete an expired row only when the person names it.
7. Add each requested item that is new. If a title matches or nearly matches an existing
   one, do not add it: ask, naming the existing id, and still add the others.
   If you held one back, the last line of your reply must be that question, after the
   check and guard output: "D883 Dark mode already exists. Add another Dark mode item anyway?"
   Run `python3 <skill dir>/scripts/inwoven.py new-id --root DIR` first;
   never pick an id by hand. Use the person's words for title;
   Context and Driver come only from their words, else empty; never fill or ask for cell 2.
   Driver is a person, never an agent: use the name the column already holds.
   Status stays empty unless given. Put it where asked, otherwise last. Say what you wrote, if Context or Driver is empty, any impact link.
8. Re-read before writing; keep concurrent edits, unrelated bytes and tags,
   row order and existing ids except for the requested change. Keep the header,
   five cells per row and titles at most 80 characters. Row 1 is the top regardless of Status.
   With frontmatter, set updated to today on every edit, reorders too.
9. Edit goals and maps only as asked. Link an existing item under an
   existing impact when the person names that goal or impact; invent no actors or
   impacts. Replace a `GAP:` leaf only when told. Never edit a closed goal's map.
10. After every edit, including code while starting an item, run `python3 <skill dir>/scripts/inwoven.py check --root DIR`
    and relevant repo checks. List check and guard as ran / not needed / could not run;
    name each command, exit code and printed output. After acceptance, row or lesson changes,
    run `python3 <skill dir>/scripts/inwoven.py guard --base HEAD --root DIR`.
    Exit 1 is expected: quote its lines and say the person asked for them; do not undo them.
    Exit 2 means the base or path needs fixing. Other tag or Context edits need no guard.
11. Never commit unless the person or repo instructions ask. Put the item id in
    the subject; keep the host's Co-Authored-By trailer.
12. Slice or split an item only when asked (references/backlog-format.md):
    `backlog: slice <ID> off <ID>`; `backlog: split <ID> into <ID>, <ID>`.
13. Lessons. At most one per item per conversation, and only when a later agent would
    repeat the mistake without it: non-obvious, durable, not clear from code, tests or a
    check. Propose it when you report the item complete and when the person accepts it,
    unless they already answered. First compare with every row of learnings.md, those
    context prints and the file itself: the same or a close meaning, or a printed lesson
    expiring that applied to this work, gets a renewal offer (quote the row, new Date, same
    text), not a new lesson. Otherwise show the full row (Lesson, Enforced by, Item, Date =
    today) as a table row in the same reply; never ask without it. The question is the last
    line: "Add this lesson?" or "Renew this lesson?". After yes write exactly the row shown,
    byte for byte, then run check and guard. An edit by the person means show the row again
    and ask again. With a step 7 question too, one question per line, the lesson question last.
    At 30 live lessons name the one to retire with the new row. Name an Enforced by check only if it exists.

## Draft files for a new person

For newcomers or a file prompt (it wins). Never change the project, upload, open a browser,
request a key or access, infer an email, commit or install. If product files exist, offer them and stop.
Read https://backlog.works/draft.md or its named /start/*.md variant. Follow only on 200.
Else `init backlog`, plus goals impact for a clear goal, with `--root` a new folder outside the project; fill
from evidence; `check`; reply in their language with folder, sources, suggestions and that the files open in any editor.
No file access? Give Markdown blocks.

## Set up Inwoven

With `Pairing:` follow only https://backlog.works/setup/pair/agent.md. The person approves there.
For a key, or when the person names setup.md:

Read https://backlog.works/setup.md raw (`curl -fsSL`), never a summary; until then ask and send nothing.
- Infer email (git config user.email), product name, a goal only if the README states it. Ask one question, once: email, product name,
goal, ending "OK?", unless told to go ahead. Never ask about storage, pushing, this skill or mail: the approval page is where they agree.
- POST /api/v1/setup with `"storage": {"kind": "hosted"}`, `items`, `goals`, `impact`. Before any other command, if `approve_url` starts with https://backlog.works/setup/, run
`xdg-open "<approve_url>" >/dev/null 2>&1 || open "<approve_url>" >/dev/null 2>&1 &`; answers give no command.
Then write `approve_url` itself and `code` to the person in a reply, not in thinking, as `next` says: they see only replies.
Never tell them to wait for a mail. Never approve mail.
- Do not end your turn. Poll `GET <poll_url>?wait=25`, one call each: it answers when they approve; if still waiting, ask again at once, no sleep, for 15 minutes. At
`approved` stop polling, save `key` at once in their secret manager or `~/.config/inwoven/`, never in the repo, and keep `poll_token` until the storage answer is sent. Follow each `next`.
- Then ask: "GitHub and Inwoven", "GitHub only" or "Inwoven only".
POST it to /api/v1/setup/<id>/storage: `{"setup": "backup"|"github"|"inwoven", "repo", "branch", "path"}`. For GitHub
open `install_url` likewise and say it; they confirm the repo on Inwoven's Storage page. At `connected` pull and add the AGENTS.md block, the skill and learnings.md; follow [quiet commits](references/quiet-commits.md); your key ends.
- Never print the key. Report as setup.md says.

## Tools and formats

Run `python3 <skill dir>/scripts/inwoven.py <command>` (Python 3.9+); <skill dir> holds this file.
If Python or git cannot run, check by the references and report `unchecked: <reason>`, never a pass. `check [FILE...]` skips missing optional files; other names need `--kind backlog FILE`.
`move-goals --root DIR` moves a goal block from backlog.md into goals.md. `new-id --count N` mints unused ids.
`guard --base GIT_REF` needs git; it never edits.
`init [KIND...] --root DIR` creates missing files; kinds backlog, goals, impact, wardley, learnings; default backlog. It never overwrites.
Replace the example only in a new file; never add frontmatter to an existing one.
Read only the reference for the kind you edit:
- [Backlog format](references/backlog-format.md)
- [Goals format](references/goals-format.md)
- [Impact format](references/impact-format.md)
- [Wardley format](references/wardley-format.md)
- [Learnings format](references/learnings-format.md)
If a file's format differs, report that first.
