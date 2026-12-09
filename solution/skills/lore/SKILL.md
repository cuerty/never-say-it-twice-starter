---
name: lore
description: Use when the person states a decision, a preference, a project rule or convention ("from now on", "we use X", "never", "always"), a rule with an end ("until the redesign is merged", "for this sprint"), a rule for one folder, task or command, or corrects you for breaking a rule; when a command failed and a different one worked; when a lore hook asks you to keep something; or before editing CLAUDE.md. Keeps it in the project's lore store with who, when and why, so later sessions get it at the right moment.
---

# Keeping project lore

`lore` is on your PATH. It is the only way to write the store (`.claude/lore/lore.json`). Never edit that
file by hand. Hooks deliver what you keep: global entries at session start, scoped ones when you touch
their files, commands or task, lessons before the command that failed last time.

## Where an instruction goes (exactly one place)

| It is | Put it |
|---|---|
| a durable, always-true, project-wide fact (build command, stack, layout) | one line in `CLAUDE.md`, edited in place with the Edit tool |
| a decision with a reason, a scoped rule, a temporary rule, a lesson from a failure | `lore add` |
| a rule that has been broken before and must not be broken again | `lore add` with a guard |

If `lore add` prints a `CLAUDE.md` line that says something close, edit or remove that line so both
don't stand. Never append a line to `CLAUDE.md` that contradicts an existing one: replace the old line.

## Keep it

```bash
lore add --kind decision --text "Use pnpm, not npm" --why "npm rewrote the lockfile and broke CI" \
  --who "Ana" --command '\bnpm (i|install|ci)\b'
lore add --text "Do not touch src/checkout/" --why "redesign in flight" \
  --path 'src/checkout/**' --until-merged redesign --guard-path 'src/checkout/**'
lore add --kind lesson --text "Run tests with 'make test'; plain pytest misses the env" \
  --why "pytest failed: DB url unset" --command '^pytest'
```

- `--text`: the rule in one sentence, as an instruction. `--why`: the person's reason, in their words.
  `--who`: who said it (the person's name if you know it; default git user.name).
- Scope as narrowly as the person meant: `--path GLOB`, `--command REGEX`, `--keyword WORD` (task words in
  a prompt). No scope means it applies everywhere and is shown every session: use that sparingly.
- End condition when there is one: `--until-merged BRANCH`, `--until-date YYYY-MM-DD`, `--until-exists PATH`,
  `--until-gone PATH`; anything else `--until "free text"` (you are asked to check it each session).
- `--anchor path[:symbol]` for code the rule talks about: if it moves or vanishes the rule is flagged stale.
- Guard (`--guard-path GLOB`, `--guard-command REGEX`): the action that breaks the rule. The first break is
  allowed with a reminder, later ones are blocked. `--block-after 0` blocks at once (only if the person asks).

## When it says no

- "already kept as [id]" or "overlaps [id]": if the new one replaces the old, rerun with `--supersedes id`
  (the old one moves to the archive). If both are separately true, `--force`.
- "refused: looks like a secret": never keep a key, token, password or `.env` value. Name the variable instead.

## Other commands

- The person corrects you for breaking a rule: `lore violated ID` (find it with `lore list`). If the rule
  only lived in `CLAUDE.md`, move it: `lore add` it with a guard, run `lore violated` on it, and remove the
  `CLAUDE.md` line.
- A rule has ended or no longer matters: `lore retire ID --reason "..."`.
- `lore status` (end conditions, stale anchors and stale `CLAUDE.md` paths), `lore lint` (duplicates,
  overlaps, unused entries, `CLAUDE.md` length), `lore list`, `lore show ID`.

Tell the person in one line what you kept, and where.
