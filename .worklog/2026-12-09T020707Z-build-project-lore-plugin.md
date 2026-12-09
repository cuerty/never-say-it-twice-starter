# Build the project-lore plugin

**Their words:**
[pasted: the full task brief for the "Never say it twice" hackathon entry, about 130 lines]

**What I did:**
- I read README.md, CLAUDE.md, try-plugin and check. I checked the hook input and output shapes against the current Claude Code docs. A helper agent read Proxify's Hooks Playbook, Context Distribution, Writing CLAUDE.md, Secrets & Sandboxing and Make It Yours pages and summarised them for me.
- I wrote a one-page spec (docs/spec.md). Then I built the plugin in solution/: a store in .claude/lore/, one write path with a secret gate, the `lore` CLI, six hooks and a skill. I renamed it project-lore in both manifests and set the owner to cuerty.
- I wrote fixture tests (14, all passing) and an end-to-end scenario script. The first scenario run passed 11 of 13. I fixed the two failures (questions were taken for decisions, and a failure hidden by a pipe was missed) and started a second run.
- I wrote README.md and DEMO.md, and pushed four commits to main. The auto-mode check denied two of my shell commands that used `rm -fr`; I reworked them without it.
- The gstack review skill stopped because all the work is on main. I started a helper agent to do an adversarial review of the diff instead. It is still running.

**Files changed:** solution/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, solution/hooks/hooks.json, solution/lib/core.py, solution/lib/hooks.py, solution/bin/lore, solution/skills/lore/SKILL.md, tests/test_lore.py, tests/scenario.sh, docs/spec.md, README.md, DEMO.md, .gitignore

**Where it stands:** not finished. The second scenario run and the review are still running. After them I will fix what they find, then do extensions and a final report.
