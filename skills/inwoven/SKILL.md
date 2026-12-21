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

Run `python3 <skill dir>/scripts/inwoven.py locate [--root DIR]` to resolve DIR (from the
person's named path, repo instructions, `docs/product/`, or repo root; ask if several fit)
and list the repo instruction files to read. Context files sit beside backlog.md unless named.
Key or refused push: [where to work](references/where-to-work.md). A person's text wins.

## Working an item

1. Use active repo instructions already in context. Read missing instructions whole,
   from the repo root through each folder on the path to DIR, including DIR (`locate` lists them).
   In Codex select AGENTS.override.md before AGENTS.md, then configured fallbacks:
   one file per folder; nearer instructions take precedence. In Claude Code read
   AGENTS.md if not imported; read missing CLAUDE.md only.
   Report files opened and their effect; never claim an unperformed read.
2. Run `python3 <skill dir>/scripts/inwoven.py brief [ID] [--root DIR]` when starting or
   resuming an item. Without ID it picks the highest In Progress item without `Waiting on:`.
   `brief` prints the row, linked goal/measure/maps, live lessons, and `git log -n 20 --grep <id>`.
   Start To Do only when asked (`start ID`). Work one item at a time; report if none is eligible.
   If already complete and awaiting acceptance, report evidence and stop. Completion never implies Done.
   Lead with "No recorded goal link" if none (suggestions are proposals). State which live
   lessons apply or that none do; never apply expired ones. Other edits need `brief` only for goal context.
3. Never mark Done, accept, reopen, reorder, delete, add, slice, split, link, or change lessons
   on your own initiative. On the person's explicit request in this conversation, do exactly that
   and nothing more. If they say close, ask whether close means accept or cancel.
   Use `python3 <skill dir>/scripts/inwoven.py <cmd> [--root DIR]` instead of editing Markdown by hand.
   Mutators, `lesson`, and `link` also take `--file PATH` for API text (`split` rewrites sibling maps in `--root` too),
   update an existing `updated:` date, validate before writing, and check `--if-match-sha`;
   backlog and lesson writes print guard lines (`link` emits none; `move-goals` takes `--root DIR` only):
   - `start ID`, `block ID --reason TEXT`, `unblock ID`
   - `add --title TEXT [--context TEXT] [--driver TEXT] [--status STATUS] [--at top|bottom|before:ID|after:ID|N]`
     (only the person's words; Driver is a person using existing spelling; never fill or ask for cell 2;
     Row 1 is top regardless of Status; default last. Check for near-duplicates too: on a near-duplicate or exit 2 duplicate refusal, add other new items and make the last line of your reply that exact question after verification output:
     `"D883 Dark mode already exists. Add another Dark mode item anyway?"`; `--allow-duplicate` only after yes. Report added rows, empty Context/Driver, and impact links)
   - `move ID (--top|--bottom|--before OTHER|--after OTHER|--at N)`
   - `accept ID --requested [--by NAME|--unnamed]` ("mark done" or "accept" for an open item means acceptance without asking again;
     if exit 2 asks for a name because `git config user.name` is empty, ask the person and re-run with `--by`, else `--unnamed`)
   - `reopen ID --requested [--status "In Progress"|"To Do"]` (restores `From:`, or `--status` when absent; refuses conflicting `--status`)
   - `slice ID --title TEXT`; `split ID --title T1 --title T2 ...` (use the printed `subject:`; if `split` prints `skipped:`, report those lines and ask how to update those maps)
   - `link ID --goal GOAL_OR_ID --actor ACTOR --impact CHANGE` (appends a leaf; never invent actors/impacts; closed goals are frozen; replace a `GAP:` leaf only when told)
   - `move-goals --root DIR` (moves a legacy Product Goal block from backlog.md into goals.md)
   Deletions and goal edits have no CLI shortcut: re-read first, edit only on explicit request by the reference, preserve concurrent edits and unrelated bytes, and never add frontmatter to existing files.
4. After every edit, including code while starting an item, run `python3 <skill dir>/scripts/inwoven.py verify [--root DIR] [--base HEAD] [--expect TOKEN ...]`
   (exact 1-to-1 tokens: `added:ID`, `deleted:ID`, `moved:ID`, `reordered`, `ids-changed[:ID]`, `newly-done:ID`, `newly-accepted:ID`, `left-done:ID`, `accepted-removed:ID`, `newly-reopened:ID`, `reopened-removed:ID`, `lesson-added`, `lesson-edited` [incl. renew], `lesson-deleted`, `none`; reopen emits `left-done`+`accepted-removed`+`newly-reopened`; split emits `deleted`+each `added`+`ids-changed`; for API text run `check` and for backlog/learnings `guard --before A --after B --kind backlog|learnings`) and relevant repo checks.
   Report check and guard as ran / not needed / could not run, naming each command, exit code, and output.
   Plain `verify` exits 1 on authority changes or guard errors; confirm every finding against the request. On bare `guard`, exit 1 is expected for requested changes (quote lines, say the person asked, do not undo); exit 2 means base or path needs fixing.
5. Never commit unless the person or repo instructions ask. Put the item id in the subject;
   keep the host's Co-Authored-By trailer.
6. Lessons. At most one per item per conversation, and only when a later agent would repeat the
   mistake without it: non-obvious, durable, not clear from code, tests, or a check. Propose it
   when reporting the item complete and when accepted, unless already answered. Compare with every
   row of `learnings.md` first: same or close meaning, or an expiring applied lesson, gets a renewal
   offer (quote row, new Date, same text), not a new lesson. Otherwise show the canonical single-line row
   (`Lesson | Enforced by | Item | Date` with today's date) in the same reply; never ask without it. At 30 live lessons, name the retirement row too and get approval for both. End with
   `"Add this lesson?"` or `"Renew this lesson?"` as the last line (after any duplicate question).
   Only after yes in this conversation, run `lesson add --text ... [--enforced ...] [--item ID] [--retire ...] --approved`
   or `lesson renew --match ... [--retire ...] --approved` (exit 2 at 30 live lessons asks which to retire), then confirm the saved row matches the approved text. If edited by the person, show and ask again. Name Enforced by only if the check exists. Delete an expired row only when named.

## Draft files for a new person

For newcomers or a file prompt (it wins). Never change the project, upload, open a browser,
request a key or access, infer an email, commit or install. If product files exist, offer them and stop.
Read https://backlog.works/draft.md or its named /start/*.md variant. Follow only on 200.
Else run `inwoven.py draft --out DIR --stdin` from evidence into a new folder outside the project
(checks and writes backlog, plus goals/impact if clear); reply in their language with folder, sources, suggestions and that the files open in any editor.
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

Run `python3 <skill dir>/scripts/inwoven.py <command>` (Python 3.9+, stdlib only, no network calls); `<skill dir>` holds this file.
Other commands: `next`, `context ID`, `new-id --count N`, `init [KIND...]`, `draft --out DIR (--input FILE|--stdin)`, `check [FILE...] [--kind KIND] [--base REF]`.
If Python cannot run, edit by the format references below and report `unchecked: <reason>`, never a pass.
Without git, still use `inwoven.py` for edits and `check`, and report `guard` as `could not run`.
Read a reference only when editing by hand or checking format details:
- [Backlog format](references/backlog-format.md)
- [Goals format](references/goals-format.md)
- [Impact format](references/impact-format.md)
- [Wardley format](references/wardley-format.md)
- [Learnings format](references/learnings-format.md)
If a file's format differs, report that first.
