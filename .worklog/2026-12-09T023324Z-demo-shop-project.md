# Create the demo-shop project for the video

**Their words:**
We might want to create a project called demo-shop on @[removed]/demo-shop (make many commits like if it was a repo with history, so we can use it in the demo). Use my fav stack: fastapi, sqlmodel, uv.

**What I did:**
- In the empty demo-shop repo they had made, I built a small FastAPI + SQLModel + uv shop API with 13 backdated commits (16 Nov to 1 Dec). It has products, orders, invoice maths, a checkout page, a generated API client (`make gen`), tests, docs/setup.md and a CLAUDE.md.
- The history sets up each demo shot. There is a float rounding bug fixed by moving to integer cents. The CLAUDE.md test command, `uv run pytest`, fails on purpose, because conftest wants APP_ENV=test and `./run-tests.sh` sets it. A gitignored .env holds a made-up Stripe key.
- I checked it: `uv sync`, then `./run-tests.sh` gives 8 passed and plain `uv run pytest` exits 4 with the hint. `make gen` reproduces the committed client after I fixed a blank-line difference in the generator.
- Copying .env into a scratch clone was blocked by their deny rule; I did not work around it. On a clone without .env, one try-plugin session played shot 7: Claude kept the lesson and tried to fix the CLAUDE.md line in place.
- I rewrote the DEMO.md setup and shot 7 for demo-shop, and pushed it to the plugin repo. demo-shop has no remote, so nothing was pushed there.

**Files changed:** demo-shop (whole project, outside this repo); DEMO.md

**Where it stands:** done. demo-shop is ready to record; there is no `.claude/lore/` in it yet.
