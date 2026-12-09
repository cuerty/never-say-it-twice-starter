# project-lore

A Claude Code plugin that gives Claude a project memory. It keeps what you agree while you work (decisions
with who, when and why, rules for one folder or task, rules that end, lessons from failures). It brings
each one back at the moment it matters, retires it when its end condition is met, and blocks a rule that
keeps getting broken.

Entry for Proxify's "Never say it twice" challenge. Python 3 standard library only: no install step, no
dependencies, no network calls, no model calls of its own.

## Install

```
/plugin install project-lore --marketplace cuerty/never-say-it-twice-starter
```

Or try it from a clone: `claude --plugin-dir /full/path/to/solution` (or `./try-plugin ~/some-project`).
It needs `python3` (3.8 or later) and `git` on your PATH.

## What you see

- **Session start:** one line, for example `lore: 2 global, 5 scoped · ended 1 (keep-checkout-frozen) · 1 stale`.
  Claude gets the global entries in full and a one-line index of the scoped ones, never the whole store.
- **While you talk:** say "we decided…", "from now on…", "until the redesign is merged…", or correct
  Claude, and it keeps the point with the `lore` command, then tells you what it kept and where.
- **While it works:** the first time Claude touches a rule's folder, command or task, the rule shows up first.
  A command that failed in an earlier session gets its lesson before it runs again. A guarded rule that has
  been broken before is blocked, and you see `lore: blocked Edit (rule …)` with the rule and its reason.

## What it writes, and where

All in the project you work on. Nothing goes to `~/.claude` or to the plugin folder.

| Path | What | Commit it? |
|---|---|---|
| `.claude/lore/lore.json` | active entries: text, why, who, when, scope, end condition, anchors, guard | yes, it's the team's memory |
| `.claude/lore/archive.json` | retired and superseded entries, with the reason. Never loaded | yes |
| `.claude/lore/.state/` | per-session scratch (rules already shown, failed command + exit code), violation counters, last-used | no (its own `.gitignore`) |
| `CLAUDE.md` | only durable, always-true facts. Claude edits lines in place with the normal Edit tool, so you see and accept each change | yours |

One entry looks like this:

```json
{"id": "leave-checkout-alone", "kind": "rule", "text": "Leave src/ui/checkout.html alone",
 "why": "Bo is rebuilding it on the redesign branch", "who": "Bo", "when": "2026-12-09T02:10Z",
 "scope": {"paths": ["src/ui/checkout.html"], "commands": [], "keywords": []},
 "until": {"merged": "redesign", "date": "", "exists": "", "gone": "", "text": ""},
 "anchors": ["src/ui/checkout.html"], "guard": {"tools": ["Edit", "Write", "Bash"],
 "paths": ["src/ui/checkout.html"], "command": "", "block_after": 1}, "status": "active"}
```

## How secrets are kept out

- **One write path.** Every file the plugin writes goes through `safe_write()` in `solution/lib/core.py`.
  For the store it refuses the whole write if anything looks like a secret. For scratch and counters it
  redacts the value, checks again, and drops the write if anything is still there.
- **What counts as a secret:**
  - known key formats: Anthropic/OpenAI, GitHub, npm, GitLab, AWS, Slack, Stripe, Google, JWT, private keys;
  - `user:pass@` URLs, bearer and `Authorization:` headers, and CLI credentials (`-u user:pass`, `--token X`, `--password X`);
  - `NAME_TOKEN=value` and `password: value` pairs;
  - hex keys of 32 or more characters, and dense high-entropy strings;
  - any literal value from the project's `.env*` files, up to four folders deep. Those files are read
    only to compare, in memory, at write time, and their values are never stored.
- **Nothing raw is kept.** No transcript, no tool output, no command output. For a failed command, the
  scratch keeps only its shape: the program and plain words, with every value masked
  (`mysql -u root …`). It also keeps the exit code. Scratch files are deleted after two days.
- Tested by planting a fake Stripe key and a password in `.env`, then pushing them through every hook
  and the CLI (`tests/test_lore.py`), and by asking Claude to remember them (`tests/scenario.sh`).
  For keeping `.env` away from Claude itself, see Proxify's Secrets & Sandboxing guide.

## The six jobs

| Job | When it triggers | How |
|---|---|---|
| **Remember what was agreed, and why** | You state a decision. UserPromptSubmit spots decision words (regex only, no text kept). If Claude doesn't keep it, Stop asks once | `lore add --kind decision --who … --why …` stamps the time. The next session gets it at start (global) or at its scope (scoped). |
| **Know when a rule stops applying** | Every session start | End conditions are declarative and checked by code: `--until-merged BRANCH` (merge commit or fast-forward since the rule was made), `--until-date`, `--until-exists`, `--until-gone`. A met condition moves the entry to the archive and Claude tells you. Free-text conditions (`--until "…"`) are handed to Claude to verify. Anchors (`path` or `path:symbol`) and backticked paths in `CLAUDE.md` that no longer exist are reported as stale, with the line. |
| **Apply a rule only where it belongs** | First Read/Edit/Write/Bash in the scope, or a prompt with the task word | `--path GLOB`, `--command REGEX`, `--keyword WORD`. A scoped entry is never injected at session start or elsewhere, and is shown once per session. A Read gets it attached. The first Edit, Write or Bash in the scope is held once with the rule as the reason, because hook context otherwise arrives after the action. The retry goes through. |
| **Learn from what went wrong** | A Bash command fails (PostToolUseFailure), then a different one succeeds (PostToolUse) | The pair is queued (commands and exit code only). At Stop, Claude is asked once to keep the lesson, scoped to the failing command. Next session the failing form is held once with the lesson before it runs. |
| **Keep the instructions clean** | Every `lore add`, plus `lore lint` | Near-duplicates are refused ("already kept as [id]"). Overlapping entries in an overlapping scope are refused unless `--supersedes ID` (the old one goes to the archive) or `--force`. A size budget applies (60 entries, 300 characters a field). The CLI names any `CLAUDE.md` line that says something close, so Claude edits it in place instead of adding a contradicting one. `lint` reports overlaps, duplicate lines, files over 200 lines, rules that never fire, stale paths. |
| **Stop a rule being broken again** | A tool call matches a rule's guard (`--guard-path`, `--guard-command`) | It escalates in three steps. First, if Claude has not seen the rule this session, the action is held once and the rule is shown; nothing is counted. Next, a break is allowed with a reminder and counted. After that (`--block-after`, default 1), PreToolUse denies the action with the rule, its reason, who and when. A path guard counts Bash only when the command writes (`>`, `sed -i`, `rm`, `mv`…); reads never count. When you correct Claude ("I told you…"), it runs `lore violated ID`, so a rule broken outside a guard counts too. A rule that lives only in `CLAUDE.md` is moved into the store with a guard. |

## Extensions

- **A failing command becomes an instruction:** a failure followed by what worked becomes a lesson scoped
  to the failing command. It is delivered (the command held once) before the next attempt, in any later
  session. With `--guard-command`, the failing form is blocked after one more try.
- **Retire instructions that never matter:** `lore lint` lists scoped entries that have not fired in 30 days,
  with the `lore retire` line to run. End conditions retire entries on their own.
- **Back an instruction with a check:** a guard is a declarative check (tool plus path glob, or command regex)
  that PreToolUse runs on every call. Nothing from the store is ever executed.

## Known limits

- **Merges:** a merge commit or a fast-forward is detected. A squash or rebase merge cannot be seen in git.
  When the branch is gone, Claude is asked at session start to check `git log` and retire the entry.
- **Command shapes:** they are coarse on purpose. Claude still has the full command in its own context when it
  writes the lesson.
- **Reading `.env`:** the plugin cannot stop Claude itself from reading `.env`. Use permission deny rules and
  the sandbox for that.

## Why this design

The design follows Proxify's guides:
- **Hooks Playbook:** "CLAUDE.md is a suggestion, hooks enforce". Blocking happens in PreToolUse ("Post is too late"). Learning happens in Stop, not on every prompt, and nothing is saved at SessionEnd.
- **Context Distribution:** each instruction lives in one layer. `CLAUDE.md` keeps durable, always-true facts. Everything conditional, scoped or temporary lives in the store and reaches Claude through hooks, so it never sits in a file Claude doesn't open.
- **Writing CLAUDE.md:** files stay short (one line per concern, under 200 lines). Lines are replaced, not appended.

Claude Code's own `.claude/rules/` path rules load only on Read and Edit, and they carry no reason, no end condition and no counter. That's why there's a store.

Only PreToolUse ever denies: a guarded rule broken before, or the first action in a rule's scope (held once). Every hook fails open: on any error it prints nothing and exits 0. Hooks of one project run one at a time (an `flock` on `.state/lock`), so parallel tool calls don't lose counts.

## Layout

```
solution/
  .claude-plugin/plugin.json
  hooks/hooks.json          SessionStart, UserPromptSubmit, PreToolUse, PostToolUseFailure, PostToolUse, Stop
  lib/core.py               store, safe_write + secret gate, scope matching, end conditions, staleness
  lib/hooks.py              the hook handlers
  bin/lore                  the CLI (on Claude's PATH while the plugin is on)
  skills/lore/SKILL.md      when and how Claude keeps things, and where each instruction belongs
tests/test_lore.py          fixture tests: hook JSON piped into each handler, CLI on a scratch git repo
tests/scenario.sh           end to end: the six jobs across separate ./try-plugin sessions
docs/spec.md                the one-page spec
DEMO.md                     the video script
```

Run the tests: `python3 -m unittest discover -s tests -v`. The scenario: `tests/scenario.sh` (about 10 minutes, uses your Claude account).
