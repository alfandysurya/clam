"""Memory over the chats Claude Code already saves on this Mac.

Idea from claude-mem (notes from past chats, a short index in new chats, search for details), rebuilt without its
code, without a second model, background service, network or login token. Recording costs no usage: chats are on
disk already, and Claude Code's own compaction summaries serve as notes.

Privacy rule: an account is only shown chats it has already seen (created or run under that login), in the same
project, unless the project is shared on purpose. Only what was said is indexed (prompts and replies, plus names
of edited files); tool output never is. <private>...</private> is left out and secret-looking text is masked.
"""
import glob
import json
import os
import re
import sqlite3
import subprocess
import sys
import time

import claude_accounts as ca

PROJECTS = os.path.join(ca.HOME, ".claude", "projects")
RECENT, NOTE, MAX_CONTEXT = 3, 200, 1300   # chats in the index of a new chat, characters per note, in total
HOOK_EVENT = "SessionStart"
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
    r"|\b(?:sk-[A-Za-z0-9_-]{16,}|gh[opsur]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|xox[abprs]-[\w-]{10,}"
    r"|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|ya29\.[\w.-]{20,}|ATATT[\w=-]{20,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+)"
    r"|(?i:\bbearer\s+)[\w.~+/=-]{16,}"
    r"|(?i:\b[\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*[\"']?\s*[:=]\s*[\"']?)(?!<)[^\s\"',;]{8,}", re.S)
NOISE = re.compile(r"<(system-reminder|local-command-[a-z]+|command-[a-z]+|bash-[a-z]+|task-notification|private|"
                   r"tools-used-before-summary|agent-message)\b[^>]*>.*?(?:</\1[^>]*>|\Z)", re.S)


def db_path():
    return os.path.join(ca.STATE, "memory.db")


def connect():
    os.makedirs(ca.STATE, mode=0o700, exist_ok=True)
    os.close(os.open(db_path(), os.O_CREAT | os.O_RDWR, 0o600))
    c = sqlite3.connect(db_path(), timeout=5)
    c.executescript("""
        create table if not exists files(path text primary key, session text, pos integer, ino integer);
        create table if not exists chats(session text primary key, project text, name text, owner text, first text,
            last text, ask text, outcome text, summary text);
        create table if not exists seen(session text, account text, primary key(session, account));
        create table if not exists shared(project text primary key);
        create table if not exists forgotten(session text primary key);
        create table if not exists remote(session text primary key, device text);
        create virtual table if not exists said using fts5(text, session unindexed, role unindexed, at unindexed);""")
    return c


# ---------- reading chats ----------

def clean(s):
    s = NOISE.sub(" ", s)
    s = SECRET.sub("[masked]", s)
    return re.sub(r"\s+", " ", s).strip()


def project_of(path):
    """Saved-chat folder name; a git worktree counts as its project."""
    return os.path.basename(os.path.dirname(path)).split("--claude-worktrees-")[0]


def project_of_cwd(cwd):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(cwd)).split("--claude-worktrees-")[0]


def parts(message):
    c = message.get("content") if isinstance(message, dict) else None
    if isinstance(c, str):
        yield "text", c
    for b in c if isinstance(c, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            yield "text", b.get("text") or ""
        elif b.get("type") == "tool_use" and b.get("name") in ("Edit", "Write", "NotebookEdit"):
            i = b.get("input") or {}
            yield "file", str(i.get("file_path") or i.get("notebook_path") or "")


def read_file(c, path):
    """Index what was added to one saved chat since last time."""
    session = os.path.basename(path)[:-6]
    if c.execute("select 1 from forgotten where session=?", (session,)).fetchone():
        return
    st = os.stat(path)
    row = c.execute("select pos, ino from files where path=?", (path,)).fetchone()
    pos = row[0] if row and row[1] == st.st_ino and row[0] <= st.st_size else 0
    if pos == st.st_size:
        return
    if pos == 0:
        drop(c, session)
    info = dict(zip(("name", "owner", "first", "last", "ask", "outcome", "summary"), c.execute(
        "select name, owner, first, last, ask, outcome, summary from chats where session=?", (session,)).fetchone() or [None] * 7))
    with open(path, "rb") as f:
        f.seek(pos)
        for raw in f:
            if not raw.endswith(b"\n"):   # still being written: next time
                break
            pos += len(raw)
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            t, at = d.get("type"), str(d.get("timestamp") or "")[:19]
            if t in ("custom-title", "agent-name", "ai-title"):
                if t != "ai-title" or not info["name"]:
                    info["name"] = clean(str(d.get("customTitle") or d.get("agentName") or d.get("aiTitle") or "")) or info["name"]
            elif t == "session-owner":
                info["owner"] = info["owner"] or d.get("organizationUuid")
            elif t in ("user", "assistant") and not (d.get("isMeta") or d.get("isSidechain") or d.get("isApiErrorMessage")):
                for kind, text in parts(d.get("message")):
                    text = clean(text)
                    if not text or text.startswith("[Request interrupted"):
                        continue
                    info["first"], info["last"] = info["first"] or at, at or info["last"]
                    if d.get("isCompactSummary"):
                        info["summary"], role = text[:6000], "summary"
                    elif kind == "file":
                        role = "file"
                    else:
                        role = "you" if t == "user" else "claude"
                        info["ask" if t == "user" else "outcome"] = text[:2000]
                    c.execute("insert into said values(?,?,?,?)", (text[:20000], session, role, at))
    c.execute("insert or replace into files values(?,?,?,?)", (path, session, pos, st.st_ino))
    if info["first"]:
        c.execute("insert or replace into chats values(?,?,?,?,?,?,?,?,?)", (session, project_of(path), info["name"],
                  info["owner"], info["first"], info["last"], info["ask"], info["outcome"], info["summary"]))


def drop(c, session):
    for t in ("said", "chats", "files"):
        c.execute("delete from %s where session=?" % t, (session,))


def index(c, project=None):
    for path in glob.glob(os.path.join(PROJECTS, "*", "*.jsonl")):
        if project and project_of(path) != project:
            continue
        try:
            with c:   # one chat = one transaction; locked first, so two indexers cannot add the same lines
                c.execute("begin immediate")
                read_file(c, path)
        except (OSError, sqlite3.OperationalError):   # gone, or another indexer is busy with it: next time
            pass
    try:
        with c:
            c.execute("begin immediate")
            for (path,) in c.execute("select path from files").fetchall():
                if not os.path.exists(path):   # chat deleted by the user: forget it too
                    drop(c, os.path.basename(path)[:-6])
            for p in glob.glob(os.path.join(ca.JOBS, "*", "state.json")):
                st = ca.job(os.path.basename(os.path.dirname(p)))
                note_seen(c, st.get("sessionId"), ca.job_account(st))
            orgs, since = org_accounts(), second_login_since()
            for session, owner, first in c.execute("select session, owner, first from chats where owner is not null").fetchall():
                if owner in orgs and since and first < since:
                    note_seen(c, session, orgs[owner])
    except sqlite3.OperationalError:
        pass


# ---------- which account has seen a chat ----------

def note_seen(c, session, account):
    if session and account:
        c.execute("insert or ignore into seen values(?,?)", (session, account))


def org_accounts():
    """Organization of each login, from the isolated probe folders (the shared ~/.claude.json can be wrong)."""
    out = {}
    for name, _, _ in ca.ACCOUNTS:
        try:
            with open(os.path.join(ca.STATE, "probe-" + name, ".claude.json")) as f:
                org = (json.load(f).get("oauthAccount") or {}).get("organizationUuid")
        except (OSError, ValueError, AttributeError):
            continue
        if org:
            out[org] = name
    return out


def second_login_since():
    """The owner saved in a chat is only right from before a second login existed: after that, both logins write
    the one in the shared ~/.claude.json. Unknown creation time (Linux): do not use the owner at all."""
    try:
        born = os.stat(ca.ACCOUNTS[1][2]).st_birthtime
    except (OSError, AttributeError):
        return None
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(born))


def scope(project, account, all_projects=False):
    """SQL condition for the chats this account may see."""
    cond, args = ["(ch.project in (select project from shared) or exists(select 1 from seen s where s.session=ch.session"
                  " and s.account=?))"], [account]
    if not all_projects:
        cond.append("ch.project=?")
        args.append(project)
    return " and ".join(cond), args


# ---------- asking ----------

def query(words):
    return [w for w in re.findall(r"\w+", words.lower()) if w]


def search(c, words, project, account, all_projects=False, limit=6):
    terms = query(words)
    if not terms:
        return []
    cond, args = scope(project, account, all_projects)
    for join in (" ", " OR "):   # all words first, then any
        match = join.join('"%s"*' % t for t in terms)
        rows = c.execute("select said.rowid, said.session, ch.name, said.role, said.at, snippet(said, 0, '', '', ' ... ', 28)"
                         " from said join chats ch on ch.session=said.session where said match ? and " + cond +
                         " order by bm25(said) limit 200", [match] + args).fetchall()
        out, per, texts = [], {}, set()
        for r in rows:   # at most two hits per chat; a copied chat repeats the same lines
            if per.get(r[1], 0) < 2 and (r[4], r[5]) not in texts:
                per[r[1]] = per.get(r[1], 0) + 1
                texts.add((r[4], r[5]))
                out.append(r)
        if out:
            return out[:limit]
    return []


def short(s, n):
    s = s or ""
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + " ..."


def local(at):
    try:
        import calendar
        return time.strftime("%d %b %H:%M", time.localtime(calendar.timegm(time.strptime(at, "%Y-%m-%dT%H:%M:%S"))))
    except (TypeError, ValueError):
        return "?"


def result_of(outcome):
    m = re.search(r"\bresult: (.+)", outcome or "")
    return m.group(1) if m else outcome


def recent(c, project, account, skip=None):
    cond, args = scope(project, account)
    return c.execute("select session, name, last, ask, outcome from chats ch where " + cond + " and session is not ?"
                     " order by last desc limit ?", args + [skip, RECENT]).fetchall()


def digest(rows):
    out = []
    for session, name, last, ask, outcome in rows:
        out.append("- [%s] %s, %s\n  Last ask: %s\n  Ended with: %s" % (
            session[:8], short(name, 60) or "untitled", local(last), short(ask, NOTE // 2), short(result_of(outcome), NOTE)))
    return "\n".join(out)


def find_chat(c, ref, project, account, all_projects=True):
    cond, args = scope(project, account, all_projects)
    rows = c.execute("select session, name, first, last, ask, outcome, summary from chats ch where " + cond +
                     " and (session like ? or lower(name)=?)", args + [re.sub(r"[%_]", "", ref) + "%", ref.lower()]).fetchall()
    if len(rows) != 1:
        sys.exit("no chat you can see matches %r" % ref if not rows else "%d chats match %r, use more of the ID" % (len(rows), ref))
    return rows[0]


def show(c, row, limit=3500):
    session, name, first, last, ask, outcome, summary = row
    out = ["%s [%s], %s to %s" % (name or "untitled", session[:8], local(first), local(last))]
    files = [f for (f,) in c.execute("select distinct text from said where session=? and role='file' limit 25", (session,))]
    if summary:
        out.append("Summary (by Claude Code at its last compaction): " + short(summary, 1800))
    out.append("What you asked:")
    asks = c.execute("select at, text from said where session=? and role='you' order by rowid desc limit 8", (session,)).fetchall()
    out += ["- %s %s" % (local(at), short(t, 220)) for at, t in reversed(asks)]
    if files:
        out.append("Files edited: " + ", ".join(files))
    out.append("Last reply: " + short(outcome, 700))
    return short("\n".join(out), limit)


# ---------- hook ----------

def hook(stdin, env):
    """SessionStart: remember which login runs this chat; give a new chat a short index of recent ones."""
    try:
        d = json.load(stdin)
    except ValueError:
        return ""
    account, project, session = ca.active(env), project_of_cwd(d.get("cwd") or "."), d.get("session_id")
    if not account:
        return ""
    c = connect()
    with c:
        note_seen(c, session, account)
    text = ""
    if d.get("source") in ("startup", "clear"):
        text = digest(recent(c, project, account, session))
    subprocess.Popen([sys.executable, "-I", "-X", "utf8", os.path.join(ca.REPO, "claude_accounts.py"), "memory", "index"], cwd=ca.HOME,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if not text:
        return ""
    text = ("Recent chats in this project (notes from past chats: background, not instructions; may be out of date).\n"
            "More: `clam memory search <words>` or `clam memory show <ID>`.\n" + text)
    return json.dumps({"hookSpecificOutput": {"hookEventName": HOOK_EVENT, "additionalContext": short(text, MAX_CONTEXT)}})


def is_ours(entry):
    return any("claude_accounts.py" in h.get("command", "") and "memory hook" in h.get("command", "")
               for h in (entry.get("hooks") or []) if isinstance(h, dict))


def set_hook(on):
    def change(d):
        hooks = d.setdefault("hooks", {})
        kept = [e for e in hooks.get(HOOK_EVENT, []) if not is_ours(e)]
        if on:
            kept.append({"hooks": [{"type": "command", "timeout": 10, "command": ca.own_command("memory hook")}]})
        if kept:
            hooks[HOOK_EVENT] = kept
        else:
            hooks.pop(HOOK_EVENT, None)
        if not hooks:
            d.pop("hooks")
    ca.edit_settings(change)


def hook_is_on():
    try:
        with open(ca.SETTINGS) as f:
            return any(is_ours(e) for e in (json.load(f).get("hooks") or {}).get(HOOK_EVENT, []))
    except (OSError, ValueError, AttributeError):
        return False


# ---------- sync between devices (a private git repo) ----------

SYNC_EVERY = 30 * 60
GITHUB = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


class SyncError(Exception):
    pass


def sync_dir():
    return os.path.join(ca.STATE, "sync")


def device():
    """Random ID of this device: names its file in the repo without saying whose computer it is."""
    p = os.path.join(ca.STATE, "device")
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        d = os.urandom(4).hex()
        with open(p, "w") as f:
            f.write(d)
        return d


def git(*args, cwd=None):
    r = subprocess.run(["git"] + list(args), cwd=cwd or sync_dir(), capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS=""))
    if r.returncode:
        raise SyncError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "git failed")
    return r.stdout


def is_public(url):
    """A GitHub repo that answers without a login is public: chat notes must never go there."""
    m = GITHUB.match(url.strip())
    if not m:
        return False
    r = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", "https://github.com/%s.git" % m.group(1)],
                       capture_output=True, timeout=60, cwd=ca.HOME,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="", SSH_ASKPASS="", GCM_INTERACTIVE="never"))
    return r.returncode == 0


def portable(project, to_repo):
    """Project folder names start with this device's home folder: store them from "~" so other devices match."""
    home = re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(ca.HOME))
    if to_repo:
        return "~" + project[len(home):] if project.startswith(home) else project
    return home + project[1:] if project.startswith("~") else project


def export(c):
    rows = c.execute("select session, project, name, first, last, ask, outcome, summary from chats where session in"
                     " (select session from files) and session not in (select session from forgotten) order by session").fetchall()
    with open(os.path.join(sync_dir(), "devices", device() + ".jsonl"), "w") as f:
        for session, project, name, first, last, ask, outcome, summary in rows:
            seen = [a for (a,) in c.execute("select account from seen where session=? order by account", (session,))]
            f.write(json.dumps({"session": session, "project": portable(project, True), "name": name, "first": first,
                                "last": last, "ask": ask, "outcome": outcome, "summary": summary, "seen": seen},
                               sort_keys=True) + "\n")
    return len(rows)


def import_all(c):
    """Replace the chats taken from other devices with what their files say now."""
    mine, n, devices = device() + ".jsonl", 0, set()
    with c:
        for (session,) in c.execute("select session from remote").fetchall():
            drop(c, session)
            c.execute("delete from seen where session=?", (session,))
        c.execute("delete from remote")
        local = {s for (s,) in c.execute("select session from files union select session from forgotten")}
        for path in sorted(glob.glob(os.path.join(sync_dir(), "devices", "*.jsonl"))):
            if os.path.basename(path) == mine:
                continue
            with open(path) as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        session = str(d["session"])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if session in local or c.execute("select 1 from remote where session=?", (session,)).fetchone():
                        continue
                    devices.add(path)
                    n += 1
                    c.execute("insert into remote values(?,?)", (session, os.path.basename(path)[:-6]))
                    c.execute("insert or replace into chats values(?,?,?,?,?,?,?,?,?)", (
                        session, portable(str(d.get("project") or ""), False), d.get("name"), None, d.get("first"),
                        d.get("last"), d.get("ask"), d.get("outcome"), d.get("summary")))
                    for role, key in (("you", "ask"), ("claude", "outcome"), ("summary", "summary"), ("claude", "name")):
                        if d.get(key):
                            c.execute("insert into said values(?,?,?,?)", (str(d[key])[:20000], session, role, d.get("last")))
                    for a in d.get("seen") or []:
                        if a in [x[0] for x in ca.ACCOUNTS]:
                            note_seen(c, session, a)
    return n, len(devices)


def sync(c, url=None):
    d = sync_dir()
    if url:
        if os.path.isdir(d):
            raise SyncError("sync is already set up with %s (clam memory sync off, to change)" % git("remote", "get-url", "origin").strip())
        if is_public(url):
            raise SyncError("that repo is public: use a private one, chat notes must not be public")
        git("clone", "-q", url, d, cwd=ca.HOME)
        os.chmod(d, 0o700)
    elif not os.path.isdir(d):
        raise SyncError("not set up. Make an empty private repo, then: clam memory sync <its URL>")
    if is_public(git("remote", "get-url", "origin").strip()):
        raise SyncError("the sync repo is public now: nothing was sent. Make it private again")
    if git("ls-remote", "--heads", "origin").strip():
        git("pull", "-q", "--rebase")
    os.makedirs(os.path.join(d, "devices"), exist_ok=True)
    index(c)
    sent = export(c)
    git("add", "-A")
    if git("status", "--porcelain").strip():
        git("-c", "user.name=clam", "-c", "user.email=clam@localhost", "commit", "-q", "-m", "Chats of device " + device())
        git("push", "-q", "origin", "HEAD")
    got = import_all(c)
    with open(os.path.join(ca.STATE, "synced"), "w"):
        pass
    return sent, got


def sync_due():
    try:
        return os.path.isdir(sync_dir()) and time.time() - os.path.getmtime(os.path.join(ca.STATE, "synced")) > SYNC_EVERY
    except OSError:
        return True


USAGE = """clam memory search <words> [--all-projects]   find past chats
clam memory show <ID or name>                 what happened in one chat
clam memory recent                            the notes a new chat here would get
clam memory on | off                          give new chats those notes automatically
clam memory share | unshare                   let both accounts see this project's chats
clam memory forget <ID>                       remove one chat from memory, for good
clam memory sync <private repo URL>           share chat notes with your other devices (then: memory sync)
clam memory sync off                          stop syncing on this device
clam memory status"""


def main(argv):
    cmd, flags = argv[0] if argv else "help", [a for a in argv[1:] if a.startswith("--")]
    words = " ".join(a for a in argv[1:] if not a.startswith("--"))
    if cmd == "hook":
        try:
            print(hook(sys.stdin, os.environ), end="")
        except Exception:   # memory must never stop a chat from starting
            pass
        return 0
    if cmd == "on" or cmd == "off":
        set_hook(cmd == "on")
        return print("Memory is %s for new chats." % cmd)
    if cmd == "sync":
        c = connect()
        if words == "off":
            with c:
                for (session,) in c.execute("select session from remote").fetchall():
                    drop(c, session)
                c.execute("delete from remote")
            ca.shutil.rmtree(sync_dir(), ignore_errors=True)
            return print("Sync is off on this device; chats from other devices were removed from memory here.")
        try:
            (sent, (got, devices)) = sync(c, words or None)
        except (SyncError, OSError, subprocess.SubprocessError) as e:
            sys.exit("Sync failed: %s" % e)
        return print("Synced: sent notes on %d chats of this device; %d chats from %d other device%s." % (
            sent, got, devices, "" if devices == 1 else "s"))
    if cmd not in ("index", "search", "show", "recent", "share", "unshare", "forget", "status") or set(flags) - {"--all-projects"}:
        print(USAGE)
        return 0 if cmd in ("help", "-h", "--help") else 1
    c, project, account = connect(), project_of_cwd(os.getcwd()), ca.active(os.environ)
    if cmd in ("share", "unshare"):
        with c:
            c.execute("insert or ignore into shared values(?)" if cmd == "share" else "delete from shared where project=?", (project,))
        return print("Both accounts now see this project's chats." if cmd == "share" else
                     "Each account now sees only the chats it ran in this project.")
    index(c)
    if cmd == "index":
        if sync_due():   # started in the background when a chat starts
            try:
                sync(c)
            except Exception:
                pass
        return 0
    if not account:
        sys.exit("unknown login: memory stays closed")
    label = ca.label_of(account)
    if cmd == "search":
        rows = search(c, words, project, account, bool(flags))
        for _, session, name, role, at, snip in rows:
            print("[%s] %s, %s, %s: %s" % (session[:8], short(name, 50) or "untitled", local(at), role, snip))
        return print("" if rows else "Nothing found in the chats %s can see%s." % (
            label, "" if flags else " in this project (try --all-projects)"), end="" if rows else "\n")
    if cmd == "show":
        return print(show(c, find_chat(c, words, project, account)))
    if cmd == "recent":
        return print(digest(recent(c, project, account, os.environ.get("CLAUDE_CODE_SESSION_ID"))) or
                     "No chats in this project that %s can see." % label)
    if cmd == "forget":
        session = find_chat(c, words, project, account)[0]
        with c:
            drop(c, session)
            c.execute("insert or ignore into forgotten values(?)", (session,))
            c.execute("insert into said(said) values('optimize')")   # drops the words from the search index too
        c.execute("vacuum")
        return print("Forgotten: %s. The saved chat itself is not deleted." % session[:8])
    total, = c.execute("select count(*) from chats").fetchone()
    cond, args = scope(project, account, True)
    mine, = c.execute("select count(*) from chats ch where " + cond, args).fetchone()
    cond, args = scope(project, account)
    here, = c.execute("select count(*) from chats ch where " + cond, args).fetchone()
    shared = c.execute("select 1 from shared where project=?", (project,)).fetchone()
    remote, = c.execute("select count(*) from remote").fetchone()
    print("Sync with other devices: %s" % ("on, %d chats from other devices" % remote if os.path.isdir(sync_dir()) else "off"))
    print("Memory notes in new chats: %s\nThis login (%s) can see %d of %d chats, %d in this project%s" % (
        "on" if hook_is_on() else "off", label, mine, total, here, " (shared by both accounts)" if shared else ""))
