"""project-lore hooks. Usage: python3 hooks.py <event>   (hook JSON on stdin, answer JSON on stdout)

Every hook fails open: any error means no output and exit 0. Only PreToolUse ever blocks, and only
for a guarded rule that has already been broken.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import core  # noqa: E402

MAX_INJECT = 8
DECISION_CUES = re.compile(
    r"(?i)\b(from now on|going forward|always|never|don'?t ever|do not ever|remember|we decided|"
    r"decided|agreed|let'?s (go with|use|keep|stick)|instead of|until|rule|convention|policy|"
    r"i told you|told you|stop (doing|using)|that'?s wrong|not like that|we use|we don'?t)\b")
# Output that says a command failed even though the pipeline exited 0 (e.g. `pytest | tail`).
FAILED_OUTPUT = re.compile(
    r"(?m)^(FAILED\b|FAIL\b|ERROR\b|Traceback \(most recent call last\)|npm ERR!|error(\[\w+\])?:|"
    r"\S*Error: |.*: command not found|make: \*\*\*)")


def statements(prompt):
    """The prompt without its questions: asking who decided something is not a decision."""
    return " ".join(s for s in re.split(r"(?<=[.?!])\s+", prompt) if not s.rstrip().endswith("?"))


def out(obj):
    sys.stdout.write(json.dumps(obj))


def context(event, text, **extra):
    o = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
    o.update(extra)
    return o


# ---------------------------------------------------------------- session scratch

def scratch_path(root, sid):
    return os.path.join(core.state_dir(root), "session-%s.json" % re.sub(r"[^A-Za-z0-9_-]", "", sid or "x")[:80])


def load_scratch(root, sid):
    return core.read_json(scratch_path(root, sid), {"seen": [], "fails": [], "candidates": [], "flags": {}})


def save_scratch(root, sid, s):
    core.ensure_store(root)
    core.safe_write(root, scratch_path(root, sid), s, strict=False)


def store_mtime(root):
    paths = [os.path.join(core.store_dir(root), n) for n in ("lore.json", "archive.json")]
    paths.append(os.path.join(core.state_dir(root), "last-write.json"))  # touched by every lore command
    return max([os.path.getmtime(p) for p in paths if os.path.exists(p)] or [0])


def deliver(root, scratch, entries, header):
    """Format entries not yet shown this session; mark them shown and used."""
    fresh = [e for e in entries if e["id"] not in scratch["seen"]][:MAX_INJECT]
    if not fresh:
        return ""
    for e in fresh:
        scratch["seen"].append(e["id"])
        core.bump(root, e["id"], "used")
    return header + "\n" + "\n".join("- " + core.fmt(e) for e in fresh)


# ---------------------------------------------------------------- events

def session_start(inp, root):
    sid = inp.get("session_id", "")
    entries = core.load(root)
    if not entries and not os.path.isdir(core.store_dir(root)):
        out(context("SessionStart", "Project lore is empty. When the person states a decision, a rule (maybe "
                    "only for some folder, task or until something happens), or a command fails and you find "
                    "what works, keep it with the `lore` command (see the lore skill)."))
        return
    # Old scratch files: sessions over two days old are done.
    try:
        for n in os.listdir(core.state_dir(root)):
            p = os.path.join(core.state_dir(root), n)
            if n.startswith("session-") and time.time() - os.path.getmtime(p) > 2 * 86400:
                os.remove(p)
    except OSError:
        pass

    ended, stale, verify, live = [], [], [], []
    for e in entries:
        try:
            reason = core.condition_met(root, e)
        except Exception:
            reason = ""
        if reason:
            try:
                core.archive(root, e, reason)
                ended.append("[%s] %s (%s)" % (e["id"], e["text"], reason))
            except core.SecretRefused:
                live.append(e)
            continue
        live.append(e)
        for bad in core.stale_anchors(root, e):
            stale.append("[%s] %s" % (e["id"], bad))
        u = e.get("until") or {}
        if u.get("text"):
            verify.append("[%s] ends when: %s" % (e["id"], u["text"]))
        if u.get("merged") and not core.git(root, "rev-parse", "--verify", "--quiet", u["merged"]) and \
                not core.git(root, "rev-parse", "--verify", "--quiet", "origin/" + u["merged"]):
            verify.append("[%s] ends when branch %s is merged; the branch is gone, so it may have been squash- "
                          "or rebase-merged: check `git log`" % (e["id"], u["merged"]))
    try:
        stale += core.stale_instruction_paths(root)
    except Exception:
        pass

    scratch = load_scratch(root, sid)
    glob_entries = [e for e in live if core.is_global(e)]
    scoped = [e for e in live if not core.is_global(e)]
    parts = ["Project lore (.claude/lore/lore.json, kept with the `lore` command). Each item: rule, why, "
             "who said it and when."]
    if glob_entries:
        parts.append("Applies everywhere:\n" + "\n".join("- " + core.fmt(e) for e in glob_entries))
        scratch["seen"] += [e["id"] for e in glob_entries]
    if scoped:
        parts.append("Scoped (delivered automatically when you touch the scope; `lore show ID` for detail): " +
                     "; ".join("%s -> %s" % (e["id"], core.scope_summary(e)) for e in scoped))
    if ended:
        parts.append("Ended since last session (moved to the archive; tell the person): " + "; ".join(ended))
    if stale:
        parts.append("Possibly stale, the code moved (tell the person, then fix the line in place or "
                     "`lore retire`/`lore add --supersedes`):\n" + "\n".join("- " + s for s in stale))
    if verify:
        parts.append("Check whether these have ended; if so, `lore retire ID --reason ...`:\n" +
                     "\n".join("- " + v for v in verify))
    save_scratch(root, sid, scratch)
    summary = "lore: %d global, %d scoped" % (len(glob_entries), len(scoped))
    if ended:
        summary += " · ended %d (%s)" % (len(ended), ", ".join(e.split("]")[0][1:] for e in ended))
    if stale:
        summary += " · %d stale" % len(stale)
    out(context("SessionStart", "\n\n".join(parts), systemMessage=summary))


def user_prompt(inp, root):
    sid, prompt = inp.get("session_id", ""), inp.get("prompt", "") or ""
    scratch = load_scratch(root, sid)
    msg = []
    hits = [e for e in core.load(root) if core.scope_hit(e, prompt=prompt)]
    block = deliver(root, scratch, hits, "Project lore for this task:")
    if block:
        msg.append(block)
    if DECISION_CUES.search(statements(prompt)):
        scratch["flags"]["capture"] = time.time()
        scratch["flags"].pop("asked", None)
        msg.append("lore: this message may state a decision, a rule, an end condition or a correction. If it "
                   "does, keep it with `lore add` (who, why, the narrowest scope, any end condition) before you "
                   "finish; if it corrects a broken rule, run `lore violated ID`. If not, ignore this.")
    save_scratch(root, sid, scratch)
    if msg:
        out(context("UserPromptSubmit", "\n\n".join(msg)))


def target(inp, root):
    ti = inp.get("tool_input") or {}
    tool = inp.get("tool_name", "")
    command = ti.get("command", "") if tool == "Bash" else ""
    rel = core.rel_path(root, ti.get("file_path") or ti.get("notebook_path") or "")
    return tool, rel, command


OWN = re.compile(r"\s*lore\s[^;&|`$()<>\n]*")


def pre_tool(inp, root):
    sid = inp.get("session_id", "")
    tool, rel, command = target(inp, root)
    if OWN.fullmatch(command):
        return
    entries = core.load(root)
    if not entries:
        return
    scratch = load_scratch(root, sid)
    c = core.counters(root)
    for e in entries:
        if not core.guard_hit(e, tool, rel, command, root):
            continue
        n = c.get(e["id"], {}).get("violations", 0)
        limit = e["guard"].get("block_after", 1)
        if n < limit and e["id"] not in scratch["seen"]:
            # Not shown yet this session: show it first, count nothing.
            scratch["seen"].append(e["id"])
            save_scratch(root, sid, scratch)
            out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                        "permissionDecisionReason": "Held: this action breaks project rule %s\n"
                                        "Do it another way. Only if the person explicitly wants it anyway, run it "
                                        "again: that counts as a break, and later breaks are blocked." % core.fmt(e)},
                 "systemMessage": "lore: held %s (rule %s)" % (tool, e["id"])})
            return
        if n >= limit:
            reason = ("Blocked by project rule [%s]: %s%s (%s, %s). It has been broken %d time(s) before, so "
                      "it is now enforced. Do it another way. If the person says it no longer applies: "
                      "lore retire %s --reason '...'." % (e["id"], e["text"],
                                                          " Why: " + e["why"] if e.get("why") else "",
                                                          e.get("who", "?"), e.get("when", "")[:10], n, e["id"]))
            save_scratch(root, sid, scratch)
            out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                        "permissionDecisionReason": reason},
                 "systemMessage": "lore: blocked %s (rule %s, broken %d times before)" % (tool, e["id"], n)})
            return
        core.bump(root, e["id"], "violations")
        out(context("PreToolUse", "This action broke project rule %s. It was allowed and counted (break %d of "
                    "%d allowed); the next one will be blocked." % (core.fmt(e), n + 1, limit),
                    systemMessage="lore: rule %s broken (%d of %d allowed, reminded)" % (e["id"], n + 1, limit)))
        return
    hits = [e for e in entries if not core.is_global(e) and core.scope_hit(e, rel, command, root=root)]
    block = deliver(root, scratch, hits, "Project lore for %s:" % (rel or "this command"))
    save_scratch(root, sid, scratch)
    if not block:
        return
    if tool == "Read" or (tool == "Bash" and not core.writes(command) and
                          not any(core.cmd_matches((e.get("scope") or {}).get("commands", []), command)
                                  for e in hits)):
        out(context("PreToolUse", block))
        return
    # Context from PreToolUse arrives with the tool result, i.e. after the action. To put the rule
    # before the first action in its scope, hold that action once; the retry goes through.
    out({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                "permissionDecisionReason": block + "\n(Held once so you see this first. "
                                "If the action already follows it, run it again unchanged; if not, adjust it.)"},
         "systemMessage": "lore: showed %s before %s" % (", ".join(e["id"] for e in hits[:3]), tool)})


def tool_failed(inp, root):
    if inp.get("tool_name") != "Bash" or inp.get("is_interrupt"):
        return
    sid = inp.get("session_id", "")
    command = (inp.get("tool_input") or {}).get("command", "")
    if not command or OWN.fullmatch(command):
        return
    first = (inp.get("error") or "").splitlines()[:1]
    m = re.match(r"Exit code (\d+)", first[0]) if first else None
    scratch = load_scratch(root, sid)
    # Only the command and its exit code: never the output.
    shape = core.command_shape(command, core.env_values(root))
    scratch["fails"] = (scratch["fails"] + [{"cmd": shape, "code": int(m.group(1)) if m else None}])[-5:]
    hits = [e for e in core.load(root) if e.get("kind") == "lesson" and core.scope_hit(e, command=command, root=root)]
    block = deliver(root, scratch, hits, "Project lore about this failure:")
    save_scratch(root, sid, scratch)
    if block:
        out(context("PostToolUseFailure", block))


EXPLORE = {"ls", "cat", "head", "tail", "grep", "rg", "find", "echo", "pwd", "cd", "which", "type", "wc",
           "less", "file", "stat", "env", "printenv", "true", "false", "lore"}


def _words(cmd):
    return [w for w in re.split(r"\s+", cmd.strip()) if w and "=" not in w and w not in ("sudo", "env")]


def worked_instead(failed, cmd):
    """A later successful command that plausibly replaced the failed one (Claude judges at Stop)."""
    w = _words(cmd)
    if not w or w == _words(failed):
        return False
    if not w or w[0].split("/")[-1] in EXPLORE or (w[0] == "git" and w[1:2] in (["status"], ["log"], ["diff"])):
        return False
    return _words(failed)[:2] != w[:2]


def tool_ok(inp, root):
    if inp.get("tool_name") != "Bash":
        return
    sid = inp.get("session_id", "")
    command = (inp.get("tool_input") or {}).get("command", "")
    if not command or OWN.fullmatch(command):
        return
    scratch = load_scratch(root, sid)
    resp = inp.get("tool_response")
    output = json.dumps(resp) if not isinstance(resp, str) else resp
    shape = core.command_shape(command, core.env_values(root))
    if FAILED_OUTPUT.search(output.replace("\\n", "\n")):
        scratch["fails"] = (scratch["fails"] + [{"cmd": shape, "code": "0, output shows a failure"}])[-5:]
        save_scratch(root, sid, scratch)
        return
    if not scratch["fails"]:
        return
    for f in reversed(scratch["fails"]):
        if worked_instead(f["cmd"], shape):
            scratch["fails"].remove(f)
            scratch["candidates"] = (scratch["candidates"] + [
                {"failed": f["cmd"], "code": f["code"], "worked": shape}])[-3:]
            save_scratch(root, sid, scratch)
            return


def stop(inp, root):
    if inp.get("stop_hook_active"):
        return
    sid = inp.get("session_id", "")
    scratch = load_scratch(root, sid)
    asks = []
    for cand in scratch["candidates"]:
        if not cand.get("asked"):
            cand["asked"] = True
            asks.append("A command failed and a later one worked: `%s` (exit %s), then `%s`. If that shows how "
                        "this project really works (not a typo), keep the lesson now, without asking first (the "
                        "person can retire it), so the next session gets it before trying again: lore add --kind lesson --command '<regex for the failing command>' "
                        "--text '<do this instead>' --why '<what failed>'. Add --guard-command too if the failing "
                        "form should be blocked after one more try." % (cand["failed"], cand["code"], cand["worked"]))
    flag = scratch["flags"].get("capture")
    if flag and not scratch["flags"].get("asked") and store_mtime(root) < flag:
        scratch["flags"]["asked"] = True
        asks.append("The person's last message looked like a decision, rule, end condition or correction, and "
                    "nothing was kept. If it was one, keep it now with `lore add` (or `lore violated ID`). If it "
                    "was not, reply in one line that there is nothing to keep.")
    if asks:
        save_scratch(root, sid, scratch)
        out({"decision": "block", "reason": "lore: before you stop:\n- " + "\n- ".join(asks)})


HANDLERS = {"session-start": session_start, "prompt": user_prompt, "pre-tool": pre_tool,
            "tool-failed": tool_failed, "tool-ok": tool_ok, "stop": stop}


def main():
    try:
        inp = json.load(sys.stdin)
        root = core.project_root(inp.get("cwd"))
        with core.lock(root):
            HANDLERS[sys.argv[1]](inp, root)
    except Exception as err:  # fail open
        if os.environ.get("LORE_DEBUG"):
            raise
        sys.stderr.write("lore hook skipped: %s\n" % type(err).__name__)
    sys.exit(0)


if __name__ == "__main__":
    main()
