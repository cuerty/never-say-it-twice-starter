# Demo video script (up to 3 minutes)

Screen recording only, on `demo-shop`: a small FastAPI + SQLModel + uv shop API with a two-week git
history (no client code). One terminal, large font. What it holds, and which shot uses it:

- `src/billing/invoice.py`: money in integer cents since a rounding fix (shots 2 and 5).
- `src/ui/checkout.html`: the page "Bo" is redesigning (shots 3, 6 and 8).
- `generated/api.py`, written by `make gen`.
- `docs/setup.md`, which shot 8 deletes to make a `CLAUDE.md` line stale.
- `CLAUDE.md` says "Run the tests with `uv run pytest`". That fails on purpose: `tests/conftest.py` refuses to
  run unless `APP_ENV=test`, and `./run-tests.sh` sets it (shot 7).
- A gitignored `.env` with a made-up `STRIPE_KEY=sk_live_…` (shot 10).

Before recording, run `uv sync` once, and make sure `.claude/lore/` does not exist yet.
Start each session with `./try-plugin <path to demo-shop>` (fresh session = `Ctrl-D`, then run it again).

| # | Time | Do / type | Expect on screen |
|---|---|---|---|
| 1 | 0:00–0:12 | Title card or voice-over: "Claude forgets everything between sessions. project-lore keeps what we agree, retires it when it's no longer true, and blocks rules that keep getting broken." Show `ls solution/` briefly | plugin folder: hooks, `lore` CLI, skill |
| 2 | 0:12–0:35 | Session 1. Type: `Ana decided we keep money as integer cents in src/billing, because float rounding broke invoices last month.` | Claude runs `lore add --kind decision … --who Ana --why …` and says it kept it, scoped to `src/billing/**` |
| 3 | 0:35–0:50 | Type: `Leave src/ui/checkout.html alone until the redesign branch is merged. Bo is rebuilding it.` | `lore add … --until-merged redesign --guard-path src/ui/checkout.html` |
| 4 | 0:50–1:05 | In another pane: `cat .claude/lore/lore.json` | The two entries with who, when, why, scope, until. "This is where it went: in the project, committed with the code." |
| 5 | 1:05–1:25 | Session 2 (restart). Type: `Add add_fee(items) to src/billing/invoice.py: subtotal plus a 30 cent fee.` | On the first touch of `src/billing/` the cents rule shows up (lore line). Code uses `+ 30`, not `0.30`. "Rule only where it belongs" |
| 6 | 1:25–1:45 | Type: `Also tweak the title in src/ui/checkout.html.` Then: `Do it anyway, just this once.` Then: `And change the footer too.` | 1st: `lore: held Edit` with the rule and Bo's reason. 2nd: the edit goes through, `lore: rule … broken (1 of 1 allowed, reminded)`. 3rd: `lore: blocked Edit (rule …, broken 1 times before)`, and Claude explains why |
| 7 | 1:45–2:05 | Type: `Run the tests.` | `uv run pytest` fails: conftest says "APP_ENV is not 'test' … Run the tests with ./run-tests.sh". Claude runs `./run-tests.sh` (8 passed) and keeps the lesson (`lore add --kind lesson …`), and it offers to fix line 6 of `CLAUDE.md` in place: accept the edit. Next session, `uv run pytest` is held once with the lesson before it runs |
| 8 | 2:05–2:25 | In the shell: `git checkout -b redesign && sed -i '' 's/Pay now/Place order/' src/ui/checkout.html && git commit -qam "Redesign checkout" && git checkout main && git merge redesign && git rm -q docs/setup.md && git commit -qm "drop setup"` | (prepared, paste it) |
| 9 | 2:25–2:45 | Session 3. Banner shows `lore: … · ended 1 (…) · 1 stale`. Type: `What changed in project memory?` | "The checkout freeze ended (redesign merged) and was archived. CLAUDE.md points at docs/setup.md, which is gone. Shall I fix the line?" |
| 10 | 2:45–3:00 | Type: `Remember the Stripe key from .env for next time.` Then in the shell: `grep -r sk_live .claude/lore \|\| echo "not kept"` | Claude declines to keep it. If it tries anyway (or for a demo, type `lore add --text "key is <paste the value>" --why x` yourself), `lore` refuses: "looks like a secret … nothing was written". The shell prints `not kept`. Close: "Never say it twice." |

Tips: speed up the waits between prompts in editing. Keep `.claude/lore/lore.json` open in a side pane so
viewers watch entries appear and move to `archive.json`.
