# Fix the code review findings

**Their words:**
(no new message from them since the last entry)

**What I did:**
- The helper agent I started for an adversarial review reported 13 findings. It told me it proved most of them with throwaway scripts. The worst one: failing shell commands were kept in session scratch with passwords in clear (for example `mysql -p…`, or a key cut off at character 300).
- I fixed all of them:
  - Scratch now keeps only a masked command shape.
  - There are more secret patterns, and `.env` files are searched deeper.
  - Ids are never redacted, and plain-word `.env` values are not compared, so a rule can't get stuck in an endless hold.
  - A path guard counts a Bash command only when it writes.
  - Only a single `lore` command skips the hooks.
  - Fast-forward merge detection is stricter.
  - Archive moves are atomic, archived ids can't be reused, and breaks are counted only when allowed.
  - The Stop check uses deliberate writes only, there is a lock, and git calls are safe.
- I added 5 regression tests. All 19 pass on Python 3.15 and on the system Python 3.9. The plugin validates.
- I updated README, DEMO and the spec, and pushed to main. A third end-to-end scenario run is going.

**Files changed:** solution/lib/core.py, solution/lib/hooks.py, solution/bin/lore, tests/test_lore.py, README.md, DEMO.md, docs/spec.md

**Where it stands:** not finished. I am waiting for the third scenario run, then I will write the final report.
