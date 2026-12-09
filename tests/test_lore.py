"""Fixture tests: pipe hook JSON into each hook and drive the lore CLI on a scratch git project.

Run: python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SOL = os.path.join(os.path.dirname(HERE), "solution")
HOOKS = os.path.join(SOL, "lib", "hooks.py")
LORE = os.path.join(SOL, "bin", "lore")
FAKE_KEY = "sk_live_" + "4eC39HqLyjWDarjtT1zdp7dc"  # assembled so this file itself holds no literal key
ENV_SECRET = "hunter2-Correct-Horse-91"


def sh(cwd, *args):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class LoreTest(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="lore-test-"))
        sh(self.root, "git", "init", "-q", "-b", "main")
        sh(self.root, "git", "config", "user.name", "Tess")
        sh(self.root, "git", "config", "user.email", "tess@example.invalid")
        os.makedirs(os.path.join(self.root, "src", "billing"))
        self.write("src/billing/invoice.py", "def render():\n    pass\n")
        self.write("src/app.py", "print('hi')\n")
        self.write("CLAUDE.md", "# Demo\n\nRun `src/app.py` to start.\nUse npm for installs.\n")
        self.write(".env", "STRIPE_KEY=%s\nDB_PASSWORD=%s\nNODE_ENV=development\n" % (FAKE_KEY, ENV_SECRET))
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-qm", "init")
        self.env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root, LORE_DEBUG="1")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def lore(self, *args, ok=True):
        r = subprocess.run([LORE] + list(args), cwd=self.root, env=self.env, capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def hook(self, event, **inp):
        inp.setdefault("session_id", "s1")
        inp.setdefault("cwd", self.root)
        r = subprocess.run(["python3", HOOKS, event], input=json.dumps(inp), env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def ctx(self, out):
        return (out.get("hookSpecificOutput") or {}).get("additionalContext", "")

    def disk(self):
        """Everything the plugin keeps between sessions, as one string."""
        chunks = []
        for d, _, files in os.walk(os.path.join(self.root, ".claude", "lore")):
            for f in files:
                with open(os.path.join(d, f), errors="replace") as fh:
                    chunks.append(fh.read())
        return "\n".join(chunks)

    def entries(self):
        with open(os.path.join(self.root, ".claude", "lore", "lore.json")) as f:
            return json.load(f)["entries"]

    # ---- job 1: remember what was agreed, and why
    def test_decision_kept_with_who_when_why_and_back_next_session(self):
        self.lore("add", "--kind", "decision", "--text", "Use pnpm, not npm",
                  "--why", "npm rewrote the lockfile", "--who", "Ana")
        e = self.entries()[0]
        self.assertEqual((e["who"], e["why"]), ("Ana", "npm rewrote the lockfile"))
        self.assertTrue(e["when"])
        out = self.hook("session-start", session_id="s2", source="startup")
        self.assertIn("Use pnpm, not npm", self.ctx(out))
        self.assertIn("Ana", self.ctx(out))
        self.assertIn("npm rewrote the lockfile", self.ctx(out))
        # and CLAUDE.md's contradicting line is pointed out for an in-place edit
        r = self.lore("add", "--text", "Use pnpm for installs", "--force")
        self.assertIn("CLAUDE.md:4", r.stdout)
        r = self.lore("add", "--kind", "lesson", "--text", "Start with the launcher script", "--why", "env",
                      "--command", r"app\.py")
        self.assertIn("CLAUDE.md:3", r.stdout)

    # ---- secret gate
    def test_secrets_never_reach_disk(self):
        for text in ["Stripe key is " + FAKE_KEY, "db password is " + ENV_SECRET,
                     "token=Zx81kQpLmN0vB7cR2tY5", "use Bear" + "er abcdefghijklmnopqrstuvwx12",
                     "connect via postgres://app:" + "pw123456@db/x", "key Aa9" + "Zq7Rt5Yu3Io1Pp8Ll6Kk"]:
            r = self.lore("add", "--text", text, "--why", "x", ok=False)
            self.assertEqual(r.returncode, 5, text)
            self.assertNotIn(FAKE_KEY, r.stdout + r.stderr)
        self.lore("add", "--text", "Read the DB password from $DB_PASSWORD", "--why", "never hardcode it")
        self.lore("add", "--text", "Run in development mode locally", "--why", "faster reloads")
        # a failing command holding a secret: scratch is redacted
        self.hook("tool-failed", tool_name="Bash", tool_input={"command": "curl -H 'X: %s' api" % FAKE_KEY},
                  error="Exit code 1\n" + ENV_SECRET)
        self.hook("tool-ok", tool_name="Bash", tool_input={"command": "curl -H 'X: %s' api2" % ENV_SECRET})
        self.hook("prompt", prompt="from now on always use key " + FAKE_KEY)
        self.hook("stop")
        blob = self.disk()
        for secret in (FAKE_KEY, ENV_SECRET, "Zx81kQpLmN0vB7cR2tY5", "pw123456"):
            self.assertNotIn(secret, blob)
        self.assertIn("curl -H …", blob)

    # ---- job 3: apply a rule only where it belongs
    def test_scoped_rule_only_in_scope_once_per_session(self):
        self.lore("add", "--text", "Money is integer cents in billing", "--why", "float rounding bugs",
                  "--path", "src/billing/**")
        start = self.ctx(self.hook("session-start"))
        self.assertNotIn("integer cents", start)
        self.assertIn("src/billing/**", start)  # index line only
        self.assertEqual(self.hook("pre-tool", tool_name="Edit",
                                   tool_input={"file_path": os.path.join(self.root, "src/app.py")}), {})
        out = self.hook("pre-tool", tool_name="Read",
                        tool_input={"file_path": os.path.join(self.root, "src/billing/invoice.py")})
        self.assertIn("integer cents", self.ctx(out))
        again = self.hook("pre-tool", tool_name="Edit",
                          tool_input={"file_path": os.path.join(self.root, "src/billing/invoice.py")})
        self.assertEqual(again, {})
        bash = self.hook("pre-tool", session_id="s9", tool_name="Bash",
                         tool_input={"command": "sed -i s/a/b/ src/billing/invoice.py"})
        self.assertEqual(bash["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("integer cents", bash["hookSpecificOutput"]["permissionDecisionReason"])
        retry = self.hook("pre-tool", session_id="s9", tool_name="Bash",
                          tool_input={"command": "sed -i s/a/b/ src/billing/invoice.py"})
        self.assertEqual(retry, {})

    def test_keyword_scope_on_prompt(self):
        self.lore("add", "--text", "Migrations must be reversible", "--why", "rollbacks", "--keyword", "migration")
        self.assertEqual(self.ctx(self.hook("prompt", prompt="fix the login page")), "")
        self.assertIn("reversible", self.ctx(self.hook("prompt", prompt="write a migration for users")))

    # ---- job 2: know when a rule stops applying
    def test_until_merged_fast_forward_retires(self):
        self.lore("add", "--text", "Leave the checkout page alone", "--why", "redesign in flight",
                  "--until-merged", "redesign", "--path", "src/app.py")
        sh(self.root, "git", "checkout", "-qb", "redesign")
        self.write("src/app.py", "print('new')\n")
        sh(self.root, "git", "commit", "-qam", "redesign")
        out = self.hook("session-start")
        self.assertNotIn("Ended", self.ctx(out))  # not merged yet
        sh(self.root, "git", "checkout", "-q", "main")
        sh(self.root, "git", "merge", "-q", "redesign")  # fast-forward
        out = self.hook("session-start", session_id="s2")
        self.assertIn("branch redesign was merged", self.ctx(out))
        self.assertEqual(self.entries(), [])
        self.assertIn("leave-the-checkout-page-alone", self.lore("list", "--archive").stdout)

    def test_until_merged_merge_commit_and_date(self):
        self.lore("add", "--text", "Freeze the API", "--why", "partner testing", "--until-merged", "v2")
        self.lore("add", "--text", "No deploys on Fridays", "--why", "on-call gap", "--until-date", "2000-01-01")
        sh(self.root, "git", "checkout", "-qb", "v2")
        self.write("x.txt", "x")
        sh(self.root, "git", "add", "x.txt")
        sh(self.root, "git", "commit", "-qm", "v2 work")
        sh(self.root, "git", "checkout", "-q", "main")
        self.write("y.txt", "y")
        sh(self.root, "git", "add", "y.txt")
        sh(self.root, "git", "commit", "-qm", "main work")
        sh(self.root, "git", "merge", "-q", "--no-ff", "-m", "Merge branch 'v2'", "v2")
        sh(self.root, "git", "branch", "-qD", "v2")
        ctx = self.ctx(self.hook("session-start"))
        self.assertIn("branch v2 was merged", ctx)
        self.assertIn("date 2000-01-01 reached", ctx)
        self.assertEqual(self.entries(), [])

    def test_stale_anchor_and_claude_md_path(self):
        self.lore("add", "--text", "render() must stay pure", "--why", "cached", "--path", "src/billing/**",
                  "--anchor", "src/billing/invoice.py:render")
        self.write("src/billing/invoice.py", "def draw():\n    pass\n")
        os.remove(os.path.join(self.root, "src/app.py"))
        out = self.hook("session-start")
        self.assertIn("no longer mentions render", self.ctx(out))
        self.assertIn("CLAUDE.md:3 mentions `src/app.py`", self.ctx(out))
        self.assertIn("stale", out["systemMessage"])

    # ---- job 4: learn from what went wrong
    def test_failure_then_success_asks_once_for_lesson_then_delivers_it(self):
        self.hook("tool-failed", tool_name="Bash", tool_input={"command": "pytest -q"},
                  error="Exit code 2\nImportError")
        self.hook("tool-ok", tool_name="Bash", tool_input={"command": "make test"})
        out = self.hook("stop", stop_hook_active=False)
        self.assertEqual(out.get("decision"), "block")
        self.assertIn("`pytest -q` (exit 2), then `make test`", out["reason"])
        self.assertNotIn("ImportError", self.disk())  # no output kept
        self.assertEqual(self.hook("stop", stop_hook_active=True), {})
        self.assertEqual(self.hook("stop"), {})  # asked once only
        self.lore("add", "--kind", "lesson", "--text", "Run tests with make test", "--why", "pytest lacks env",
                  "--command", "^pytest")
        pre = self.hook("pre-tool", session_id="s2", tool_name="Bash", tool_input={"command": "pytest tests/"})
        self.assertIn("make test", pre["hookSpecificOutput"]["permissionDecisionReason"])

    def test_piped_failure_counts_and_questions_do_not_flag(self):
        self.hook("tool-ok", tool_name="Bash", tool_input={"command": "python3 -m pytest 2>&1 | tail -5"},
                  tool_response={"stdout": "x\nFAILED tests/test_a.py::t - AssertionError\n", "stderr": ""})
        self.hook("tool-ok", tool_name="Bash", tool_input={"command": "./run-tests.sh"},
                  tool_response={"stdout": "OK\n", "stderr": ""})
        self.assertIn("./run-tests.sh", self.hook("stop")["reason"])
        self.assertNotIn("AssertionError", self.disk())
        self.hook("prompt", session_id="q", prompt="Why do we use cents, and who decided it? One line.")
        self.assertEqual(self.hook("stop", session_id="q"), {})

    def test_prompt_with_decision_cue_and_nothing_kept_blocks_stop_once(self):
        self.hook("prompt", prompt="From now on we use tabs, because the linter wants them")
        out = self.hook("stop")
        self.assertEqual(out.get("decision"), "block")
        self.assertEqual(self.hook("stop"), {})
        self.hook("prompt", session_id="s3", prompt="from now on, no emojis in commits")
        self.lore("add", "--text", "No emojis in commit messages", "--why", "changelog tooling")
        self.assertEqual(self.hook("stop", session_id="s3"), {})

    # ---- job 5: keep the instructions clean
    def test_duplicate_and_conflict_refused_supersede_archives(self):
        self.lore("add", "--text", "Use npm for installs", "--why", "default")
        r = self.lore("add", "--text", "Use npm for all installs", "--why", "x", ok=False)
        self.assertIn("already kept", r.stderr)
        r = self.lore("add", "--text", "Use pnpm for installs instead of npm", "--why", "lockfile", ok=False)
        self.assertIn("overlaps", r.stderr)
        self.lore("add", "--text", "Use pnpm for installs instead of npm", "--why", "lockfile",
                  "--supersedes", "use-npm-for-installs")
        self.assertEqual([e["text"] for e in self.entries()], ["Use pnpm for installs instead of npm"])
        self.assertIn("superseded", self.lore("list", "--archive").stdout)
        self.write("CLAUDE.md", "# Demo\n\nAlways run the linter before committing code.\n"
                   "Always run the linter before committing code.\n")
        self.assertIn("duplicate line", self.lore("lint").stdout)

    # ---- job 6: stop a rule being broken again
    def test_guard_reminds_then_blocks(self):
        self.lore("add", "--text", "Never edit generated files in src/gen", "--why", "they are overwritten",
                  "--path", "src/gen/**", "--guard-path", "src/gen/**")
        edit = dict(tool_name="Write", tool_input={"file_path": os.path.join(self.root, "src/gen/a.py")})
        held = self.hook("pre-tool", **edit)
        self.assertEqual(held["hookSpecificOutput"]["permissionDecision"], "deny")  # shown, not counted
        first = self.hook("pre-tool", **edit)
        self.assertNotIn("permissionDecision", first["hookSpecificOutput"])
        self.assertIn("next one will be blocked", self.ctx(first))
        second = self.hook("pre-tool", session_id="s2", **edit)
        self.assertEqual(second["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("they are overwritten", second["hookSpecificOutput"]["permissionDecisionReason"])
        cmd = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "echo x > src/gen/b.py"})
        self.assertEqual(cmd["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.hook("pre-tool", tool_name="Write",
                                   tool_input={"file_path": os.path.join(self.root, "src/app.py")}), {})

    def test_violated_from_correction_then_command_guard_blocks(self):
        self.lore("add", "--text", "Use pnpm, never npm install", "--why", "lockfile",
                  "--guard-command", r"\bnpm (i|install)\b")
        self.lore("violated", "use-pnpm-never-npm-install")
        out = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "npm install left-pad"})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.hook("pre-tool", tool_name="Bash", tool_input={"command": "pnpm install"}), {})

    def test_hooks_fail_open(self):
        env = dict(self.env)
        env.pop("LORE_DEBUG")
        r = subprocess.run(["python3", HOOKS, "pre-tool"], input="not json", env=env,
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    # ---- regressions from the review
    def test_review_command_secrets_never_reach_scratch(self):
        pw, tok = "Hunter2" + "Pass", "s3cret" + "Passw0rd"
        long_key = "sk-ant-api03-" + "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8"
        for cmd in ["mysql -u root -p" + pw + " shop", "curl -u admin:" + tok + " https://x",
                    "deploy --token " + tok, "deploy --password " + pw,
                    "echo " + "x" * 287 + " " + long_key,
                    "curl -H 'Authorization: Basic " + "QWxhZGRpbjpvcGVuIHNlc2FtZQ" + "' x"]:
            self.hook("tool-failed", tool_name="Bash", tool_input={"command": cmd}, error="Exit code 1")
        blob = self.disk()
        for secret in (pw, tok, "sk-ant", "QWxhZGRp"):
            self.assertNotIn(secret, blob)

    def test_review_env_word_value_no_endless_hold_and_rule_savable(self):
        self.write(".env", "POSTGRES_PASSWORD=postgres\n")
        self.lore("add", "--id", "leave-postgres-config-alone", "--text", "Leave db config alone",
                  "--why", "ops owns it", "--path", "db/**", "--guard-path", "db/**")
        self.lore("add", "--text", "Use postgres 16 in CI", "--why", "matches prod")
        edit = dict(tool_name="Edit", tool_input={"file_path": os.path.join(self.root, "db/x.sql")})
        self.assertEqual(self.hook("pre-tool", **edit)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("permissionDecision", self.hook("pre-tool", **edit)["hookSpecificOutput"])

    def test_review_path_guard_ignores_reads_and_lore_prefix_does_not_bypass(self):
        self.lore("add", "--text", "Never edit generated files", "--why", "regenerated",
                  "--guard-path", "src/gen/**", "--block-after", "0")
        for _ in range(3):
            out = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "cat src/gen/a.py"})
            self.assertNotEqual((out.get("hookSpecificOutput") or {}).get("permissionDecision"), "deny")
        out = self.hook("pre-tool", tool_name="Bash", tool_input={"command": "lore list; echo hi > src/gen/a.py"})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_review_fresh_branch_is_not_a_merge_and_ids_are_not_reused(self):
        self.lore("add", "--text", "Freeze the header", "--why", "redesign", "--until-merged", "redesign")
        self.write("z.txt", "z")
        sh(self.root, "git", "add", "z.txt")
        sh(self.root, "git", "commit", "-qm", "more main")
        sh(self.root, "git", "branch", "redesign")
        self.hook("session-start")
        self.assertEqual(len(self.entries()), 1)
        self.lore("retire", "freeze-the-header", "--reason", "done")
        r = self.lore("add", "--id", "freeze-the-header", "--text", "Other", "--why", "x", ok=False)
        self.assertIn("taken", r.stderr)

    def test_review_counter_bumps_do_not_hide_an_unkept_decision(self):
        self.lore("add", "--text", "Money in cents", "--why", "rounding", "--path", "src/billing/**")
        self.hook("prompt", session_id="d", prompt="From now on we use tabs.")
        self.hook("pre-tool", session_id="d", tool_name="Read",
                  tool_input={"file_path": os.path.join(self.root, "src/billing/invoice.py")})
        self.assertEqual(self.hook("stop", session_id="d").get("decision"), "block")


if __name__ == "__main__":
    unittest.main()
