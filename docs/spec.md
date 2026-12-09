# project-lore: spec (one page)

Claude gets a project memory: it learns while you work, notices when something stops being true,
and brings the right entry back at the moment it matters. Python 3 stdlib only, no network, no install step.

## Layers (each instruction lives in exactly one)

| Layer | Holds | Loaded |
|---|---|---|
| `CLAUDE.md` (project's own) | durable, always-true, project-wide facts, one line each, edited in place | every session, by Claude Code |
| `.claude/lore/lore.json` | decisions, scoped rules, temporary rules, lessons: each with why, who, when | never whole: hooks pick entries |
| `.claude/lore/archive.json` | retired and superseded entries, with the reason | never |
| `.claude/lore/.state/` (gitignored) | per-session scratch, violation counters, last-used | read by hooks only |

Why not `.claude/rules/*.md`: native path rules load only on Read/Edit, carry no end condition, no
counters and no guard. A store plus hooks covers Bash commands, task keywords and escalation too.

## Entry (one per rule, decision or lesson)

```json
{"id": "no-edit-billing", "kind": "rule|decision|lesson", "text": "Leave src/billing/ alone",
 "why": "redesign in flight", "who": "Ana", "when": "2026-12-09T02:10Z",
 "scope": {"paths": ["src/billing/**"], "commands": [], "keywords": []},
 "until": {"merged": "redesign", "date": "", "exists": "", "gone": "", "text": ""},
 "anchors": ["src/billing/invoice.py:render"],
 "guard": {"tools": ["Edit", "Write"], "paths": ["src/billing/**"], "command": ""},
 "status": "active"}
```
No scope means global. `until` is declarative and checked by code; `text` is handed to Claude to verify.
Guards are a tool list plus a path glob or command regex: nothing from the store is ever executed.

## One write path

`lore` (in the plugin's `bin/`, so it is on Claude's PATH) is the only writer of the store, and every write
(store, archive, state) goes through `safe_write()`, which refuses store writes and redacts state writes
that match: known key formats, `key=value` secrets, long high-entropy tokens, or any literal value found
in the project's `.env*` files (read in memory to compare, never stored). No transcript, tool output or
command output is ever written. `add` dedupes (similar text: refuse, name the twin), detects conflicts
(overlapping text and scope: refuse unless `--supersedes ID`), enforces a budget (60 active entries,
300 chars per field) and points at `CLAUDE.md` lines that say the same thing, so Claude edits them in place.

## Hook map

| Event | Does | Person sees |
|---|---|---|
| SessionStart | expire entries whose `until` is met (archive), check anchors and `CLAUDE.md` paths for staleness, inject global entries + a one-line index of scoped ones, list free-text conditions to verify | "lore: 3 global, 5 scoped; retired 1 (branch redesign merged); stale 1" |
| UserPromptSubmit | regex only: inject entries whose task keywords match; flag "this looks like a decision/correction" in scratch (no prompt text kept) | nothing |
| PreToolUse | entries scoped to the file or command, once per session each: attached to a Read, or the first Edit/Write/Bash is held once with the rule as the reason (context from PreToolUse would arrive after the action). Guard hit: unseen rule held once, then a break is allowed and counted, then denied with the rule and its why | the hold or deny reason |
| PostToolUseFailure | Bash: note the failing command (redacted, no output) in scratch; inject matching lessons | nothing |
| PostToolUse | Bash success of a similar command after a failure: queue a lesson candidate | nothing |
| Stop / PreCompact | if the turn has an unrecorded candidate or flagged decision, block once and ask Claude to record it with `lore` (or say why not). Guard: `stop_hook_active`, one block per flag | Claude records it, then stops |

## The six jobs: trigger and what the person sees

1. **Agreed, and why.** You say "let's use pnpm, npm broke the lockfile". UserPromptSubmit flags it; Claude runs
   `lore add` (who, when, why), or Stop asks it to. Next session: SessionStart injects it; ask "why pnpm?" and Claude answers with who and when.
2. **Stops applying.** `--until-merged redesign`: at the first session after the merge, SessionStart archives it and
   says so. An anchor or a `CLAUDE.md` path that no longer exists is reported as stale, with the line, at session start.
3. **Only where it belongs.** A rule scoped to `src/billing/**` is injected when Claude first reads or edits a file there,
   or runs a matching command, or a prompt names its keyword. It is never injected elsewhere.
4. **Learn from failure.** `pytest` fails, `uv run pytest` works: the pair becomes a candidate; Stop asks Claude to record
   the lesson, scoped to the command. Next session, before `pytest` runs, PreToolUse delivers the lesson.
5. **Clean instructions.** `lore add` refuses duplicates and conflicts, `--supersedes` archives the old entry, and it
   names the `CLAUDE.md` line to edit in place. `lore lint` reports long files, duplicate lines, stale paths.
6. **Stop repeat breaks.** A rule with a guard: shown first (action held once), then a break is allowed with a
   reminder and counted, then the action is denied with the rule and its why. Corrections ("I told you…") make Claude run `lore violated ID`.
