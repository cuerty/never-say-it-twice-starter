"""project-lore core: the store, the one write path, the secret gate, scope matching, end conditions.

Python 3 standard library only. Every file this plugin writes goes through safe_write().
"""
import datetime
import glob
import json
import math
import os
import re
import subprocess
import tempfile

STORE_DIR = os.path.join(".claude", "lore")
MAX_ACTIVE = 60
MAX_FIELD = 300

# ---------------------------------------------------------------- paths


def project_root(cwd=None):
    """CLAUDE_PROJECT_DIR, else the nearest folder up with a store, else the git top level, else cwd."""
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env and os.path.isdir(env):
        return os.path.realpath(env)
    cwd = os.path.realpath(cwd or os.getcwd())
    d = cwd
    while True:
        if os.path.isdir(os.path.join(d, STORE_DIR)):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    top = git(cwd, "rev-parse", "--show-toplevel")
    return top or cwd


def store_dir(root):
    return os.path.join(root, STORE_DIR)


def state_dir(root):
    return os.path.join(store_dir(root), ".state")


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def today():
    return datetime.date.today().isoformat()


def git(root, *args):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=3)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


# ---------------------------------------------------------------- secret gate

SECRET_PATTERNS = [
    ("api key", r"sk-(?:ant-)?[A-Za-z0-9_-]{20,}"),
    ("github token", r"(?:ghp|gho|ghs|ghu|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"),
    ("npm token", r"npm_[A-Za-z0-9]{20,}"),
    ("gitlab token", r"glpat-[A-Za-z0-9_-]{16,}"),
    ("aws key", r"(?:AKIA|ASIA)[0-9A-Z]{16}"),
    ("slack token", r"xox[abprs]-[A-Za-z0-9-]{10,}"),
    ("stripe key", r"(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{10,}"),
    ("google key", r"AIza[0-9A-Za-z_-]{30,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("jwt", r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"),
    ("url with password", r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),
    ("bearer token", r"[Bb]earer\s+[A-Za-z0-9._~+/=-]{16,}"),
    # NAME_TOKEN=value, password: value ... ($VAR and <placeholder> references are fine)
    ("assigned secret", r"(?i)[A-Za-z0-9_.-]*(?:secret|token|passw(?:or)?d|pwd|api[_-]?key|access[_-]?key|private[_-]?key|credential)[A-Za-z0-9_.-]*['\"]?\s*[:=]\s*['\"]?[^\s'\"$<{][^\s'\"]{5,}"),
]
_SECRET_RES = [(name, re.compile(p)) for name, p in SECRET_PATTERNS]
_TOKEN_RE = re.compile(r"[A-Za-z0-9_+/=-]{20,}")
_SECRETISH_KEY = re.compile(r"(?i)key|secret|token|pass|pwd|auth|cred|private")


def _entropy(s):
    counts = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    return -sum(c / len(s) * math.log2(c / len(s)) for c in counts.values())


def _high_entropy(tok):
    # Mixed case and digits and dense: looks generated, not like a word, path or hex hash.
    return (any(c.isupper() for c in tok) and any(c.islower() for c in tok)
            and any(c.isdigit() for c in tok) and _entropy(tok) >= 4.0)


def env_values(root):
    """Literal values from the project's .env* files: read to compare, never stored or returned outside."""
    vals = set()
    files = glob.glob(os.path.join(root, ".env*")) + glob.glob(os.path.join(root, "*", ".env*"))
    for path in files:
        if not os.path.isfile(path) or re.search(r"\.(example|sample|template)$", path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*[=:]\s*(.*)$", line)
            if not m:
                continue
            key, v = m.group(1), m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            elif " #" in v:
                v = v.split(" #", 1)[0].strip()
            if len(v) < 4:
                continue
            harmless = re.fullmatch(r"[a-z]+|\d{1,7}|true|false|null|none", v, re.I)
            if harmless and not (_SECRETISH_KEY.search(key) and len(v) >= 6):
                continue
            vals.add(v)
    return vals


def find_secrets(text, envvals):
    """Return the kinds of secret found in text (never the values)."""
    found = []
    for name, rx in _SECRET_RES:
        if rx.search(text):
            found.append(name)
    for v in envvals:
        if v in text:
            found.append(".env value")
            break
    for tok in _TOKEN_RE.findall(text):
        if _high_entropy(tok):
            found.append("high-entropy string")
            break
    return found


def redact(text, envvals):
    for v in sorted(envvals, key=len, reverse=True):
        text = text.replace(v, "[redacted]")
    for _, rx in _SECRET_RES:
        text = rx.sub("[redacted]", text)
    return _TOKEN_RE.sub(lambda m: "[redacted]" if _high_entropy(m.group(0)) else m.group(0), text)


class SecretRefused(Exception):
    pass


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _redact_obj(obj, envvals):
    if isinstance(obj, str):
        return redact(obj, envvals)
    if isinstance(obj, dict):
        return {redact(str(k), envvals): _redact_obj(v, envvals) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_obj(v, envvals) for v in obj]
    return obj


def safe_write(root, path, obj, strict):
    """The only way this plugin writes a file.

    strict=True (the store): refuse the whole write if anything looks like a secret.
    strict=False (scratch, counters): redact, then re-check, and drop the write if anything is left.
    """
    envvals = env_values(root)
    if not strict:
        obj = _redact_obj(obj, envvals)
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    found = set()
    for s in _strings(obj):
        found.update(find_secrets(s, envvals))
    found.update(find_secrets(text, envvals))
    if found:
        if strict:
            raise SecretRefused(", ".join(sorted(found)))
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return True


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


# ---------------------------------------------------------------- store


def ensure_store(root):
    d = store_dir(root)
    os.makedirs(os.path.join(d, ".state"), exist_ok=True)
    gi = os.path.join(d, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w") as f:
            f.write("# session scratch and counters stay on this machine\n.state/\n")


def load(root, name="lore"):
    return read_json(os.path.join(store_dir(root), name + ".json"), {"entries": []}).get("entries", [])


def save(root, entries, name="lore"):
    ensure_store(root)
    safe_write(root, os.path.join(store_dir(root), name + ".json"), {"entries": entries}, strict=True)


def archive(root, entry, reason):
    """Move an entry out of the store into the archive (never loaded)."""
    entries = [e for e in load(root) if e["id"] != entry["id"]]
    arch = load(root, "archive")
    entry = dict(entry, status="retired", retired=now(), retired_why=reason)
    arch.append(entry)
    save(root, arch, "archive")
    save(root, entries)


def counters(root):
    return read_json(os.path.join(state_dir(root), "counters.json"), {})


def save_counters(root, c):
    ensure_store(root)
    safe_write(root, os.path.join(state_dir(root), "counters.json"), c, strict=False)


def bump(root, eid, field):
    c = counters(root)
    rec = c.setdefault(eid, {})
    if field == "used":
        rec["last_used"] = now()
        rec["fired"] = rec.get("fired", 0) + 1
    else:
        rec[field] = rec.get(field, 0) + 1
    save_counters(root, c)
    return rec


# ---------------------------------------------------------------- similarity

STOP = set("the a an and or of to in on for with is are be it this that use do not don't never always "
           "when we our you your from by as at all file files code should must".split())


def words(text):
    return {w for w in re.findall(r"[a-z0-9_]+", text.lower()) if len(w) > 2 and w not in STOP}


def similarity(a, b):
    wa, wb = words(a), words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


# ---------------------------------------------------------------- scope matching


def glob_re(pattern):
    p = pattern.strip()
    if p.startswith("./"):
        p = p[2:]
    if p.endswith("/"):
        p += "**"
    if "/" not in p.rstrip("/"):
        p = "**/" + p
    if not re.search(r"[*?\[]", p):
        p += "{,/**}"  # a plain path matches itself and everything under it
    out, i = "", 0
    while i < len(p):
        if p.startswith("{,/**}", i):
            out += "(?:/.*)?"
            i += 6
        elif p.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif p.startswith("**", i):
            out += ".*"
            i += 2
        elif p[i] == "*":
            out += "[^/]*"
            i += 1
        elif p[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(p[i])
            i += 1
    return re.compile(out + r"\Z")


def path_matches(globs, rel):
    return bool(rel) and any(glob_re(g).match(rel) for g in globs if g)


def cmd_matches(regexes, command):
    for rx in regexes:
        try:
            if rx and re.search(rx, command):
                return True
        except re.error:
            continue
    return False


def rel_path(root, path):
    if not path:
        return ""
    ap = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    rel = os.path.relpath(ap, root)
    return "" if rel.startswith("..") else rel


def command_paths(root, command):
    """Path-looking words in a shell command, relative to the project."""
    out = []
    for tok in re.split(r"[\s;|&<>()'\"=]+", command):
        if tok and ("/" in tok or "." in tok) and not tok.startswith("-"):
            r = rel_path(root, tok)
            if r:
                out.append(r)
    return out


def is_global(e):
    s = e.get("scope") or {}
    return not (s.get("paths") or s.get("commands") or s.get("keywords"))


def scope_hit(e, rel=None, command=None, prompt=None, root=None):
    s = e.get("scope") or {}
    if rel and path_matches(s.get("paths", []), rel):
        return True
    if command:
        if cmd_matches(s.get("commands", []), command):
            return True
        if s.get("paths") and root and any(path_matches(s["paths"], p) for p in command_paths(root, command)):
            return True
    if prompt:
        low = prompt.lower()
        return any(re.search(r"\b" + re.escape(k.lower()) + r"\b", low) for k in s.get("keywords", []) if k)
    return False


def guard_hit(e, tool, rel, command, root):
    g = e.get("guard") or {}
    if not g or tool not in g.get("tools", []):
        return False
    if tool == "Bash" and command:
        if g.get("command") and cmd_matches([g["command"]], command):
            return True
        return bool(g.get("paths")) and any(path_matches(g["paths"], p) for p in command_paths(root, command))
    return bool(g.get("paths")) and path_matches(g["paths"], rel)


# ---------------------------------------------------------------- end conditions and staleness


def base_branch(root):
    head = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    cands = [head] if head else []
    cands += ["main", "master", "origin/main", "origin/master"]
    for c in cands:
        if git(root, "rev-parse", "--verify", "--quiet", c + "^{commit}"):
            return c
    return ""


def _is_ancestor(root, a, b):
    return subprocess.run(["git", "-C", root, "merge-base", "--is-ancestor", a, b],
                          capture_output=True).returncode == 0


def branch_merged(root, branch, base_at_add=""):
    """True when `branch` has landed in the base branch (merge commit, or fast-forward since the rule was made)."""
    base = base_branch(root)
    if not base or branch in (base, base.split("/")[-1]):
        return False
    subjects = git(root, "log", base, "--merges", "--format=%s", "-n", "500")
    for s in subjects.splitlines():
        if re.search(r"Merge (?:branch|remote-tracking branch) '(?:origin/)?%s'" % re.escape(branch), s) or \
           re.search(r"Merge pull request #\d+ from [^/\s]+/%s$" % re.escape(branch), s):
            return True
    if not base_at_add:
        return False
    for ref in (branch, "origin/" + branch):
        tip = git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        # Fast-forward: the branch tip is in base now but was not when the rule was made.
        if tip and _is_ancestor(root, tip, base) and not _is_ancestor(root, tip, base_at_add):
            return True
    return False


def condition_met(root, e):
    """Return a reason string when the entry's declarative end condition is met, else ''."""
    u = e.get("until") or {}
    if u.get("date") and today() >= u["date"]:
        return "date %s reached" % u["date"]
    if u.get("exists") and os.path.exists(os.path.join(root, u["exists"])):
        return "%s now exists" % u["exists"]
    if u.get("gone") and not os.path.exists(os.path.join(root, u["gone"])):
        return "%s is gone" % u["gone"]
    if u.get("merged") and branch_merged(root, u["merged"], u.get("base_at_add", "")):
        return "branch %s was merged" % u["merged"]
    return ""


def stale_anchors(root, e):
    """Anchors ('path' or 'path:symbol') that no longer hold."""
    bad = []
    for a in e.get("anchors", []):
        path, _, sym = a.partition(":") if not re.match(r"^[A-Za-z]:\\", a) else (a, "", "")
        full = os.path.join(root, path)
        if not os.path.exists(full):
            bad.append("%s is gone" % path)
        elif sym and os.path.isfile(full):
            try:
                with open(full, encoding="utf-8", errors="replace") as f:
                    if sym not in f.read():
                        bad.append("%s no longer mentions %s" % (path, sym))
            except OSError:
                pass
    return bad


INSTRUCTION_FILES = ["CLAUDE.md", "CLAUDE.local.md", os.path.join(".claude", "CLAUDE.md")]
_PATHISH = re.compile(r"`([A-Za-z0-9_./-]+)`")


def instruction_lines(root):
    for name in INSTRUCTION_FILES:
        p = os.path.join(root, name)
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                for n, line in enumerate(f.read().splitlines(), 1):
                    yield name, n, line


def stale_instruction_paths(root):
    """Backticked paths in CLAUDE.md files that point at nothing."""
    out = []
    for name, n, line in instruction_lines(root):
        for tok in _PATHISH.findall(line):
            if tok.startswith(("http", "-", "/", "~")) or "/" not in tok and not re.search(r"\.[a-z]{1,5}$", tok):
                continue
            if tok.startswith("./"):
                tok = tok[2:]
            if not os.path.exists(os.path.join(root, tok)) and \
               not os.path.exists(os.path.join(root, os.path.dirname(name), tok)):
                out.append("%s:%d mentions `%s`, which does not exist" % (name, n, tok))
    return out


def fmt(e, long=True):
    bits = ["[%s] %s" % (e["id"], e["text"])]
    if long:
        if e.get("why"):
            bits.append("Why: %s" % e["why"])
        bits.append("(%s, %s, %s)" % (e.get("kind", "rule"), e.get("who", "?"), e.get("when", "?")[:10]))
        u = {k: v for k, v in (e.get("until") or {}).items() if v and k != "base_at_add"}
        if u:
            bits.append("Ends when: " + "; ".join("%s=%s" % kv for kv in u.items()))
    return " ".join(bits)


def scope_summary(e):
    s = e.get("scope") or {}
    parts = s.get("paths", []) + ["cmd /%s/" % c for c in s.get("commands", [])] + \
        ["task '%s'" % k for k in s.get("keywords", [])]
    return ", ".join(parts)
