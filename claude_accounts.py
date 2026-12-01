#!/usr/bin/env python3
"""Two Claude Code accounts on one Mac, with one shared ~/.claude.

  claude            personal account (default login)
  claude2           work account (own Keychain login, everything else shared)

  claude-accounts install     link claude2, set the status line
  claude-accounts uninstall   undo install (logins and ~/.claude stay)
  claude-accounts doctor      check that the two logins are still separate
  claude-accounts status      which account this session uses, usage of both
  claude-accounts switch [claude|claude2|personal|work|other|best] [--new] [--print] [--bg] [--session ID]
                              open the other account on a copy of this chat: new terminal window, or a
                              background session when run inside one (or with --bg)
  claude-accounts             status line (reads Claude Code's JSON on stdin)

Usage numbers:
  - active account: `rate_limits` from every reply (exact, no extra request)
  - idle account, or usage from claude.ai web: background probe that runs
    `claude -p /usage` in an isolated config folder, at most every PROBE_EVERY
    seconds per account, and waits BACKOFF seconds after a failure or 429.
  Built-in /usage is not used: it reads one cache in ~/.claude.json that both
  accounts share, so it can show one account's numbers for the other.
"""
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
REPO = os.path.dirname(os.path.realpath(__file__))
WINDOWS = (("5h", "five_hour"), ("7d", "seven_day"))
PROBE_EVERY = 15 * 60   # usage endpoint is rate limited per login; 429 after ~7 calls in 15 min
BACKOFF = 60 * 60       # Claude Code itself waits about an hour after a 429
LIVE_FOR = 120          # data younger than this is shown as "live"
REFRESH = 30            # status line rerun interval (seconds), keeps countdowns and resets current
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


def merge(old, new):
    """Per window: the later window wins; inside one window usage only grows,
    so an idle session with old numbers cannot roll it back."""
    out = {}
    for _, k in WINDOWS:
        c = [w for w in (window(old.get(k)), window(new.get(k))) if w]
        if c:
            out[k] = max(c, key=lambda w: (round(w["resets_at"] / 60), w["used_percentage"]))
    return out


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


def record(name, windows, now, probe_after=None):
    d = load(name)
    out = merge(d, windows)
    out["updated_at"] = max(now, d.get("updated_at", 0)) if windows else d.get("updated_at", 0)
    out["probe_after"] = probe_after if probe_after is not None else d.get("probe_after", 0)
    save(name, out)
    return out


def should_probe(d, now):
    return now - d.get("updated_at", 0) >= PROBE_EVERY and now >= d.get("probe_after", 0)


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
        subprocess.Popen([sys.executable, "-I", os.path.realpath(__file__), "probe", name, p],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, cwd=STATE)
    except OSError:
        os.unlink(p)


def probe(name, lock_path):
    """Fetch one account's usage in an isolated config folder, so the shared cache is not used."""
    now = time.time()
    try:
        record(name, {}, now, probe_after=now + PROBE_EVERY)   # claim the slot before the slow call
        folder = dict((n, f) for n, _, f in ACCOUNTS)[name]
        cfg = os.path.join(STATE, "probe-" + name)
        os.makedirs(cfg, mode=0o700, exist_ok=True)
        claude = shutil.which("claude") or os.path.join(BIN, "claude")
        env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TMPDIR") if k in os.environ}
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
        record(name, got, time.time(), probe_after=None if got else time.time() + BACKOFF)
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
    color = 32 if p < 60 else 33 if p < 85 else 31
    when = time.strftime("%H:%M" if w["resets_at"] - now < 86400 else "%a %d", time.localtime(w["resets_at"]))
    return "%s \033[%dm%s%s %3d%%\033[0m %-6s" % (label, color, "█" * n, "░" * (10 - n), p, when)


def line(name, label, d, is_active, now):
    age = now - d.get("updated_at", 0) if d.get("updated_at") else None
    fresh = "no data yet" if age is None else "live" if age < LIVE_FOR else ago(int(age)) + " ago"
    head = "%s %-7s %-8s" % ("▶" if is_active else " ", name, label)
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
        d = record(name, got, seen_at(data, now)) if name == me and got else load(name)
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
        names[n] = names[label] = n
    target = (target or "other").lower()
    if target == "other":
        return next(n for n, _, _ in ACCOUNTS if n != me)
    if target == "best":
        return min((n for n, _, _ in ACCOUNTS), key=lambda n: (usage_score(loads(n), now), n == me))
    if target not in names:
        sys.exit("unknown account %r: use one of %s, other, best" % (target, ", ".join(sorted(names))))
    return names[target]


def switch_args(target, session, new):
    if target == ACCOUNTS[0][0]:   # default login: drop the variable in case the shell exports it
        args = ["env", "-u", VAR, shutil.which("claude") or os.path.join(BIN, "claude")]
    else:
        args = [os.path.join(BIN, target)]
    if not new:
        args += (["--resume", session] if session else ["--continue"]) + ["--fork-session"]
    return args


def switch_command(target, cwd, session, new):
    return "cd %s && %s" % (shlex.quote(cwd), " ".join(shlex.quote(a) for a in switch_args(target, session, new)))


def start_background(args, cwd):
    """Start the fork as a background session (no terminal needed). Returns its short id or None."""
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "PATH", "LANG", "TERM", "SHELL", "TMPDIR")
           if k in os.environ}   # not the parent session's CLAUDE_* variables
    try:
        r = subprocess.run(args + ["--bg"], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"backgrounded\W+([0-9a-f]{6,})", r.stdout + r.stderr)
    return m.group(1) if m else None


def applescript(term, cmd):
    q = '"%s"' % cmd.replace("\\", "\\\\").replace('"', '\\"')
    if term == "Apple_Terminal":
        return 'tell application "Terminal"\nactivate\ndo script %s\nend tell' % q
    if term == "iTerm.app":
        return ('tell application "iTerm"\nactivate\nif (count of windows) = 0 then\ncreate window with default profile\n'
                'else\ntell current window to create tab with default profile\nend if\n'
                'tell current session of current window to write text %s\nend tell' % q)
    return None


def switch(argv):
    new, other_session = "--new" in argv, "--session" in argv
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if other_session:   # switch another session (run from that session's folder)
        i = argv.index("--session")
        if i + 1 >= len(argv):
            sys.exit("--session needs a session id")
        session = argv.pop(i + 1)
        argv.pop(i)
        if not re.match(r"^[0-9a-f-]{8,36}$", session):
            sys.exit("not a session id: %r" % session)
    target = next((a for a in argv if not a.startswith("--")), "other")
    me, now = active(os.environ), time.time()
    to = pick(target, me, now)
    label = dict((n, l) for n, l, _ in ACCOUNTS)[to]
    if to == me and not other_session:
        return print("Already on %s (%s). Nothing to do." % (to, label))
    cmd = switch_command(to, os.getcwd(), session, new)
    what = "a new chat" if new else "a copy of this chat (the whole chat is sent to that account)"
    background = ("--bg" in argv or os.environ.get("CLAUDE_JOB_DIR")) and session and not new and "--print" not in argv
    if background:   # background session: no terminal to open, so start the fork in the background
        short = start_background(switch_args(to, session, new), os.getcwd())
        if short:
            print("Started %s (%s) as background session %s with %s.\nOpen it with: claude attach %s"
                  "\nThis session is unchanged; stop it with: claude stop <this session id>" % (to, label, short, what, short))
            return print(status(now))
    script = applescript(os.environ.get("TERM_PROGRAM", ""), cmd) if "--print" not in argv and not background else None
    if script and subprocess.run(["osascript", "-e", script], capture_output=True).returncode == 0:
        print("Opened %s (%s) in a new terminal window with %s.\nThis session is unchanged; close it with /exit." % (to, label, what))
    else:
        print("Run this in a terminal to open %s (%s) with %s:\n  %s" % (to, label, what, cmd))
    print(status(now))


def status(now):
    """Plain-text usage of both accounts, this session's account marked."""
    me = active(os.environ)
    out = "\n".join(line(n, l, load(n), n == me, now) for n, l, _ in ACCOUNTS)
    return re.sub(r"\x1b\[[0-9;]*m", "", out)


# ---------- doctor / install ----------

def keychain_service(folder):
    """Keychain item name Claude Code 2.1.x uses for a login folder ("" = default)."""
    return "Claude Code-credentials" + ("-" + hashlib.sha256(folder.encode()).hexdigest()[:8] if folder else "")


def doctor():
    bad = 0

    def say(ok, msg):
        nonlocal bad
        bad += ok == "FAIL"
        print("%-4s %s" % (ok, msg))

    for k in OVERRIDES:
        if os.environ.get(k) is not None:
            say("WARN", "%s is set in this shell; it changes which login both commands use" % k)
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "PATH", "LANG") if k in os.environ}
    orgs = {}
    for name, label, folder in ACCOUNTS:
        try:
            r = subprocess.run([name, "auth", "status"], env=env, capture_output=True, text=True, timeout=60)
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
        elif os.path.exists(plain):   # Linux keeps the login in this file by design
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
    say("OK" if __file__.split("/")[-1] in cmd and REPO in cmd else "WARN", "status line: %s" % (cmd or "not set"))
    for name, _, _ in ACCOUNTS[1:]:
        p = shutil.which(name)
        say("OK" if p and os.path.realpath(p).startswith(REPO) else "WARN", "%s on PATH: %s" % (name, p))
    print("Use the status line for usage. Built-in /usage shares one cache across both accounts.")
    return 1 if bad else 0


def link(src, dst):
    if os.path.islink(dst) and os.path.realpath(dst) == os.path.realpath(src):
        return
    if os.path.lexists(dst):
        old = open(dst, errors="replace").read() if os.path.isfile(dst) else ""
        if 'CLAUDE_SECURESTORAGE_CONFIG_DIR="$HOME/.claude-account2"' not in old:   # not an earlier copy of ours
            sys.exit("refusing to replace %s: not made by this repo" % dst)
        os.replace(dst, dst + ".bak")
    os.symlink(src, dst)


def ours(cmd):
    return "claude_accounts.py" in cmd or "statusline-accounts.py" in cmd


def set_statusline(value, force=False):
    try:
        with open(SETTINGS) as f:
            d = json.load(f)
    except FileNotFoundError:   # new device: Claude Code has not written settings yet
        d = {}
    except ValueError as e:
        sys.exit("cannot read %s (%s): fix it, then run install again" % (SETTINGS, e))
    if not isinstance(d, dict):
        sys.exit("%s is not a JSON object: fix it, then run install again" % SETTINGS)
    cur = (d.get("statusLine") or {}).get("command", "")
    if cur and not ours(cur) and not force:
        sys.exit("refusing to replace your status line %r (use --force)" % cur)
    if value is None:
        if not ours(cur):
            return
        d.pop("statusLine", None)
    else:
        d["statusLine"] = value
    if os.path.exists(SETTINGS) and not os.path.exists(SETTINGS + ".bak-claude-accounts"):
        shutil.copy2(SETTINGS, SETTINGS + ".bak-claude-accounts")
    os.makedirs(os.path.dirname(SETTINGS), mode=0o700, exist_ok=True)
    tmp = SETTINGS + ".tmp-claude-accounts"
    with open(tmp, "w") as f:
        f.write(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
    os.chmod(tmp, os.stat(SETTINGS).st_mode & 0o777 if os.path.exists(SETTINGS) else 0o644)
    os.replace(tmp, SETTINGS)


def status_python():
    """A python3 that stays put: the macOS system one stays usable across Command Line Tools updates,
    a virtualenv may be deleted later."""
    exe = os.path.realpath(sys.executable)
    if exe.startswith(("/Library/Developer/", "/Applications/Xcode")) and os.path.exists("/usr/bin/python3"):
        return "/usr/bin/python3"
    if sys.prefix != sys.base_prefix:
        sys.exit("run install with a python3 outside a virtualenv")
    return sys.executable


def install(force=False):
    # Settings first: it is the step that refuses most often, so a refusal leaves nothing half done.
    py = status_python()
    set_statusline({"type": "command", "command": "%s -I %s" % (py, shlex.quote(os.path.join(REPO, "claude_accounts.py"))),
                    "refreshInterval": REFRESH}, force)
    for _, _, folder in ACCOUNTS:
        if folder:
            os.makedirs(folder, mode=0o700, exist_ok=True)
    os.makedirs(BIN, exist_ok=True)
    for name in [a[0] for a in ACCOUNTS[1:]] + ["claude-accounts"]:
        link(os.path.join(REPO, "bin", name), os.path.join(BIN, name))
    os.makedirs(SKILLS, exist_ok=True)
    link(os.path.join(REPO, "skills", "switch-account"), os.path.join(SKILLS, "switch-account"))
    old = os.path.join(HOME, ".claude", "statusline-accounts.py")   # earlier one-file version
    if os.path.isfile(old) and "Claude Code status line: usage bars" in open(old).read():
        os.unlink(old)
    if BIN not in os.environ.get("PATH", "").split(":"):
        rc = "~/.zshrc" if os.environ.get("SHELL", "").endswith("zsh") else "~/.bashrc"
        print("%s is not on PATH. Add this line to %s, then open a new terminal:\n  export PATH=\"$HOME/.local/bin:$PATH\""
              % (BIN, rc))
    print("Installed. Restart open Claude sessions, then run: claude-accounts doctor")


def uninstall():
    for name in [a[0] for a in ACCOUNTS[1:]] + ["claude-accounts"]:
        p = os.path.join(BIN, name)
        if os.path.islink(p) and os.path.realpath(p).startswith(REPO):
            os.unlink(p)
    p = os.path.join(SKILLS, "switch-account")
    if os.path.islink(p) and os.path.realpath(p).startswith(REPO):
        os.unlink(p)
    set_statusline(None)
    shutil.rmtree(STATE, ignore_errors=True)
    print("Removed commands and status line. Logins kept: second login is Keychain item %r."
          % keychain_service(ACCOUNTS[1][2]))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "probe":
        return probe(argv[2], argv[3])
    if cmd == "switch":
        return switch(argv[2:])
    if cmd == "status":
        return print(status(time.time()))
    if cmd == "doctor":
        return doctor()
    if cmd == "install":
        return install("--force" in argv)
    if cmd == "uninstall":
        return uninstall()
    if cmd in ("-h", "--help", "help"):
        return print(__doc__)
    try:
        print(statusline(sys.stdin, os.environ, time.time()))
    except Exception as e:   # a status line must never break the session
        print("claude-accounts: %s" % e)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
