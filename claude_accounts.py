#!/usr/bin/env python3
"""clam (Claude account management): two Claude Code accounts on one Mac, with one shared ~/.claude.
  (`claude-accounts` is the old name of the `clam` command and still works.)

  claude            personal account (default login)
  claude2           work account (own Keychain login, everything else shared)

  clam install                link claude2, set the status line
  clam uninstall              undo install (logins and ~/.claude stay)
  clam doctor                 check that the two logins are still separate
  clam status                 which account this session uses, usage of both
  clam list                   every background chat and the login it uses
  clam switch [work|personal|other|best] [--session ID-or-name] [--then PROMPT] [--new] [--full]
                              move this chat (or another) to the other login: same chat, same ID, no copy
  clam start                  new chat on the account with the most usage left, with Opus (claude options pass through)
  clam route [connector]      which account has which connector, and its tools (no tokens used)
  clam ask <connector> [--tools a,b] [--write] [--fresh] "<plan>"
                              run a plan with that connector on the account that has it, with a small model;
                              only the result comes back
  clam auto on|off [--at 90] [--limit higher|5h|7d]
                              move a background chat to the other account when its usage reaches 90%
  clam command work cw        your own command for an account (claude / claude2 stay); clam command: list them
  clam sync                   index chats and send/get notes with your other devices (= clam memory sync)
  clam rename work Acme       show an account under your own name (clam rename work: back to work)
  clam login|logout work      log in to an account (in a normal terminal), or log out of it
  clam menubar                usage and chats of both accounts in the macOS menu bar (menubar off: remove)
  clam memory                 search past chats, or give new chats notes from them (see: memory help)

Usage numbers:
  - active account: `rate_limits` from every reply (exact, no extra request)
  - idle account, or usage from claude.ai web: background probe that runs
    `claude -p /usage` in an isolated config folder, at most every PROBE_EVERY
    seconds per account, and waits BACKOFF seconds after a failure or 429.
  Built-in /usage is not used: it reads one cache in ~/.claude.json that both
  accounts share, so it can show one account's numbers for the other.
"""
import calendar
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
VAR = "CLAUDE_SECURESTORAGE_CONFIG_DIR"
# (command, label, login folder). "" = default login. ponytail: two accounts; a third = one row + one bin/ wrapper.
ACCOUNTS = [("claude", "personal", ""), ("claude2", "work", os.path.join(HOME, ".claude-account2"))]
STATE = os.path.join(HOME, ".claude", "account-usage")
SETTINGS = os.path.join(HOME, ".claude", "settings.json")
BIN = os.path.join(HOME, ".local", "bin")
SKILLS = os.path.join(HOME, ".claude", "skills")
JOBS = os.path.join(HOME, ".claude", "jobs")
PROJECTS = os.path.join(HOME, ".claude", "projects")
REPO = os.path.dirname(os.path.realpath(__file__))
WINDOWS = (("5h", "five_hour"), ("7d", "seven_day"))
PROBE_EVERY = 15 * 60   # usage endpoint is rate limited per login; 429 after ~7 calls in 15 min
VERIFY_EVERY = 60 * 60  # check live numbers against the probe at least this often
BACKOFF = 60 * 60       # Claude Code itself waits about an hour after a 429
LIVE_FOR = 120          # data younger than this is shown as "live"
REFRESH = 30            # status line rerun interval (seconds), keeps countdowns and resets current
# Kept in the environment of every Claude started here. The second part exists only on Windows, where Claude Code does
# not start without SYSTEMROOT, and finds the home folder, its login and Git Bash through the others.
KEEP = ("HOME", "USER", "LOGNAME", "PATH", "LANG",
        "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "PATHEXT", "USERPROFILE", "USERNAME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
        "PROGRAMFILES", "TEMP", "TMP")
OVERRIDES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", VAR)


# ---------- data ----------

def active(env):
    """Account of this session, from the login folder variable; None = unknown folder."""
    d = env.get(VAR)
    if d is None or d == "":
        return "claude"
    d = os.path.normpath(os.path.expanduser(d))
    for name, _, folder in ACCOUNTS:
        if folder and os.path.normpath(folder) == d:
            return name
    return None


def window(w):
    if not isinstance(w, dict):
        return None
    p, r = w.get("used_percentage"), w.get("resets_at")
    if isinstance(p, bool) or isinstance(r, bool) or not isinstance(p, (int, float)) or not isinstance(r, (int, float)):
        return None
    return {"used_percentage": p, "resets_at": r}


def same_window(a, b):
    return abs(a["resets_at"] - b["resets_at"]) <= 120


def merge_live(old, new, others, now):
    """Combine a session's numbers with the known ones. Returns (windows, True if any number was rejected).
    A session can report wrong numbers: an idle one repeats old values, and a background session that was just
    moved shows its previous login's limits until its first reply. A window cannot change before it resets, so a
    different one is rejected while ours is running, and so is one that is really another account's.
    One payload comes from one login, so it is judged whole: it is another account's when every window that
    account knows agrees with it and ours do not. Both 5h windows can reset at the same minute; the 7d one then
    tells them apart, in both directions."""
    def fits(d):   # every running window d knows agrees with this payload, and there is at least one to compare
        pairs = [(window(new.get(k)), window(d.get(k))) for _, k in WINDOWS]
        pairs = [(n, x) for n, x in pairs if n and x and x["resets_at"] > now]
        return bool(pairs) and all(same_window(n, x) for n, x in pairs)

    out, rejected, foreign = {}, False, not fits(old) and any(fits(d) for d in others)
    for _, k in WINDOWS:
        o, n = window(old.get(k)), window(new.get(k))
        if o and o["resets_at"] <= now and n and n["resets_at"] > now:
            o = None
        if n and foreign:
            n, rejected = None, True
        elif not n:
            pass
        elif o and same_window(o, n):
            n = max(o, n, key=lambda w: w["used_percentage"])   # inside one window usage only grows
            o = None
        elif o or n["resets_at"] <= now:
            n, rejected = None, True
        if o or n:
            out[k] = n or o
    return out, rejected


def from_usage_cache(cfg, since_ms):
    """Windows from Claude Code's cachedUsageUtilization, only if fetched after since_ms."""
    c = cfg.get("cachedUsageUtilization") or {}
    if not isinstance(c.get("fetchedAtMs"), (int, float)) or c["fetchedAtMs"] < since_ms:
        return {}
    u, out = c.get("utilization") or {}, {}
    for _, k in WINDOWS:
        w = u.get(k) or {}
        try:
            r = w["resets_at"].replace("Z", "+00:00")
            from datetime import datetime
            out[k] = {"used_percentage": float(w["utilization"]), "resets_at": datetime.fromisoformat(r).timestamp()}
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
    return out


def load(name):
    try:
        with open(os.path.join(STATE, name + ".json")) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(name, d):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    tmp = os.path.join(STATE, ".%s.%d.tmp" % (name, os.getpid()))
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(d, f)
    os.replace(tmp, os.path.join(STATE, name + ".json"))


def record_live(name, windows, seen, now):
    d = load(name)
    out, rejected = merge_live(d, windows, [load(n) for n, _, _ in ACCOUNTS if n != name], now)
    out["updated_at"] = d.get("updated_at", 0) if rejected else max(seen, d.get("updated_at", 0))
    out.update((k, d.get(k, 0)) for k in ("probe_after", "probed_at"))
    save(name, out)
    return out


def record_probe(name, windows, now, probe_after):
    """The probe is authoritative: its windows replace what sessions reported."""
    d = load(name)
    for _, k in WINDOWS:
        if window(windows.get(k)):
            d[k] = windows[k]
    if windows:
        d["updated_at"] = d["probed_at"] = now
    d["probe_after"] = probe_after
    save(name, d)


def should_probe(d, now):
    old = now - d.get("updated_at", 0) >= PROBE_EVERY or now - d.get("probed_at", 0) >= VERIFY_EVERY
    return old and now >= d.get("probe_after", 0)


# ---------- probe ----------

def lock(name, now):
    p = os.path.join(STATE, ".probe-%s.lock" % name)
    try:
        if now - os.path.getmtime(p) > 120:   # probe died; its lock is stale
            os.unlink(p)
    except OSError:
        pass
    try:
        os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return p
    except OSError:
        return None


def spawn_probe(name, now):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    p = lock(name, now)
    if not p:
        return
    try:
        subprocess.Popen([sys.executable, "-I", "-X", "utf8", os.path.realpath(__file__), "probe", name, p],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, cwd=STATE)
    except OSError:
        os.unlink(p)


def probe(name, lock_path):
    """Fetch one account's usage in an isolated config folder, so the shared cache is not used."""
    now = time.time()
    try:
        record_probe(name, {}, now, now + PROBE_EVERY)   # claim the slot before the slow call
        folder = dict((n, f) for n, _, f in ACCOUNTS)[name]
        cfg = os.path.join(STATE, "probe-" + name)
        os.makedirs(cfg, mode=0o700, exist_ok=True)
        claude = shutil.which("claude") or os.path.join(BIN, "claude")
        env = keep_env("TMPDIR")
        env.update({"CLAUDE_CONFIG_DIR": cfg, VAR: folder})
        try:
            subprocess.run([claude, "-p", "--no-session-persistence", "/usage"], cwd=cfg, env=env, timeout=60,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            with open(os.path.join(cfg, ".claude.json")) as f:
                got = from_usage_cache(json.load(f), now * 1000 - 5000)
        except (OSError, ValueError):
            got = {}
        record_probe(name, got, time.time(), time.time() + (PROBE_EVERY if got else BACKOFF))
    finally:
        try:
            os.unlink(lock_path)
        except OSError:
            pass


# ---------- status line ----------

def ago(s):
    return "%ds" % s if s < 60 else "%dm" % (s // 60) if s < 3600 else "%dh" % (s // 3600) if s < 86400 else "%dd" % (s // 86400)


def bar(label, w, now):
    if not w:
        return "%s  --" % label
    if w["resets_at"] <= now:
        return "%s  new window" % label
    p = max(0, min(100, w["used_percentage"]))
    n = int(p / 10 + 0.5)
    # Same as the menu bar app: green, orange (256-color 208) from 60%, red from 85%; numbers gray, red from 85%.
    color = "32" if p < 60 else "38;5;208" if p < 85 else "31"
    num = "31" if p >= 85 else "2"
    when = time.strftime("%H:%M" if w["resets_at"] - now < 86400 else "%a %d", time.localtime(w["resets_at"]))
    return "%s \033[%sm%s\033[0;2m%s\033[0m \033[%sm%3d%%\033[0m \033[2m%-6s\033[0m" % (
        label, color, "█" * n, "░" * (10 - n), num, p, when)


def line(name, label, d, is_active, now):
    age = now - d.get("updated_at", 0) if d.get("updated_at") else None
    fresh = "no data yet" if age is None else "live" if age < LIVE_FOR else ago(int(age)) + " ago"
    head = "%s %-7s %-8s" % ("▶" if is_active else " ", name, display_names().get(name) or label)
    head = ("\033[1m%s\033[0m" if is_active else "\033[2m%s\033[0m") % head
    return "%s  %s  %s  \033[2m%s\033[0m" % (head, bar("5h", window(d.get("five_hour")), now),
                                              bar("7d", window(d.get("seven_day")), now), fresh)


def seen_at(data, now):
    """When this session last talked to the API. The status line reruns every REFRESH seconds with the
    session's last rate_limits, so an idle session must not count as fresh: use the transcript's mtime."""
    try:
        return min(now, os.path.getmtime(data["transcript_path"]))
    except (KeyError, TypeError, OSError):
        return now


def statusline(stdin, env, now, probes=True):
    try:
        data = json.load(stdin)
        got = data.get("rate_limits") or {}
        got = {k: window(got.get(k)) for _, k in WINDOWS if window(got.get(k))}
    except (ValueError, AttributeError):
        data, got = {}, {}
    me = active(env)
    out = []
    if me is None:
        out.append("\033[1m▶ unknown account\033[0m  %s=%s (not in claude_accounts.py)" % (VAR, env.get(VAR)))
    for name, label, _ in sorted(ACCOUNTS, key=lambda a: a[0] != me):
        d = record_live(name, got, seen_at(data, now), now) if name == me and got else load(name)
        if probes and should_probe(d, now):
            spawn_probe(name, now)
        out.append(line(name, label, d, name == me, now))
    return "\n".join(out)


# ---------- switch ----------

def usage_score(d, now):
    """Highest share used across live windows; unknown counts as half used."""
    ws = [window((d or {}).get(k)) for _, k in WINDOWS]
    ws = [w for w in ws if w]
    if not ws:
        return 50
    return max(w["used_percentage"] if w["resets_at"] > now else 0 for w in ws)


def pick(target, me, now, loads=None):
    loads = loads or load
    names = {}
    for n, label, _ in ACCOUNTS:
        names[n] = names[label] = names[label_of(n).lower()] = n
    target = (target or "other").lower()
    if target == "other":
        return next(n for n, _, _ in ACCOUNTS if n != me)
    if target == "best":
        return min((n for n, _, _ in ACCOUNTS), key=lambda n: (usage_score(loads(n), now), n == me))
    if target not in names:
        sys.exit("unknown account %r: use one of %s, other, best" % (target, ", ".join(sorted(names))))
    return names[target]


def keep_env(*more):
    return {k: os.environ[k] for k in KEEP + more if k in os.environ}


def clean_env():
    """Environment for starting Claude from inside a session: without the parent session's CLAUDE_* variables."""
    return keep_env("SHELL", "TMPDIR")


def cli(args, cwd=None, extra=None, timeout=120):
    """Run the claude command (default login unless `extra` says otherwise). Returns (exit code, output)."""
    exe = shutil.which("claude") or os.path.join(BIN, "claude")
    try:
        r = subprocess.run([exe] + args, cwd=cwd, env=dict(clean_env(), TERM="dumb", **(extra or {})),
                           stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def sessions():
    code, out = cli(["agents", "--json", "--all"])
    try:
        return [s for s in json.loads(out) if s.get("kind") == "background" and s.get("id")] if code == 0 else []
    except ValueError:
        return []


def job(ident):
    try:
        with open(os.path.join(JOBS, ident, "state.json")) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def job_account(st):
    return active(st.get("providerEnv") or {})


def find(ref, all_sessions):
    """One background session by short id, session id, or (part of) its name."""
    low = ref.lower()
    for test in (lambda s: low in (s["id"], s.get("sessionId")), lambda s: (s.get("name") or "").lower() == low,
                 lambda s: low in (s.get("name") or "").lower()):
        hits = [s for s in all_sessions if test(s)]
        if len(hits) == 1:
            return hits[0]
        if hits:
            sys.exit("%d sessions match %r, use the ID:\n%s" % (len(hits), ref, "\n".join(
                "  %s  %-8s  %s" % (s["id"], label_of(job_account(job(s["id"]))), s.get("name")) for s in hits)))
    sys.exit("no background session matches %r (see: clam list)" % ref)


def label_of(name):
    """Name shown for an account: the one set with `clam rename`, else personal / work."""
    return display_names().get(name) or dict((n, l) for n, l, _ in ACCOUNTS).get(name, "unknown")


def display_names():
    try:
        with open(os.path.join(STATE, "names.json")) as f:
            d = json.load(f)
        return {k: v if k == "_commands" else str(v) for k, v in d.items() if v} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_names(d):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    with open(os.path.join(STATE, "names.json"), "w") as f:
        json.dump(d, f)


def rename(args):
    """`clam rename work Acme`: show work as Acme. `clam rename work`: back to work."""
    if not args:
        sys.exit("use: clam rename work|personal [new name]")
    name, new = pick(args[0], None, time.time()), " ".join(args[1:]).strip()
    taken = {"other", "best"} | {x.lower() for n, l, _ in ACCOUNTS if n != name for x in (n, l, label_of(n))}
    if new.lower() in taken or len(new) > 20 or not re.fullmatch(r"[\w .-]*", new):
        sys.exit("%r cannot be used: up to 20 letters, digits, spaces, . or -, and not another account's name" % new)
    d = display_names()
    d.pop(name, None) if not new else d.__setitem__(name, new)
    save_names(d)
    print("%s (%s) is now shown as %s." % (dict((n, l) for n, l, _ in ACCOUNTS)[name], name, label_of(name)))


def options(st, name):
    """Saved start options of a session, with its current name."""
    out, skip = [], False
    for f in st.get("respawnFlags") or []:
        if skip or f in ("-n", "--name"):
            skip = not skip
            continue
        if not f.startswith("--name="):
            out.append(f)
    return out + (["-n", name] if name else [])


def why_not(s, st):
    if not st:
        return "its saved state could not be read"
    if job_account(st) is None:
        return "it uses a login that is not in claude_accounts.py"
    if not s.get("sessionId") or not os.path.isdir(folder_of(s, st) or ""):
        return "its folder no longer exists"
    if new_id(s) != s["id"] and job(new_id(s)):
        return "another chat already has the ID %s" % new_id(s)
    return None


def new_id(s):
    """ID after a move: the start of the conversation's ID. Differs from the old ID after /clear."""
    return s["sessionId"][:8]


def folder_of(s, st):
    """Folder the conversation is saved under. A chat in a git worktree is listed under its project once stopped."""
    for d in (st.get("worktreePath"), s.get("cwd")):
        if d and os.path.isfile(os.path.join(PROJECTS, re.sub(r"[^A-Za-z0-9]", "-", d), s["sessionId"] + ".jsonl")):
            return d
    return s.get("cwd")


def release_worktree(path):
    """Take the git worktree out of a stopped chat's saved state, so `claude rm` cannot delete it. The resumed
    conversation claims it again. Returns False if the saved state still names one."""
    try:
        with open(path) as f:
            st = {k: v for k, v in json.load(f).items() if not k.startswith("worktree")}
        with os.fdopen(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(st, f)
        os.replace(path + ".new", path)
        with open(path) as f:
            return "worktreePath" not in json.load(f)
    except (OSError, ValueError, AttributeError):
        return False


def idle(s, st):
    fl = st.get("inFlight") or {}
    return s.get("status") in ("idle", None) and not fl.get("tasks") and not fl.get("queued")


def wait_until(test, seconds, step=2):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(step)
    return False


def start(to, s, st, prompt=None):
    """Resume the session on account `to`. True if it came back under the expected id."""
    folder = dict((n, f) for n, _, f in ACCOUNTS)[to]
    extra = {VAR: folder} if folder else {}
    if st.get("bgIsolation"):
        extra["CLAUDE_BG_ISOLATION"] = st["bgIsolation"]
    args = ["--bg", "--resume", s["sessionId"]] + options(st, s.get("name")) + (["--", prompt] if prompt else [])
    code, out = cli(args, cwd=folder_of(s, st), extra=extra)
    return re.search(r"backgrounded\W+%s" % re.escape(new_id(s)), out) is not None, out.strip()


COMPACT_FROM = 100000   # context tokens; about 50k of any chat is the system prompt and tools, which every move pays
CACHE_WARM = 50 * 60    # ponytail: assumes Claude Code's 1-hour prompt cache; a chat idle longer moves whole


def transcript(s, st):
    return os.path.join(PROJECTS, re.sub(r"[^A-Za-z0-9]", "-", folder_of(s, st) or ""), s["sessionId"] + ".jsonl")


def context(path, now):
    """(tokens, seconds ago) of the chat's context at its last reply or compaction, from its transcript. (0, None)
    if unknown."""
    last = None
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"compact_boundary"' in line or ('"usage"' in line and '"assistant"' in line):
                    last = line
        r = json.loads(last)
        if r.get("subtype") == "compact_boundary":
            tokens = r["compactMetadata"]["postTokens"]
        else:
            u = r["message"]["usage"]
            tokens = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        return int(tokens), now - calendar.timegm(time.strptime(r["timestamp"][:19], "%Y-%m-%dT%H:%M:%S"))
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return 0, None


def compact(s, st, account):
    """Shorten a stopped chat to a summary on the login it is on, where its prompt cache is still warm. The other
    login then caches the summary instead of the whole history. Returns a note for the move message, '' if not done."""
    path = transcript(s, st)
    before, ago = context(path, time.time())
    if before < COMPACT_FROM or ago is None or ago > CACHE_WARM:
        return ""
    folder = dict((n, f) for n, _, f in ACCOUNTS)[account]
    cli(["-p", "--resume", s["sessionId"], "--settings", '{"disableAllHooks":true}', "/compact"],
        cwd=folder_of(s, st), extra={VAR: folder} if folder else {}, timeout=300)
    after, _ = context(path, time.time())
    if not 0 < after < before:   # failed, for example the old login is at its limit: move the whole history
        return ""
    return ", history of %dk tokens summarized first" % (before // 1000)


def pin(s):
    """A chat moved by hand stays where the user put it: the automatic move skips it from then on."""
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    for i in {s["id"], new_id(s)}:   # a cleared chat gets a new ID when it moves
        open(os.path.join(STATE, "pinned-" + i), "w").close()


def move(ident, to, prompt=None, full=False):
    """Move one background session to another login: same chat, same id, no copy. Returns (ok, message).
    A session keeps its saved login when resumed, so it is stopped, taken off the list (`claude rm` keeps the
    conversation but deletes the temp folder, so that is set aside) and resumed on the other login."""
    me_dir = os.path.join(JOBS, ident)
    calm = []

    def quiet():   # idle twice in a row, so a prompt typed meanwhile is not cut off
        s = next((x for x in sessions() if x["id"] == ident), None)
        calm.append(bool(s) and idle(s, job(ident)))
        return calm[-2:] == [True, True]

    if not wait_until(quiet, 900):
        return False, "still busy after 15 minutes (a running reply or background task); nothing changed"
    s = next(x for x in sessions() if x["id"] == ident)
    st, back = job(ident), job_account(job(ident))
    bad = why_not(s, st)
    if bad:
        return False, "cannot move: " + bad
    if back == to:
        return True, "already on " + label_of(to)
    if s.get("pid"):
        cli(["stop", ident])
        if not wait_until(lambda: not any(x["id"] == ident and x.get("pid") for x in sessions()), 30, 1):
            return False, "could not stop it; nothing changed"
    note = "" if full else compact(s, st, back)
    hold = os.path.join(STATE, "moving-" + ident)
    os.makedirs(hold, mode=0o700)   # fails if an earlier move was cut off: never overwrite what it set aside
    logs = ("state.json", "timeline.jsonl")   # rebuilt by Claude Code; a copy stays in `hold` until the move worked
    for f in os.listdir(me_dir):
        if f in logs:
            shutil.copy2(os.path.join(me_dir, f), hold)
        else:
            os.rename(os.path.join(me_dir, f), os.path.join(hold, f))
    state_file = os.path.join(me_dir, "state.json")
    if not st.get("worktreePath") or release_worktree(state_file):
        cli(["rm", ident])
    removed = not os.path.exists(state_file)
    if not removed:
        shutil.copy2(os.path.join(hold, "state.json"), state_file)   # with its worktree
    home = os.path.join(JOBS, new_id(s)) if removed else me_dir
    os.makedirs(me_dir, mode=0o700, exist_ok=True)
    os.makedirs(home, mode=0o700, exist_ok=True)
    for f in os.listdir(hold):   # back before the session starts: the chat refers to these files by full path
        if f not in logs:
            if os.path.isdir(os.path.join(home, f)):
                os.rmdir(os.path.join(home, f))
            os.rename(os.path.join(hold, f), os.path.join(home, f))
            if home != me_dir:   # new ID: the old paths must keep working
                try:
                    os.symlink(os.path.join(home, f), os.path.join(me_dir, f))
                except OSError:   # Windows without the right to make links: the files are at the new path only
                    pass
    if not removed:
        cli(["--bg", "--resume", s["sessionId"]], cwd=folder_of(s, st))   # no flags: wakes it as it was
        shutil.rmtree(hold)
        return False, "Claude Code refused to release it; it stays on %s" % label_of(back)
    ok, out = start(to, s, st, prompt)
    if ok:
        shutil.rmtree(hold)
        return True, "moved to %s" % label_of(to) + ("" if new_id(s) == ident else ", new ID " + new_id(s)) + note
    ok, _ = start(back, s, st)
    if ok:
        shutil.rmtree(hold)
        return False, "could not start on %s, put back on %s: %s" % (label_of(to), label_of(back), out[-200:])
    return False, "could not start again: %s. The chat is safe: claude --resume %s" % (out[-200:], s["sessionId"])


def moved_notice(ident, ok, msg, name):
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    with open(os.path.join(STATE, "moves.log"), "a") as f:
        f.write("%s %s %s %s\n" % (time.strftime("%F %T"), ident, "ok" if ok else "FAILED", msg))
    if sys.platform == "darwin":
        subprocess.run(["osascript", "-e", "on run a\ndisplay notification (item 1 of a) with title (item 2 of a)\nend run",
                        "%s. %s" % (msg, "Open the chat again." if ok else ""), "Claude: %s" % (name or ident)],
                       capture_output=True)


SWITCH_HELP = """clam switch [work|personal|other|best] [--session ID-or-name] [--then PROMPT] [--new] [--full]

  work, personal    the login to move to (claude2 = work, claude = personal)
  other             the login this chat is not on (default)
  best              the login with the most usage left
  --session X       move another background chat (ID or name) instead of this one
  --then PROMPT     after the move, the chat carries on with PROMPT
  --new             a new chat on that login instead of a move (PROMPT becomes its first message)
  --full            keep the whole history; without it a long chat is summarized first (see below)

Moving keeps the chat, its name and its history; there is never a copy. A chat in a git worktree keeps the
worktree. A chat cleared with /clear gets a new ID. A chat moved with switch is never moved by `clam auto`
again: it stays where you put it.

Each login has its own prompt cache, so the first reply after a move reads the whole history again on the new
login: a long chat costs several percent of its 5-hour limit. To avoid that, a chat over %dk tokens whose last
reply is under %d minutes old is first compacted (/compact) on the old login, where reading it is cheap. The
full transcript stays on disk; `clam memory` still finds it.""" % (COMPACT_FROM // 1000, CACHE_WARM // 60)


def switch(argv):
    def opt(flag):
        if flag not in argv:
            return None
        i = argv.index(flag)
        if i + 1 >= len(argv):
            sys.exit("%s needs a value" % flag)
        argv.pop(i)
        return argv.pop(i)

    if set(argv) & {"-h", "--help", "help"}:
        return print(SWITCH_HELP)
    ref, prompt = opt("--session"), opt("--then")
    extra = [a for a in argv if a.startswith("-") and a not in ("--new", "--full")]
    words = [a for a in argv if not a.startswith("-")]
    if extra or len(words) > 1:
        sys.exit("unknown option %r. Use: switch [work|personal|other|best] [--new] [--full] [--session ID] [--then PROMPT]"
                 % (extra or words[1:])[0])
    now, env = time.time(), os.environ
    if "--new" in argv:
        to = pick(words[0] if words else "other", active(env), now)
        return print("New chat on %s: in a normal terminal (no !), run\n  cd %s && %s%s" % (
            label_of(to), shlex.quote(os.getcwd()), to, " " + shlex.quote(prompt) if prompt else ""))
    mine = os.path.basename(env["CLAUDE_JOB_DIR"].rstrip("/")) if env.get("CLAUDE_JOB_DIR") else None
    if not ref and not mine:   # chat running directly in a terminal, or no chat at all
        to, sid = pick(words[0] if words else "other", active(env), now), env.get("CLAUDE_CODE_SESSION_ID")
        if not sid:
            return print("Not inside a chat. Start one on %s with: %s" % (label_of(to), to))
        if to == active(env):
            return print("This chat is already on %s. Nothing to do." % label_of(to))
        return print("To move this chat to %s (same chat, no copy):\n  1. Type /exit\n  2. Run: %s --resume %s"
                     % (label_of(to), to, sid))
    everything = sessions()
    s = find(ref or mine, everything)
    st = job(s["id"])
    frm = job_account(st)
    to = pick(words[0] if words else "other", frm, now)
    if frm == to:
        return print("%s is already on %s. Nothing to do." % ("This chat" if s["id"] == mine else s.get("name"), label_of(to)))
    bad = why_not(s, st)
    if bad:
        sys.exit("Not moved: %s.\nStart a new chat on %s instead: clam switch %s --new" % (bad, label_of(to), to))
    if s["id"] != mine and not idle(s, st):
        sys.exit("Not moved: %r is busy. Try again when it is idle." % s.get("name"))
    full = "--full" in argv
    pin(s)
    if s["id"] != mine:
        ok, msg = move(s["id"], to, prompt, full)
        print("%s: %s%s." % (s.get("name"), msg, "" if "new ID" in msg else " (ID %s)" % s["id"]))
        return 0 if ok else 1
    queue_move(s["id"], to, prompt, full)
    print("Moving this chat from %s to %s when this reply ends. Same chat, same name, %s; no copy.\n"
          "It closes for a few seconds. Then open it again from the session list,\n"
          "or in a normal terminal (no !): claude attach %s" % (label_of(frm), label_of(to), "same ID (%s)" % s["id"] if new_id(s) == s["id"] else
             "new ID %s (this chat was cleared once)" % new_id(s), new_id(s)))


def listing():
    rows = [(label_of(job_account(job(s["id"]))), s["id"], s.get("name") or "") for s in sessions()]
    return "\n".join("%-8s  %s  %s" % r for r in sorted(rows)) or "no background sessions"


def status(now):
    """Plain-text usage of both accounts, this session's account marked."""
    me = active(os.environ)
    out = "\n".join(line(n, l, load(n), n == me, now) for n, l, _ in ACCOUNTS)
    return re.sub(r"\x1b\[[0-9;]*m", "", out)


def snapshot(now, probes=True):
    """Usage of both accounts and the login of every background chat, as JSON for the menu bar app.
    Refreshes an idle account like the status line does, so the numbers stay current with no chat open."""
    accounts = []
    for name, label, folder in ACCOUNTS:
        d = load(name)
        if probes and should_probe(d, now):
            spawn_probe(name, now)
        a = {"name": name, "label": label, "display": label_of(name), "updated_at": d.get("updated_at"), "logged_in": logged_in(folder)}
        for _, k in WINDOWS:
            w = window(d.get(k))
            a[k] = w if w and w["resets_at"] > now else None
        accounts.append(a)
    labels = dict((n, l) for n, l, _ in ACCOUNTS)
    chats = [{"id": s["id"], "name": s.get("name") or "", "account": labels.get(job_account(job(s["id"])), "unknown")}
             for s in sessions()]
    try:
        synced = os.path.getmtime(os.path.join(STATE, "synced"))
    except OSError:
        synced = None
    auto = route_module().setting()
    return json.dumps({"now": now, "accounts": accounts, "chats": chats,
                       "sync": {"on": os.path.isdir(os.path.join(STATE, "sync")), "at": synced},
                       "auto": {"on": bool(auto), "at": auto and auto[0], "limit": auto and auto[1]}})


def route_module():
    sys.path.insert(0, REPO)   # -I leaves the script's own folder out
    sys.modules.setdefault("claude_accounts", sys.modules[__name__])
    import claude_route
    return claude_route


def logged_in(folder):
    """Whether this login is saved. Looks only at whether the Keychain item (or Linux login file) exists, never inside."""
    if sys.platform == "darwin":
        return subprocess.run(["security", "find-generic-password", "-s", keychain_service(folder)],
                              capture_output=True).returncode == 0
    return os.path.exists(os.path.join(folder or os.path.join(HOME, ".claude"), ".credentials.json"))


def auth(action, target):
    """`clam login work` / `clam logout work`: Claude Code's own `auth login|logout` for that account."""
    if not target:
        sys.exit("say which account: clam %s work|personal" % action)
    name = pick(target, None, time.time())
    folder = dict((n, f) for n, _, f in ACCOUNTS)[name]
    env = dict(clean_env(), **({VAR: folder} if folder else {}))
    exe = shutil.which("claude") or os.path.join(BIN, "claude")
    if action == "login":
        print("Log in to %s (%s). Sign in with the %s account in the browser." % (label_of(name), name, label_of(name)))
        return subprocess.call([exe, "auth", "login"], env=env)
    r = subprocess.run([exe, "auth", "logout"], env=env, capture_output=True, encoding="utf-8", errors="replace")
    print("Logged out of %s." % label_of(name) if r.returncode == 0 else "Logout failed: " + (r.stdout + r.stderr).strip())
    return r.returncode


# ---------- menu bar app (macOS) ----------

APP = os.path.join(HOME, "Applications", "Clam.app")
AGENT = os.path.join(HOME, "Library", "LaunchAgents", "local.clam.menubar.plist")


def menubar(on):
    """Build the menu bar app from menubar/ClaudeAccounts.swift and start it now and at login, or remove it."""
    import plistlib
    gui = "gui/%d" % os.getuid()
    if os.path.exists(AGENT):
        subprocess.run(["launchctl", "bootout", gui, AGENT], capture_output=True)
        os.unlink(AGENT)
    if not on:
        shutil.rmtree(APP, ignore_errors=True)
        return print("Menu bar app removed.")
    if sys.platform != "darwin":
        sys.exit("the menu bar app is for macOS only")
    if not shutil.which("swiftc"):
        sys.exit("swiftc not found: run xcode-select --install, then try again")
    exe = os.path.join(APP, "Contents", "MacOS", "ClaudeAccounts")
    os.makedirs(os.path.dirname(exe), exist_ok=True)
    r = subprocess.run(["swiftc", "-O", "-swift-version", "5", "-o", exe, os.path.join(REPO, "menubar", "ClaudeAccounts.swift")],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit("build failed:\n" + r.stderr[-2000:])
    with open(os.path.join(APP, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({"CFBundleIdentifier": "local.clam.menubar", "CFBundleName": "Clam",
                       "CFBundleExecutable": "ClaudeAccounts", "CFBundlePackageType": "APPL", "LSUIElement": True,
                       "ClamCommand": own_command()}, f)
    subprocess.run(["codesign", "--force", "-s", "-", APP], capture_output=True)
    os.makedirs(os.path.dirname(AGENT), exist_ok=True)
    with open(AGENT, "wb") as f:   # starts at login; "Quit" in the menu stays quit until the next login
        plistlib.dump({"Label": "local.clam.menubar", "ProgramArguments": [exe], "RunAtLoad": True,
                       "KeepAlive": {"SuccessfulExit": False}, "ProcessType": "Interactive",
                       "EnvironmentVariables": {"PATH": os.pathsep.join([BIN, "/opt/homebrew/bin", "/usr/local/bin",
                                                                         "/usr/bin", "/bin", "/usr/sbin", "/sbin"])}}, f)
    r = subprocess.run(["launchctl", "bootstrap", gui, AGENT], capture_output=True, text=True)
    if r.returncode:
        sys.exit("built %s, but it did not start: %s" % (APP, r.stderr.strip()))
    print("Menu bar app is running and starts at login. Remove it with: clam menubar off")


# ---------- doctor / install ----------

def keychain_service(folder):
    """Keychain item name Claude Code 2.1.x uses for a login folder ("" = default)."""
    return "Claude Code-credentials" + ("-" + hashlib.sha256(folder.encode()).hexdigest()[:8] if folder else "")


def doctor(as_json=False):
    """Checks that the logins are separate. as_json: {"ok": ..., "problems": [...]} for the menu bar app."""
    bad, problems = 0, []

    def say(ok, msg):
        nonlocal bad
        bad += ok == "FAIL"
        if ok != "OK":
            problems.append("%s %s" % (ok, msg))
        if not as_json:
            print("%-4s %s" % (ok, msg))

    for k in OVERRIDES:
        if os.environ.get(k) is not None:
            say("WARN", "%s is set in this shell; it changes which login both commands use" % k)
    env = keep_env()
    orgs = {}
    for name, label, folder in ACCOUNTS:
        try:
            r = subprocess.run([shutil.which(name) or os.path.join(BIN, name), "auth", "status"], env=env,
                               capture_output=True, encoding="utf-8", errors="replace", timeout=60)
            s = json.loads(r.stdout)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            say("FAIL", "%s auth status: %s" % (name, e))
            continue
        orgs[name] = s.get("storedLoginOrganizationUuid")
        say("OK" if s.get("loggedIn") else "FAIL", "%s (%s): %s, plan %s" % (
            name, label, "logged in" if s.get("loggedIn") else "NOT logged in: run `%s auth login`" % name,
            s.get("subscriptionType")))
        plain = os.path.join(folder or os.path.join(HOME, ".claude"), ".credentials.json")
        if sys.platform == "darwin":
            found = subprocess.run(["security", "find-generic-password", "-s", keychain_service(folder)],
                                   capture_output=True).returncode == 0
            say("OK" if found else "WARN", "%s Keychain item %r %s" % (name, keychain_service(folder),
                                                                      "present" if found else "missing"))
            if os.path.exists(plain):
                say("WARN", "plaintext login file %s exists (Keychain was not used)" % plain)
        elif os.path.exists(plain) and os.name != "nt":   # Linux keeps the login in this file by design
            mode = os.stat(plain).st_mode & 0o777
            say("OK" if mode & 0o077 == 0 else "FAIL", "%s login file %s, mode %o" % (name, plain, mode))
    vals = [v for v in orgs.values() if v]
    if len(vals) == len(ACCOUNTS):
        say("OK" if len(set(vals)) == len(vals) else "FAIL",
            "logins are separate" if len(set(vals)) == len(vals)
            else "both commands use the same login: Claude Code may have dropped %s" % VAR)
    try:
        cmd = json.load(open(SETTINGS)).get("statusLine", {}).get("command", "")
    except (OSError, ValueError, AttributeError):
        cmd = ""
    say("OK" if os.path.basename(__file__) in cmd and REPO in cmd else "WARN", "status line: %s" % (cmd or "not set"))
    for name, _, _ in ACCOUNTS[1:]:
        p = shutil.which(name)
        say("OK" if p and ours_file(p) else "WARN", "%s on PATH: %s" % (name, p))
    for ok, msg in route_module().health(route_module().claude_version()):
        say(ok, msg)
    for d in sorted(os.listdir(STATE)) if os.path.isdir(STATE) else []:
        if d.startswith("moving-"):
            say("FAIL", "a move was cut off; its files are in %s" % os.path.join(STATE, d))
    if as_json:
        return print(json.dumps({"ok": not bad, "problems": problems}))
    print("Use the status line for usage. Built-in /usage shares one cache across both accounts.")
    return 1 if bad else 0


def link(src, dst):
    if os.path.islink(dst) and os.path.realpath(dst) == os.path.realpath(src):
        return
    if os.path.islink(dst) and not os.path.exists(dst) and os.readlink(dst).endswith(os.sep.join(src.split(os.sep)[-2:])):
        os.unlink(dst)   # our link to a folder that was moved or renamed
    if os.path.lexists(dst):
        old = open(dst, errors="replace").read() if os.path.isfile(dst) else ""
        if 'CLAUDE_SECURESTORAGE_CONFIG_DIR="$HOME/.claude-account2"' not in old:   # not an earlier copy of ours
            sys.exit("refusing to replace %s: not made by this repo" % dst)
        os.replace(dst, dst + ".bak")
    os.symlink(src, dst)


def ours(cmd):
    return "claude_accounts.py" in cmd or "statusline-accounts.py" in cmd


def edit_settings(change):
    """Apply change(dict) to ~/.claude/settings.json: backed up once, written in one step."""
    try:
        with open(SETTINGS) as f:
            d = json.load(f)
    except FileNotFoundError:   # new device: Claude Code has not written settings yet
        d = {}
    except ValueError as e:
        sys.exit("cannot read %s (%s): fix it, then try again" % (SETTINGS, e))
    if not isinstance(d, dict):
        sys.exit("%s is not a JSON object: fix it, then try again" % SETTINGS)
    before = json.dumps(d)
    change(d)
    if json.dumps(d) == before:
        return
    if os.path.exists(SETTINGS) and not os.path.exists(SETTINGS + ".bak-claude-accounts"):
        shutil.copy2(SETTINGS, SETTINGS + ".bak-claude-accounts")
    os.makedirs(os.path.dirname(SETTINGS), mode=0o700, exist_ok=True)
    tmp = SETTINGS + ".tmp-claude-accounts"
    with open(tmp, "w") as f:
        f.write(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    os.chmod(tmp, os.stat(SETTINGS).st_mode & 0o777 if os.path.exists(SETTINGS) else 0o644)
    os.replace(tmp, SETTINGS)


def set_statusline(value, force=False):
    def change(d):
        cur = (d.get("statusLine") or {}).get("command", "")
        if value is None:
            if ours(cur):
                d.pop("statusLine")
        elif cur and not ours(cur) and not force:
            sys.exit("refusing to replace your status line %r (use --force)" % cur)
        else:
            d["statusLine"] = value
    edit_settings(change)


def own_command(args=""):
    return ("%s -I -X utf8 %s %s" % (shlex.quote(status_python()), shlex.quote(os.path.join(REPO, "claude_accounts.py")), args)).strip()


def status_python():
    """A python3 that stays put, for commands saved in settings: the macOS system one stays usable across Command
    Line Tools updates; a virtualenv may be deleted later, so the Python it was made from is used instead."""
    exe = sys.executable
    if sys.prefix != sys.base_prefix:
        exe = getattr(sys, "_base_executable", None) or os.path.join(sys.base_prefix, "bin", "python3")
        if not os.path.exists(exe) or os.path.realpath(exe).startswith(os.path.realpath(sys.prefix) + os.sep):
            sys.exit("no python3 outside this virtualenv was found: deactivate it, then try again")
    if os.path.realpath(exe).startswith(("/Library/Developer/", "/Applications/Xcode")) and os.path.exists("/usr/bin/python3"):
        return "/usr/bin/python3"
    return exe


def install(force=False):
    # Settings first: it is the step that refuses most often, so a refusal leaves nothing half done.
    set_statusline({"type": "command", "command": own_command(), "refreshInterval": REFRESH}, force)
    for _, _, folder in ACCOUNTS:
        if folder:
            os.makedirs(folder, mode=0o700, exist_ok=True)
    os.makedirs(BIN, exist_ok=True)
    os.makedirs(SKILLS, exist_ok=True)
    remove_skills(keep=os.listdir(os.path.join(REPO, "skills")))   # skills this repo no longer has, e.g. old names
    if os.name == "nt":
        windows_install()
    else:
        for name in [a[0] for a in ACCOUNTS[1:]] + ["clam", "claude-accounts"]:
            link(os.path.join(REPO, "bin", name), os.path.join(BIN, name))
        for name in os.listdir(os.path.join(REPO, "skills")):
            link(os.path.join(REPO, "skills", name), os.path.join(SKILLS, name))
    try:   # memory notes on: point the hook at this folder too
        on = "memory hook" in open(SETTINGS).read()
    except OSError:
        on = False
    if on:
        main(["", "memory", "on"])
    main(["", "auto", "refresh"])
    old = os.path.join(HOME, ".claude", "statusline-accounts.py")   # earlier one-file version
    if os.path.isfile(old) and "Claude Code status line: usage bars" in open(old).read():
        os.unlink(old)
    if os.name == "nt" and BIN not in os.environ.get("PATH", "").split(os.pathsep):
        print("%s is not on PATH. In PowerShell, run this once, then open a new terminal:\n  [Environment]::SetEnvironment"
              "Variable('Path', [Environment]::GetEnvironmentVariable('Path','User') + ';%s', 'User')" % (BIN, BIN))
    elif BIN not in os.environ.get("PATH", "").split(os.pathsep):
        rc = "~/.zshrc" if os.environ.get("SHELL", "").endswith("zsh") else "~/.bashrc"
        print("%s is not on PATH. Add this line to %s, then open a new terminal:\n  export PATH=\"$HOME/.local/bin:$PATH\""
              % (BIN, rc))
    print("Installed. Restart open Claude sessions, then run: clam doctor")


MARK = "made by clam"


def launchers(account, name=None):
    """Launcher files for an account's command: {file name: text}. Git Bash / macOS / Linux, plus .cmd on Windows."""
    folder = dict((n, f) for n, _, f in ACCOUNTS)[account]
    name = name or account
    env_sh = "%s='%s' " % (VAR, folder) if folder else "unset %s; " % VAR
    out = {name: "#!/bin/sh\n# %s\n%sexec claude \"$@\"\n" % (MARK, env_sh)}
    if os.name == "nt":
        out[name + ".cmd"] = "@rem %s\r\n@set \"%s=%s\"\r\n@claude %%*\r\n" % (MARK, VAR, folder)
    return out


def own_commands(args):
    """`clam command work cw`: `cw` starts Claude on work. `clam command work`: remove it. claude / claude2 stay."""
    if not args:
        names = display_names().get("_commands", {})
        return print("\n".join("%s  %s" % (c, label_of(a)) for c, a in sorted(names.items())) or "No own commands yet.")
    account, new = pick(args[0], None, time.time()), (args[1] if len(args) > 1 else "")
    d = display_names()
    cmds = d.get("_commands") if isinstance(d.get("_commands"), dict) else {}
    for c, a in list(cmds.items()):   # an account has one own command at a time
        if a == account:
            for f in (c, c + ".cmd"):
                p = os.path.join(BIN, f)
                if os.path.lexists(p) and ours_file(p):
                    os.unlink(p)
            del cmds[c]
    if new:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,29}", new) or new in ("claude", "clam", "claude-accounts") + tuple(
                n for n, _, _ in ACCOUNTS):
            sys.exit("%r cannot be used: lower-case letters, digits and -, not claude, claude2 or clam" % new)
        found = shutil.which(new)
        if found and not ours_file(found):
            sys.exit("%r is already a command on this computer (%s): pick another name" % (new, found))
        os.makedirs(BIN, exist_ok=True)
        for f, text in launchers(account, new).items():
            p = os.path.join(BIN, f)
            with open(p, "w", newline="") as fh:
                fh.write(text)
            os.chmod(p, 0o755)
        cmds[new] = account
    d["_commands"] = cmds
    save_names(d)
    print(("`%s` now starts Claude on %s. `%s` still works too." % (new, label_of(account), account)) if new
          else "Own command for %s removed." % label_of(account))


def windows_install():
    """Windows: symlinks need admin rights, so small launchers (Command Prompt and Git Bash) and copies of the skills.
    The login folder is written as one fixed text into every launcher: a different spelling would be a different login."""
    py = status_python()
    for name in [a[0] for a in ACCOUNTS[1:]] + ["clam", "claude-accounts"]:
        folder = dict((n, f) for n, _, f in ACCOUNTS).get(name)
        if folder:
            sh = "#!/bin/sh\n# %s\n%s='%s' exec claude \"$@\"\n" % (MARK, VAR, folder)
            cmd = "@rem %s\r\n@set \"%s=%s\"\r\n@claude %%*\r\n" % (MARK, VAR, folder)
        else:
            sh = "#!/bin/sh\n# %s\nexec '%s' -I -X utf8 '%s' \"$@\"\n" % (MARK, py, os.path.join(REPO, "claude_accounts.py"))
            cmd = "@rem %s\r\n@\"%s\" -I -X utf8 \"%s\" %%*\r\n" % (MARK, py, os.path.join(REPO, "claude_accounts.py"))
        for path, text in ((os.path.join(BIN, name), sh), (os.path.join(BIN, name + ".cmd"), cmd)):
            if os.path.exists(path) and not ours_file(path):
                sys.exit("refusing to replace %s: not made by this repo" % path)
            with open(path, "w", newline="") as f:
                f.write(text)
    for name in os.listdir(os.path.join(REPO, "skills")):
        dst = os.path.join(SKILLS, name)
        if os.path.exists(dst) and not os.path.exists(os.path.join(dst, "." + MARK.replace(" ", "-"))):
            sys.exit("refusing to replace %s: not made by this repo" % dst)
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(os.path.join(REPO, "skills", name), dst)
        open(os.path.join(dst, "." + MARK.replace(" ", "-")), "w").close()


def remove_skills(keep):
    """Remove the skills this repo put in ~/.claude/skills (links into it, or copies with its mark), except `keep`."""
    for name in os.listdir(SKILLS) if os.path.isdir(SKILLS) else []:
        p = os.path.join(SKILLS, name)
        if name in keep:
            continue
        if os.path.islink(p) and os.path.realpath(p).startswith(os.path.join(REPO, "skills") + os.sep):
            os.unlink(p)
        elif os.path.isdir(p) and os.path.exists(os.path.join(p, "." + MARK.replace(" ", "-"))):
            shutil.rmtree(p)


def ours_file(path):
    if os.path.islink(path):
        return os.path.realpath(path).startswith(REPO)
    try:
        with open(path, errors="replace") as f:
            return MARK in f.read(4096)
    except OSError:
        return False


def uninstall():
    if any(d.startswith("moving-") for d in (os.listdir(STATE) if os.path.isdir(STATE) else [])):
        sys.exit("a move was cut off and its files are still in %s: keep or remove them first" % STATE)
    for name in [a[0] for a in ACCOUNTS[1:]] + ["clam", "claude-accounts"]:
        for p in (os.path.join(BIN, name), os.path.join(BIN, name + ".cmd")):
            if os.path.lexists(p) and ours_file(p):
                os.unlink(p)
    remove_skills(keep=())
    set_statusline(None)
    if os.path.exists(AGENT) or os.path.exists(APP):
        menubar(False)
    main(["", "memory", "off"])
    main(["", "auto", "off"])
    shutil.rmtree(STATE, ignore_errors=True)
    print("Removed commands and status line. Logins kept: second login is Keychain item %r."
          % keychain_service(ACCOUNTS[1][2]))


def queue_move(ident, to, prompt=None, full=False):
    """A chat cannot stop itself halfway through a reply: a separate process does it once the reply ends."""
    subprocess.Popen([sys.executable, "-I", "-X", "utf8", os.path.realpath(__file__), "move", ident, to]
                     + (["--full"] if full else []) + ([prompt] if prompt else []),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, cwd=HOME, env=clean_env())


START_MODEL = "opus"   # clam start: the strong model on the account with the most usage left


def start_chat(args):
    """`clam start [claude options]`: a new chat on the account with the most usage left, on START_MODEL."""
    now = time.time()
    to = pick("best", None, now)
    if not any(a == "--model" or a.startswith("--model=") for a in args):
        args = ["--model", START_MODEL] + args
    folder = dict((n, f) for n, _, f in ACCOUNTS)[to]
    env = {k: v for k, v in os.environ.items() if k != VAR}
    if folder:
        env[VAR] = folder
    used = ", ".join("%s %d%%" % (label_of(n), usage_score(load(n), now)) for n, _, _ in ACCOUNTS)
    sys.stderr.write("clam: starting on %s, the most usage left (%s)\n" % (label_of(to), used))
    exe = shutil.which("claude") or os.path.join(BIN, "claude")
    if os.name == "nt":
        return subprocess.call([exe] + args, env=env)
    os.execve(exe, [exe] + args, env)


def utf8_output():
    """Windows writes to a terminal or pipe in its own character set (cp1252), which has no ▶ or █: use UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        if (getattr(stream, "encoding", "") or "").lower().replace("-", "") != "utf8" and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv):
    utf8_output()
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "sync":   # short for memory sync
        argv, cmd = ["", "memory", "sync"] + argv[2:], "memory"
    if cmd == "probe":
        return probe(argv[2], argv[3])
    if cmd == "switch":
        return switch(argv[2:])
    if cmd in ("route", "ask", "auto"):
        return route_module().main(argv[1:])
    if cmd == "start":
        return start_chat(argv[2:])
    if cmd == "memory":
        sys.path.insert(0, REPO)   # -I leaves the script's own folder out
        sys.modules.setdefault("claude_accounts", sys.modules[__name__])
        import claude_memory
        return claude_memory.main(argv[2:])
    if cmd == "list":
        return print(listing())
    if cmd == "move":   # internal: started by switch
        name = job(argv[2]).get("name")
        try:
            rest = argv[4:]
            full = rest[:1] == ["--full"]
            rest = rest[1:] if full else rest
            ok, msg = move(argv[2], argv[3], rest[0] if rest else None, full)
        except Exception as e:
            ok, msg = False, "move failed: %s" % e
        return moved_notice(argv[2], ok, msg, name)
    if cmd == "status":
        return print(snapshot(time.time()) if "--json" in argv else status(time.time()))
    if cmd == "command":
        return own_commands(argv[2:])
    if cmd == "rename":
        return rename(argv[2:])
    if cmd in ("login", "logout"):
        return auth(cmd, argv[2] if len(argv) > 2 else None)
    if cmd == "menubar":
        return menubar("off" not in argv)
    if cmd == "doctor":
        return doctor("--json" in argv)
    if cmd == "install":
        return install("--force" in argv)
    if cmd == "uninstall":
        return uninstall()
    if cmd in ("-h", "--help", "help"):
        return print(__doc__)
    try:
        print(statusline(sys.stdin, os.environ, time.time()))
    except Exception as e:   # a status line must never break the session
        print("clam: %s" % e)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
