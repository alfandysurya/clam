"""Run: python3 -I test_claude_accounts.py -v"""
import contextlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_accounts as ca  # noqa: E402

W2 = os.path.join(ca.HOME, ".claude-account2")


def write(p, s):
    with open(p, "w") as f:
        f.write(s)


def read(p):
    with open(p) as f:
        return json.load(f)


def w(p, r):
    return {"used_percentage": p, "resets_at": r}


def put_claude(folder, code):
    """A `claude` command in `folder` that runs this Python code. Windows does not run #! files, so it gets a .cmd."""
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "claude_fake.py" if os.name == "nt" else "claude")
    write(p, "#!%s\n%s" % (sys.executable, code))
    os.chmod(p, 0o755)
    if os.name == "nt":
        write(os.path.join(folder, "claude.cmd"), '@"%s" -I "%s" %%*\n' % (sys.executable, p))


class Base(unittest.TestCase):
    """The real claude is never run: `claude` on PATH and in BIN is a stand-in that fails."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = ca.STATE
        ca.STATE = os.path.join(self.tmp.name, "state")
        blocked = os.path.join(self.tmp.name, "blocked")
        put_claude(blocked, "raise SystemExit(97)\n")
        self.addCleanup(setattr, ca, "BIN", ca.BIN)
        ca.BIN = blocked
        self.addCleanup(os.environ.__setitem__, "PATH", os.environ["PATH"])
        os.environ["PATH"] = blocked + os.pathsep + os.environ["PATH"]

    def tearDown(self):
        ca.STATE = self.old
        self.tmp.cleanup()


class Account(unittest.TestCase):
    def test_active(self):
        self.assertEqual(ca.active({}), "claude")
        self.assertEqual(ca.active({ca.VAR: ""}), "claude")             # empty = default login
        self.assertEqual(ca.active({ca.VAR: W2}), "claude2")
        self.assertEqual(ca.active({ca.VAR: W2 + "/"}), "claude2")      # trailing slash
        self.assertEqual(ca.active({ca.VAR: "~/.claude-account2"}), "claude2")
        self.assertIsNone(ca.active({ca.VAR: "/tmp/elsewhere"}))       # unknown login folder

    def test_keychain_name_matches_claude_code(self):
        # Format seen with Claude Code 2.1.333: "-" + first 8 hex of sha256(login folder).
        self.assertEqual(ca.keychain_service(""), "Claude Code-credentials")
        self.assertRegex(ca.keychain_service(W2), r"^Claude Code-credentials-[0-9a-f]{8}$")


class Merge(unittest.TestCase):
    def one(self, old, new, others=(), now=1000):
        k = "five_hour"
        out, rej = ca.merge_live({k: old} if old else {}, {k: new}, [{k: o} for o in others], now)
        return out.get(k), rej

    def test_rules(self):
        self.assertEqual(self.one(w(40, 6000), w(30, 6000)), (w(40, 6000), False))     # idle session: no rollback
        self.assertEqual(self.one(w(40, 6000), w(41, 6010)), (w(41, 6010), False))     # same window, jitter
        self.assertEqual(self.one(w(90, 900), w(2, 60000)), (w(2, 60000), False))      # ours ended: new window
        self.assertEqual(self.one(w(2, 60000), w(90, 6000)), (w(2, 60000), True))      # stale session
        self.assertEqual(self.one(w(69, 6000), w(11, 90000)), (w(69, 6000), True))     # other login's later window
        self.assertEqual(self.one(None, w(11, 90000), [w(11, 90000)]), (None, True))   # really the other account's
        self.assertEqual(self.one(w(90, 900), w(11, 90000), [w(9, 90030)]), (None, True))
        self.assertEqual(self.one(w(5, 90000), w(6, 90000), [w(9, 90000)]), (w(6, 90000), False))   # same reset by chance
        self.assertEqual(self.one(None, w(50, 900)), (None, True))                      # already over

    def test_other_logins_payload_rejected_when_5h_resets_match(self):
        # Seen 2026-12-02: both 5h windows reset at 13:30; a just-moved chat reported personal's numbers on work.
        T, now = 50000, 1000
        personal = {"five_hour": w(62, T), "seven_day": w(37, 900000)}
        work = {"five_hour": w(16, T + 0.3), "seven_day": w(75, 200000)}
        out, rej = ca.merge_live(work, personal, [personal], now)
        self.assertTrue(rej)
        self.assertEqual(out, work)                                     # its 7d gives it away: all of it dropped
        out, rej = ca.merge_live(work, {"five_hour": w(20, T), "seven_day": w(76, 200000)}, [personal], now)
        self.assertFalse(rej)                                           # work's own payload still counts
        self.assertEqual((out["five_hour"]["used_percentage"], out["seven_day"]["used_percentage"]), (20, 76))

    def test_own_payload_kept_when_5h_resets_match_the_other_login(self):
        # Seen 2026-12-02 on Windows: both 5h windows reset at 11:40 UTC; personal had no 5h saved yet, so its own
        # 5h looked like work's, the whole payload was dropped, and personal showed "5h --" and "no data yet".
        T, now = 50000, 1000
        work = {"five_hour": w(0, T - 0.4), "seven_day": w(77, 200000)}
        mine = {"five_hour": w(17, T), "seven_day": w(42, 900000)}
        out, rej = ca.merge_live({"seven_day": w(41, 900000)}, mine, [work], now)
        self.assertFalse(rej)
        self.assertEqual(out, mine)                                     # its 7d is ours: the 5h is ours too
        out, rej = ca.merge_live({}, mine, [work], now)
        self.assertFalse(rej)                                           # nothing saved yet: 7d is not work's either
        self.assertEqual(out, mine)
        moved = {"five_hour": w(0, T), "seven_day": w(77, 200000)}      # a chat just moved here, still on work's numbers
        out, rej = ca.merge_live({"seven_day": w(41, 900000)}, moved, [work], now)
        self.assertTrue(rej)
        self.assertEqual(out, {"seven_day": w(41, 900000)})
        out, rej = ca.merge_live({"seven_day": w(41, 900000)}, moved, [{"seven_day": w(77, 200000)}], now)
        self.assertTrue(rej)                                            # work's 5h unknown: its 7d still gives it away

    def test_bad_input(self):
        for bad in (None, 5, "x", {}, {"used_percentage": None, "resets_at": 1},
                    {"used_percentage": True, "resets_at": 1}, {"used_percentage": 1}):
            self.assertEqual(ca.merge_live({}, {"five_hour": bad}, [], 0), ({}, False))


class UsageCache(unittest.TestCase):
    CFG = {"cachedUsageUtilization": {"fetchedAtMs": 2000, "utilization": {
        "five_hour": {"utilization": 33, "resets_at": "2026-12-01T07:30:00.057704+00:00"},
        "seven_day": {"utilization": None, "resets_at": None}}}}

    def test_parse(self):
        got = ca.from_usage_cache(self.CFG, 1000)
        self.assertEqual(got["five_hour"]["used_percentage"], 33)
        self.assertAlmostEqual(got["five_hour"]["resets_at"], 1796110200.057704, places=3)
        self.assertNotIn("seven_day", got)                         # null window skipped
        z = json.loads(json.dumps(self.CFG).replace("+00:00", "Z"))
        self.assertIn("five_hour", ca.from_usage_cache(z, 1000))   # Z suffix (Python 3.9)

    def test_old_or_missing_cache_ignored(self):
        self.assertEqual(ca.from_usage_cache(self.CFG, 3000), {})   # fetched before the probe started
        self.assertEqual(ca.from_usage_cache({}, 0), {})
        self.assertEqual(ca.from_usage_cache({"cachedUsageUtilization": {"fetchedAtMs": "x"}}, 0), {})


class Render(Base):
    def test_lines(self):
        now = 1000.0
        s = ca.statusline(io.StringIO(json.dumps({"rate_limits": {"five_hour": w(26, now + 600),
                                                                   "seven_day": w(100, now + 9e5)}})),
                          {ca.VAR: W2}, now, probes=False)
        first, second = s.split("\n")
        self.assertIn("▶ claude2", first)                         # active account first
        self.assertIn(" 26%", first)
        self.assertIn("█" * 10, first)                            # 100% full bar
        self.assertIn("live", first)
        self.assertIn("no data yet", second)
        self.assertNotIn("▶", second)

    def test_expired_stale_and_garbage(self):
        now = 10000.0
        ca.save("claude", {"five_hour": w(90, now - 1), "seven_day": w(5, now + 3600), "updated_at": now - 7200})
        s = ca.statusline(io.StringIO("not json"), {}, now, probes=False)
        self.assertIn("5h  new window", s)
        self.assertIn("2h ago", s)
        self.assertIn("claude2", s)
        u = ca.statusline(io.StringIO("{}"), {ca.VAR: "/tmp/x"}, now, probes=False)
        self.assertIn("unknown account", u)
        self.assertEqual(u.count("▶"), 1)                         # no known account marked active

    def test_live_data_saved_private(self):
        ca.statusline(io.StringIO(json.dumps({"rate_limits": {"five_hour": w(3, 5000)}})), {}, 100, probes=False)
        self.assertEqual(ca.load("claude")["five_hour"], w(3, 5000))
        self.assertEqual(stat.S_IMODE(os.stat(ca.STATE).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(ca.STATE, "claude.json")).st_mode), 0o600)

    def test_idle_session_rerun_is_not_fresh(self):
        tr = os.path.join(self.tmp.name, "t.jsonl")
        write(tr, "")
        os.utime(tr, (5000, 5000))                                 # last reply long ago
        inp = json.dumps({"transcript_path": tr, "rate_limits": {"five_hour": w(3, 9e9)}})
        ca.statusline(io.StringIO(inp), {}, 9000, probes=False)
        self.assertEqual(ca.load("claude")["updated_at"], 5000)
        self.assertTrue(ca.should_probe(ca.load("claude"), 9000))
        self.assertIn("1h ago", ca.statusline(io.StringIO(inp), {}, 9000, probes=False))
        ca.save("claude", {"updated_at": 8000})                    # newer probe result is not rolled back
        ca.statusline(io.StringIO(inp), {}, 9000, probes=False)
        self.assertEqual(ca.load("claude")["updated_at"], 8000)

    def test_moved_session_cannot_leak_other_login(self):
        now = 1000
        ca.save("claude", {"seven_day": w(11, 90000), "updated_at": now})
        ca.save("claude2", {"seven_day": w(69, 50000), "updated_at": 5, "probe_after": 7, "probed_at": 5})
        inp = json.dumps({"rate_limits": {"seven_day": w(11, 90000)}})
        self.assertIn(" 69%", ca.statusline(io.StringIO(inp), {ca.VAR: W2}, now, probes=False))
        self.assertEqual(ca.load("claude2")["updated_at"], 5)      # not marked fresh, so the probe still runs
        ca.record_probe("claude2", {"seven_day": w(3, 70000)}, now, 9)
        self.assertEqual(ca.load("claude2")["seven_day"], w(3, 70000))   # probe replaces

    def test_corrupt_state_file(self):
        os.makedirs(ca.STATE)
        write(os.path.join(ca.STATE, "claude.json"), "[1,2")
        self.assertIn("no data yet", ca.statusline(io.StringIO("{}"), {}, 1, probes=False))


class Probe(Base):
    def test_schedule(self):
        now = 100000
        self.assertTrue(ca.should_probe({}, now))
        self.assertFalse(ca.should_probe({"updated_at": now - 60, "probed_at": now}, now))   # fresh
        self.assertFalse(ca.should_probe({"updated_at": 0, "probe_after": now + 1}, now))    # backoff
        self.assertTrue(ca.should_probe({"updated_at": now - ca.PROBE_EVERY}, now))
        self.assertFalse(ca.should_probe({"updated_at": now, "probed_at": now - 60}, now))
        self.assertTrue(ca.should_probe({"updated_at": now, "probed_at": now - ca.VERIFY_EVERY}, now))

    def test_lock(self):
        os.makedirs(ca.STATE)
        p = ca.lock("claude", time.time())
        self.assertTrue(p)
        self.assertIsNone(ca.lock("claude", time.time()))                                     # held
        self.assertTrue(ca.lock("claude", time.time() + 121))                                 # stale

    def fake_claude(self, code):
        d = os.path.join(self.tmp.name, "bin")
        put_claude(d, code)
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]

    def test_probe_success_uses_isolated_folder(self):
        reset = "2099-01-01T00:00:00+00:00"
        self.fake_claude(
            "import json, os, sys, time\n"
            "cfg = os.environ['CLAUDE_CONFIG_DIR']\n"
            "if os.environ.get('CLAUDE_SECURESTORAGE_CONFIG_DIR') != %r: sys.exit(3)\n"
            "if not os.path.samefile(os.getcwd(), cfg): sys.exit(4)\n"
            "json.dump({'cachedUsageUtilization': {'fetchedAtMs': time.time() * 1000, 'utilization': {'five_hour':\n"
            "    {'utilization': 7, 'resets_at': %r}}}}, open(os.path.join(cfg, '.claude.json'), 'w'))\n" % (W2, reset))
        os.makedirs(ca.STATE)
        ca.probe("claude2", ca.lock("claude2", time.time()))
        d = ca.load("claude2")
        self.assertEqual(d["five_hour"]["used_percentage"], 7)
        self.assertLess(time.time() - d["updated_at"], 5)
        self.assertFalse(os.path.exists(os.path.join(ca.STATE, ".probe-claude2.lock")))     # lock released

    def test_probe_failure_backs_off(self):
        self.fake_claude("raise SystemExit(1)\n")
        os.makedirs(ca.STATE)
        ca.save("claude", {"five_hour": w(50, 9e9), "updated_at": 5})
        ca.probe("claude", ca.lock("claude", time.time()))
        d = ca.load("claude")
        self.assertEqual(d["five_hour"], w(50, 9e9))                                          # old data kept
        self.assertEqual(d["updated_at"], 5)                                                  # not marked fresh
        self.assertGreater(d["probe_after"], time.time() + ca.BACKOFF - 10)
        self.assertFalse(ca.should_probe(d, time.time()))


class Windows(Base):
    """Plain assertions on every platform; the failures they guard against happen on Windows."""
    def test_started_claude_gets_what_windows_needs_and_not_the_parent_session(self):
        seen = os.path.join(self.tmp.name, "seen.json")
        put_claude(os.path.join(self.tmp.name, "bin"),
                   "import json, os\njson.dump(dict(os.environ), open(%r, 'w'))\nprint('{}')\n" % seen)
        ca.BIN = os.path.join(self.tmp.name, "bin")
        bin_dir = ca.BIN
        for k, v in (("SYSTEMROOT", os.environ.get("SYSTEMROOT", "C:\\Windows")), ("USERPROFILE", ca.HOME),
                     ("CLAUDE_CODE_SESSION_ID", "parent")):
            old = os.environ.get(k)
            self.addCleanup(lambda k=k, o=old: os.environ.pop(k, None) if o is None else os.environ.__setitem__(k, o))
            os.environ[k] = v
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ["PATH"]
        os.makedirs(ca.STATE)
        starts = {"cli": lambda: ca.cli(["agents"]), "probe": lambda: ca.probe("claude", ca.lock("claude", time.time())),
                  "doctor": lambda: ca.doctor(as_json=True)}
        for name, go in starts.items():
            with self.subTest(name), contextlib.redirect_stdout(io.StringIO()):
                if os.path.exists(seen):
                    os.unlink(seen)
                go()
                env = {k.upper(): v for k, v in read(seen).items()}
                self.assertEqual(env.get("SYSTEMROOT"), os.environ["SYSTEMROOT"])
                self.assertEqual(env.get("USERPROFILE"), ca.HOME)
                self.assertNotEqual(env.get("CLAUDE_CODE_SESSION_ID"), "parent")

    def run_saved(self, args, stdin=""):
        """Run the command clam saves in settings, in an empty home folder. Returns (exit code, output bytes)."""
        import shlex
        import subprocess
        home = os.path.join(self.tmp.name, "home")
        os.makedirs(os.path.join(home, ".claude"), exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k not in ca.OVERRIDES}   # also from inside a work chat
        env.update(HOME=home, USERPROFILE=home)
        r = subprocess.run(shlex.split(ca.own_command(args)), input=stdin.encode("utf-8"), stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, env=env, timeout=60)
        return r.returncode, r.stdout

    def test_status_prints_the_account_mark(self):
        code, out = self.run_saved("status")
        self.assertEqual(code, 0, out)
        self.assertIn("▶", out.decode("utf-8"))

    def test_settings_keep_non_ascii_text(self):
        home = os.path.join(self.tmp.name, "home", ".claude")
        os.makedirs(home)
        p = os.path.join(home, "settings.json")
        with open(p, "wb") as f:
            f.write('{"note": "say “hi” – ▶"}'.encode("utf-8"))      # the bytes of ” are not valid in cp1252
        code, out = self.run_saved("auto on")
        self.assertEqual(code, 0, out)
        with open(p, "rb") as f:
            d = json.loads(f.read().decode("utf-8"))
        self.assertEqual(d["note"], "say “hi” – ▶")
        self.assertIn("Stop", d["hooks"])

    def test_chat_name_of_any_language_is_read(self):
        d = os.path.join(self.tmp.name, "bin")
        put_claude(d, r"import sys; sys.stdout.buffer.write('[{\"id\": \"a1\", \"kind\": \"background\", "
                      r"\"name\": \"\u201d\u65e5\u672c\"}]'.encode('utf-8'))" + "\n")
        os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
        self.assertEqual([s["name"] for s in ca.sessions()], ["”日本"])


class Settings(Base):
    def test_install_settings_keeps_other_keys_and_foreign_statusline(self):
        p = os.path.join(self.tmp.name, "settings.json")
        old, ca.SETTINGS = ca.SETTINGS, p
        self.addCleanup(setattr, ca, "SETTINGS", old)
        write(p, json.dumps({"theme": "dark", "statusLine": {"type": "command", "command": "other.sh"}}))
        with self.assertRaises(SystemExit):
            ca.set_statusline({"type": "command", "command": "x/claude_accounts.py"})
        ca.set_statusline({"type": "command", "command": "x/claude_accounts.py"}, force=True)
        self.assertEqual(read(p)["theme"], "dark")
        ca.set_statusline(None)
        self.assertEqual(read(p), {"theme": "dark"})
        self.assertTrue(os.path.exists(p + ".bak-claude-accounts"))

    def test_new_device_without_settings(self):
        p = os.path.join(self.tmp.name, "fresh", ".claude", "settings.json")
        old, ca.SETTINGS = ca.SETTINGS, p
        self.addCleanup(setattr, ca, "SETTINGS", old)
        ca.set_statusline({"type": "command", "command": "x/claude_accounts.py"})
        self.assertEqual(read(p), {"statusLine": {"type": "command", "command": "x/claude_accounts.py"}})
        write(p, "{broken")
        with self.assertRaises(SystemExit):
            ca.set_statusline({"type": "command", "command": "x/claude_accounts.py"})
        with open(p) as f:
            self.assertEqual(f.read(), "{broken")                    # untouched


class SavedPython(Base):
    def test_virtualenv_is_never_saved(self):
        import subprocess
        import venv
        v = os.path.join(os.path.realpath(self.tmp.name), "venv")
        venv.create(v, symlinks=True, with_pip=False)
        code = "import sys; sys.path.insert(0, %r); import claude_accounts as ca; print(ca.status_python())" % ca.REPO
        got = subprocess.run([os.path.join(v, "bin", "python3"), "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertFalse(got.stdout.strip().startswith(v))
        self.assertTrue(os.path.exists(got.stdout.strip()))


class Switch(Base):
    def test_pick(self):
        now = 1000
        self.assertEqual(ca.pick("other", "claude", now), "claude2")
        self.assertEqual(ca.pick("", "claude2", now), "claude")
        self.assertEqual(ca.pick("other", None, now), "claude")              # unknown login folder
        self.assertEqual(ca.pick("Work", "claude", now), "claude2")
        self.assertEqual(ca.pick("personal", "claude2", now), "claude")
        self.assertEqual(ca.pick("claude2", "claude", now), "claude2")
        with self.assertRaises(SystemExit):
            ca.pick("bogus", "claude", now)

    def test_pick_best(self):
        now = 1000
        u = {"claude": {"five_hour": w(90, 5000)}, "claude2": {"five_hour": w(30, 5000), "seven_day": w(40, 9e9)}}
        self.assertEqual(ca.pick("best", "claude", now, u.get), "claude2")
        u["claude"]["five_hour"] = w(90, 500)                                  # window over: counts as 0
        self.assertEqual(ca.pick("best", "claude2", now, u.get), "claude")
        self.assertEqual(ca.pick("best", "claude", now, {}.get), "claude2")   # no data: prefer moving


FAKE = r"""
import json, os, shutil, sys
root, a = os.environ["HOME"], sys.argv[1:]
db = os.path.join(root, "db.json")
d = json.load(open(db))
open(os.path.join(root, "calls"), "a").write(json.dumps([a, os.environ.get("CLAUDE_SECURESTORAGE_CONFIG_DIR"),
                                                           os.environ.get("CLAUDE_CODE_SESSION_ID")]) + "\n")
def save(): json.dump(d, open(db, "w"))
if a[0] == "agents":
    print(json.dumps(d["list"]))
elif a[0] == "stop":
    for s in d["list"]:
        if s["id"] == a[1] and d["mode"] != "nostop": s["pid"] = None; s["status"] = None
    save()
elif a[0] == "rm" and d["mode"] != "norm":
    st = json.load(open(os.path.join(root, "jobs", a[1], "state.json")))
    if st.get("worktreePath"): shutil.rmtree(st["worktreePath"])
    d["list"] = [s for s in d["list"] if s["id"] != a[1]]; save()
    shutil.rmtree(os.path.join(root, "jobs", a[1]))
elif a[0] == "-p":   # /compact: the transcript gets a compact boundary
    t = os.path.join(root, "projects", "".join(c if c.isalnum() else "-" for c in os.getcwd()), a[a.index("--resume") + 1] + ".jsonl")
    if d["mode"] != "nocompact":
        open(t, "a").write(json.dumps({"type": "system", "subtype": "compact_boundary", "timestamp": "2026-01-01T00:00:00.000Z",
                                       "compactMetadata": {"postTokens": 16000}}) + "\n")
elif a[0] == "--bg":
    sid = a[a.index("--resume") + 1]
    folder = os.environ.get("CLAUDE_SECURESTORAGE_CONFIG_DIR")
    if d["mode"] == "dead" or (d["mode"] == "nowork" and folder): sys.exit("login failed")
    short = sid[:8]
    assert d["mode"] == "norm" or os.path.isfile(os.path.join(root, "jobs", short, "tmp", "keep"))
    if d["mode"] != "norm":
        d["list"].append({"id": short, "sessionId": sid, "kind": "background", "cwd": root, "name": "My chat", "status": "idle", "pid": 2})
        json.dump({"providerEnv": {"CLAUDE_SECURESTORAGE_CONFIG_DIR": folder} if folder else {}},
                  open(os.path.join(root, "jobs", short, "state.json"), "w")); save()
    print("backgrounded \xb7 " + short)
"""


class Move(Base):
    ID, SID = "aaaa1111", "aaaa1111-2222"

    def setUp(self):
        super().setUp()
        self.root = os.path.realpath(self.tmp.name)
        os.makedirs(os.path.join(self.root, "bin"))
        os.makedirs(os.path.join(self.root, "jobs", self.ID, "tmp"))
        put_claude(os.path.join(self.root, "bin"), FAKE)
        write(os.path.join(self.root, "jobs", self.ID, "tmp", "keep"), "data")
        for target, name, val in ((ca, "JOBS", os.path.join(self.root, "jobs")),
                                  (ca, "PROJECTS", os.path.join(self.root, "projects")), (ca.time, "sleep", lambda s: None)):
            self.addCleanup(setattr, target, name, getattr(target, name))
            setattr(target, name, val)
        for k, v in {"HOME": self.root, "PATH": os.pathsep.join([os.path.join(self.root, "bin"), "/usr/bin", "/bin"]), "CLAUDE_JOB_DIR": None,
                     "CLAUDE_CODE_SESSION_ID": "parent", ca.VAR: None}.items():
            old = os.environ.get(k)
            self.addCleanup(lambda k=k, o=old: os.environ.pop(k, None) if o is None else os.environ.__setitem__(k, o))
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.setup()

    def setup(self, mode="ok", status="idle", **state):
        st = {"name": "My chat", "providerEnv": {}, "inFlight": {"tasks": 0, "queued": 0},
              "respawnFlags": ["--permission-mode", "auto", "-n", "Old name", "--model", "opus"]}
        st.update(state)
        write(os.path.join(self.root, "jobs", self.ID, "state.json"), json.dumps(st))
        write(os.path.join(self.root, "db.json"), json.dumps({"mode": mode, "list": [
            {"id": self.ID, "sessionId": self.SID, "kind": "background", "cwd": self.root, "name": "My chat", "status": status, "pid": 1}]}))
        write(os.path.join(self.root, "calls"), "")

    def calls(self):
        with open(os.path.join(self.root, "calls")) as f:
            return [c for c in map(json.loads, f) if c[0][0] != "agents"]

    def unharmed(self):
        self.assertTrue(os.path.isfile(os.path.join(self.root, "jobs", self.ID, "tmp", "keep")))
        self.assertFalse(os.path.isdir(os.path.join(ca.STATE, "moving-" + self.ID)))

    def run_switch(self, *argv):
        out, old = io.StringIO(), sys.stdout
        sys.stdout = out
        try:
            ca.switch(list(argv))
        finally:
            sys.stdout = old
        return out.getvalue()

    def test_moves_same_chat_and_keeps_files_and_options(self):
        self.assertEqual(ca.move(self.ID, "claude2", "-push it"), (True, "moved to work"))
        c = self.calls()
        self.assertEqual([x[0][0] for x in c], ["stop", "rm", "--bg"])
        self.assertEqual(c[2][0], ["--bg", "--resume", self.SID, "--permission-mode", "auto", "--model", "opus", "-n", "My chat",
                                   "--", "-push it"])
        self.assertEqual(c[2][1], W2)
        self.assertIsNone(c[2][2])                                  # parent session's variables are not passed on
        self.assertEqual(len(ca.sessions()), 1)                     # no copy
        self.assertEqual(ca.job_account(ca.job(self.ID)), "claude2")
        self.unharmed()
        self.assertEqual(ca.move(self.ID, "claude2"), (True, "already on work"))
        self.assertEqual(ca.move(self.ID, "claude"), (True, "moved to personal"))
        self.assertIsNone(self.calls()[-1][1])

    def chat(self, tokens, minutes_ago):
        d = os.path.join(self.root, "projects", re.sub(r"[^A-Za-z0-9]", "-", self.root))
        os.makedirs(d, exist_ok=True)
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - minutes_ago * 60))
        write(os.path.join(d, self.SID + ".jsonl"), json.dumps({"type": "assistant", "timestamp": ts, "message": {
            "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": tokens - 1002}}}) + "\n")

    def test_long_chat_is_compacted_on_the_old_login_first(self):
        self.chat(289000, 2)
        self.assertEqual(ca.move(self.ID, "claude2"), (True, "moved to work, history of 289k tokens summarized first"))
        c = self.calls()
        self.assertEqual([x[0][0] for x in c], ["stop", "-p", "rm", "--bg"])
        self.assertEqual(c[1][0][-1], "/compact")
        self.assertIsNone(c[1][1])                                  # on the old login, where the cache is warm
        self.unharmed()

    def test_no_compaction_when_short_old_full_or_failed(self):
        for tokens, ago, full, mode in ((90000, 2, False, "ok"), (289000, 90, False, "ok"),
                                        (289000, 2, True, "ok"), (289000, 2, False, "nocompact")):
            self.setup(mode=mode)
            self.chat(tokens, ago)
            self.assertEqual(ca.move(self.ID, "claude2", None, full), (True, "moved to work"))
            self.assertEqual([x[0][0] for x in self.calls()], ["stop"] + (["-p"] if mode == "nocompact" else []) + ["rm", "--bg"])

    def test_failed_start_is_put_back(self):
        self.setup(mode="nowork")
        ok, msg = ca.move(self.ID, "claude2")
        self.assertFalse(ok)
        self.assertIn("put back on personal", msg)
        self.assertEqual(ca.job_account(ca.job(self.ID)), "claude")
        self.unharmed()

    def test_total_failure_keeps_files_and_tells_how_to_resume(self):
        self.setup(mode="dead")
        ok, msg = ca.move(self.ID, "claude2")
        self.assertFalse(ok)
        self.assertIn("claude --resume " + self.SID, msg)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "jobs", self.ID, "tmp", "keep")))
        self.assertTrue(os.path.isfile(os.path.join(ca.STATE, "moving-" + self.ID, "state.json")))   # doctor reports it

    def test_stop_or_rm_refused_changes_nothing(self):
        for mode in ("nostop", "norm"):
            self.setup(mode=mode)
            wait = ca.wait_until
            ca.wait_until = lambda t, s, step=2: wait(t, min(s, 1), step)
            try:
                self.assertFalse(ca.move(self.ID, "claude2")[0])
            finally:
                ca.wait_until = wait
            self.assertEqual(ca.job_account(ca.job(self.ID)), "claude")
            self.unharmed()

    def test_refusals_run_nothing(self):
        for kw, why in (({"providerEnv": {ca.VAR: "/elsewhere"}}, "not in claude_accounts"),
                        ({"status": "busy"}, "busy"), ({"inFlight": {"tasks": 1}}, "busy")):
            self.setup(**kw)
            with self.assertRaises(SystemExit) as e:
                self.run_switch("work", "--session", self.ID)
            self.assertIn(why, str(e.exception))
            self.assertEqual(self.calls(), [])
        for bad in (["work", "--bogus"], ["work", "extra"], ["work", "--session"], ["work", "--session", "nope"], ["bogus"]):
            self.setup()
            with self.assertRaises(SystemExit):
                self.run_switch(*bad)
            self.assertEqual(self.calls(), [])

    def worktree(self, **kw):
        wt = os.path.join(self.root, "wt")
        os.makedirs(wt, exist_ok=True)
        write(os.path.join(wt, "work"), "uncommitted")
        self.setup(worktreePath=wt, worktreeBranch="b", **kw)
        d = os.path.join(self.root, "projects", re.sub(r"[^A-Za-z0-9]", "-", wt))
        os.makedirs(d, exist_ok=True)
        write(os.path.join(d, self.SID + ".jsonl"), "")
        return wt

    def test_worktree_survives(self):
        wt = self.worktree()
        s = ca.sessions()[0]
        self.assertEqual(ca.folder_of(s, ca.job(self.ID)), wt)       # resumed where the conversation is saved
        self.assertEqual(ca.folder_of(s, {"worktreePath": "/gone"}), self.root)
        self.assertEqual(ca.move(self.ID, "claude2"), (True, "moved to work"))
        self.assertTrue(os.path.isfile(os.path.join(wt, "work")))
        self.unharmed()

    def test_worktree_kept_when_not_released(self):
        wt = self.worktree(mode="norm")
        self.assertFalse(ca.move(self.ID, "claude2")[0])
        self.assertEqual(ca.job(self.ID)["worktreePath"], wt)        # saved state is as before
        self.worktree()
        old, ca.release_worktree = ca.release_worktree, lambda p: False
        self.addCleanup(setattr, ca, "release_worktree", old)
        self.assertFalse(ca.move(self.ID, "claude2")[0])
        self.assertNotIn("rm", [c[0][0] for c in self.calls()])      # never rm while the state names a worktree
        self.assertTrue(os.path.isfile(os.path.join(wt, "work")))
        self.unharmed()

    def cleared(self, sid="bbbb2222-3333"):
        with open(os.path.join(self.root, "db.json")) as f:
            d = json.load(f)
        d["list"][0]["sessionId"] = sid
        write(os.path.join(self.root, "db.json"), json.dumps(d))

    def test_cleared_chat_gets_new_id_and_old_paths_work(self):
        self.cleared()
        self.assertIn("moved to work, new ID bbbb2222", self.run_switch("work", "--session", self.ID))
        self.assertEqual([s["id"] for s in ca.sessions()], ["bbbb2222"])
        for i in (self.ID, "bbbb2222"):
            self.assertTrue(os.path.isfile(os.path.join(self.root, "jobs", i, "tmp", "keep")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "jobs", self.ID, "state.json")))
        self.assertEqual(ca.move("bbbb2222", "claude"), (True, "moved to personal"))
        self.unharmed()                                              # the old path still works after a second move

    def test_cleared_chat_in_a_worktree(self):
        wt = self.worktree()
        self.cleared()
        self.assertEqual(ca.move(self.ID, "claude2"), (True, "moved to work, new ID bbbb2222"))
        self.assertTrue(os.path.isfile(os.path.join(wt, "work")))

    def test_cleared_chat_refused_when_id_is_taken(self):
        self.cleared()
        os.makedirs(os.path.join(self.root, "jobs", "bbbb2222"))
        write(os.path.join(self.root, "jobs", "bbbb2222", "state.json"), '{"name": "other"}')
        with self.assertRaises(SystemExit) as e:
            self.run_switch("work", "--session", self.ID)
        self.assertIn("already has the ID", str(e.exception))
        self.assertEqual(self.calls(), [])

    def test_find(self):
        l = [{"id": "a1", "sessionId": "a1-x", "name": "Report"}, {"id": "b2", "sessionId": "b2-x", "name": "Report 2"},
             {"id": "c3", "sessionId": "c3-x", "name": None}]
        self.assertEqual(ca.find("b2", l)["id"], "b2")
        self.assertEqual(ca.find("report", l)["id"], "a1")         # exact name first
        self.assertEqual(ca.find("port 2", l)["id"], "b2")
        with self.assertRaises(SystemExit):
            ca.find("rep", l)                                      # two matches: lists IDs

    def test_this_chat_is_queued_not_stopped(self):
        os.environ["CLAUDE_JOB_DIR"] = os.path.join(self.root, "jobs", self.ID)
        started, popen = [], ca.subprocess.Popen
        ca.subprocess.Popen = lambda a, **k: started.append((a, k)) if "move" in a else popen(a, **k)
        self.addCleanup(setattr, ca.subprocess, "Popen", popen)
        out = self.run_switch("work", "--then", "push")
        self.assertIn("no copy", out)
        self.assertEqual(started[0][0][-4:], ["move", self.ID, "claude2", "push"])
        self.assertEqual(self.calls(), [])
        self.assertIn("already on personal", self.run_switch("personal"))
        self.run_switch("work", "--full", "--then", "push")
        self.assertEqual(started[1][0][-5:], ["move", self.ID, "claude2", "--full", "push"])
        self.assertTrue(os.path.exists(os.path.join(ca.STATE, "pinned-" + self.ID)))   # auto-move leaves it alone
        moved = []
        self.addCleanup(setattr, ca, "move", ca.move)
        ca.move = lambda *a: moved.append(a) or (True, "ok")
        self.addCleanup(setattr, ca, "moved_notice", ca.moved_notice)
        ca.moved_notice = lambda *a: None                           # no real notification
        ca.main([""] + started[1][0][-5:])
        ca.main(["", "move", self.ID, "claude2", "push"])
        self.assertEqual(moved, [(self.ID, "claude2", "push", True), (self.ID, "claude2", "push", False)])

    def test_terminal_chat_gets_one_command(self):
        out = self.run_switch("work")
        self.assertIn("claude2 --resume parent", out)
        self.assertNotIn("fork", out)
        self.assertIn("claude2", self.run_switch("work", "--new"))
        self.assertIn("claude2 'read it; then fix'", self.run_switch("work", "--new", "--then", "read it; then fix"))
        self.assertIn("--then PROMPT", self.run_switch("--help"))
        del os.environ["CLAUDE_CODE_SESSION_ID"]
        self.assertIn("Not inside a chat", self.run_switch("work"))

    def test_snapshot_for_menu_bar(self):
        os.makedirs(ca.STATE, exist_ok=True)
        ca.save("claude2", {"updated_at": 5, "five_hour": {"used_percentage": 40, "resets_at": 2000},
                            "seven_day": {"used_percentage": 70, "resets_at": 500}})
        d = json.loads(ca.snapshot(1000, probes=False))
        work = d["accounts"][1]
        self.assertEqual((work["label"], work["five_hour"]["used_percentage"], work["seven_day"]), ("work", 40, None))
        self.assertEqual(d["accounts"][0]["five_hour"], None)        # no data yet
        self.assertEqual(d["chats"], [{"id": self.ID, "name": "My chat", "account": "personal"}])
        self.assertIn(work["logged_in"], (True, False))
        old, ca.SETTINGS = ca.SETTINGS, os.path.join(self.tmp.name, "settings.json")
        self.addCleanup(setattr, ca, "SETTINGS", old)
        self.assertEqual(json.loads(ca.snapshot(1000, probes=False))["auto"], {"on": False, "at": None, "limit": None})
        write(ca.SETTINGS, json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command",
                                       "command": "py claude_accounts.py auto hook 70 7d"}]}]}}))
        self.assertEqual(json.loads(ca.snapshot(1000, probes=False))["auto"], {"on": True, "at": 70, "limit": "7d"})

    def test_windows_launchers_and_skill_copies(self):
        for name, val in (("BIN", os.path.join(self.root, "winbin")), ("SKILLS", os.path.join(self.root, "winskills"))):
            self.addCleanup(setattr, ca, name, getattr(ca, name))
            setattr(ca, name, val)
        os.makedirs(ca.BIN), os.makedirs(ca.SKILLS)
        ca.windows_install()
        ca.windows_install()                                         # again: updates its own files
        with open(os.path.join(ca.BIN, "claude2.cmd")) as f:
            cmd = f.read()
        with open(os.path.join(ca.BIN, "claude2")) as f:
            sh = f.read()
        self.assertIn('@set "%s=%s"' % (ca.VAR, W2), cmd)             # same login folder text in both launchers
        self.assertIn("%s='%s' exec claude" % (ca.VAR, W2), sh)
        self.assertTrue(os.path.isfile(os.path.join(ca.SKILLS, "clam", "SKILL.md")))
        write(os.path.join(ca.BIN, "clam.cmd"), "someone else's")
        with self.assertRaises(SystemExit):
            ca.windows_install()
        os.unlink(os.path.join(ca.BIN, "clam.cmd"))
        for n in os.listdir(ca.BIN):
            self.assertTrue(ca.ours_file(os.path.join(ca.BIN, n)))

    def test_install_replaces_its_own_broken_link(self):
        dst = os.path.join(self.root, "link")
        os.symlink("/moved/away/bin/claude2", dst)
        ca.link(os.path.join(ca.REPO, "bin", "claude2"), dst)
        self.assertEqual(os.path.realpath(dst), os.path.realpath(os.path.join(ca.REPO, "bin", "claude2")))
        os.unlink(dst)
        os.symlink("/somewhere/else", dst)
        with self.assertRaises(SystemExit):
            ca.link(os.path.join(ca.REPO, "bin", "claude2"), dst)

    def test_old_skill_names_are_removed(self):
        old, ca.SKILLS = ca.SKILLS, os.path.join(self.root, "skills")
        self.addCleanup(setattr, ca, "SKILLS", old)
        os.makedirs(ca.SKILLS)
        os.symlink(os.path.join(ca.REPO, "skills", "switch-account"), os.path.join(ca.SKILLS, "switch-account"))
        os.symlink(os.path.join(ca.REPO, "skills", "clam"), os.path.join(ca.SKILLS, "clam"))
        os.makedirs(os.path.join(ca.SKILLS, "chat-memory"))                      # a Windows copy
        write(os.path.join(ca.SKILLS, "chat-memory", "." + ca.MARK.replace(" ", "-")), "")
        os.makedirs(os.path.join(ca.SKILLS, "mine"))                             # the user's own skill
        os.symlink("/elsewhere/skill", os.path.join(ca.SKILLS, "theirs"))
        ca.remove_skills(keep=["clam"])
        self.assertEqual(sorted(os.listdir(ca.SKILLS)), ["clam", "mine", "theirs"])
        ca.remove_skills(keep=())
        self.assertEqual(sorted(os.listdir(ca.SKILLS)), ["mine", "theirs"])

    def test_logout_uses_that_accounts_login(self):
        out, old = io.StringIO(), sys.stdout
        sys.stdout = out
        try:
            ca.main(["", "logout", "work"])
        finally:
            sys.stdout = old
        self.assertEqual(self.calls()[-1][:2], [["auth", "logout"], W2])
        with self.assertRaises(SystemExit):
            ca.main(["", "logout"])

    def test_rename_shows_own_name_everywhere(self):
        os.makedirs(ca.STATE, exist_ok=True)
        self.run_rename = lambda *a: ca.rename(list(a))
        with contextlib.redirect_stdout(io.StringIO()):
            ca.rename(["work", "Acme"])
        self.assertEqual(ca.label_of("claude2"), "Acme")
        self.assertEqual(ca.pick("acme", "claude", 0), "claude2")
        self.assertEqual(ca.pick("work", "claude", 0), "claude2")     # old word still works
        self.assertIn("Acme", ca.line("claude2", "work", {}, False, 0))
        self.assertEqual(json.loads(ca.snapshot(0, probes=False))["accounts"][1]["display"], "Acme")
        for bad in (["personal", "Acme"], ["personal", "work"], ["work", "best"], ["work", "a/b"]):
            with self.assertRaises(SystemExit):
                ca.rename(bad)
        with contextlib.redirect_stdout(io.StringIO()):
            ca.rename(["claude2"])
        self.assertEqual(ca.label_of("claude2"), "work")

    def test_own_command_for_an_account(self):
        for name, val in (("BIN", os.path.join(self.root, "ownbin")),):
            self.addCleanup(setattr, ca, name, getattr(ca, name))
            setattr(ca, name, val)
        os.makedirs(ca.STATE, exist_ok=True)
        with contextlib.redirect_stdout(io.StringIO()):
            ca.own_commands(["work", "cw"])
            ca.own_commands(["work", "cwork"])                      # replaces cw
            ca.own_commands(["personal", "cpers"])
        self.assertFalse(os.path.exists(os.path.join(ca.BIN, "cw")))
        with open(os.path.join(ca.BIN, "cwork")) as f:
            self.assertIn("%s='%s' exec claude" % (ca.VAR, W2), f.read())
        with open(os.path.join(ca.BIN, "cpers")) as f:
            self.assertIn("unset %s; exec claude" % ca.VAR, f.read())   # personal = default login
        for bad in (["work", "claude"], ["work", "Bad Name"], ["work", "ls"]):
            with self.assertRaises(SystemExit):
                ca.own_commands(bad)
        with contextlib.redirect_stdout(io.StringIO()):
            ca.own_commands(["work"])
        self.assertFalse(os.path.exists(os.path.join(ca.BIN, "cwork")))
        self.assertEqual(ca.label_of("claude2"), "work")            # own commands are not display names

    def test_list_shows_login(self):
        self.assertIn("personal  %s  My chat" % self.ID, ca.listing())


INIT = {"type": "system", "subtype": "init", "mcp_servers": [
    {"name": "claude.ai Atlassian MCP", "status": "connected"}, {"name": "claude.ai Atlassian Rovo", "status": "pending"},
    {"name": "claude.ai Gmail", "status": "connected"}],
    "tools": ["Bash", "mcp__claude_ai_Atlassian_MCP__getJiraIssue", "mcp__claude_ai_Atlassian_MCP__createJiraIssue",
              "mcp__claude_ai_Atlassian_MCP__atlassianUserInfo", "mcp__claude_ai_Gmail__search_threads"]}


class Route(Base):
    """clam route / ask / auto: no real Claude Code runs."""
    def setUp(self):
        super().setUp()
        import claude_route
        self.r = claude_route
        os.makedirs(ca.STATE)
        self.cat = {"claude2": {"at": time.time(), "servers": self.r.parse_init(json.dumps(INIT))},
                    "claude": {"at": time.time(), "servers": {"claude_ai_Gmail": {
                        "name": "claude.ai Gmail", "status": "connected", "tools": ["search_threads"]}}}}
        write(self.r.path(), json.dumps(self.cat))

    def test_catalog_parse_and_merge(self):
        s = self.r.parse_init("noise\n" + json.dumps(INIT))
        self.assertEqual(s["claude_ai_Atlassian_MCP"]["tools"], ["getJiraIssue", "createJiraIssue", "atlassianUserInfo"])
        self.assertEqual(s["claude_ai_Atlassian_Rovo"], {"name": "claude.ai Atlassian Rovo", "status": "pending", "tools": []})
        old = {"claude_ai_Atlassian_Rovo": {"name": "x", "status": "connected", "tools": ["search"]},
               "claude_ai_Gone": {"name": "Gone", "status": "connected", "tools": ["a"]}}
        m = self.r.merge(old, s)
        self.assertEqual(m["claude_ai_Atlassian_Rovo"]["tools"], ["search"])    # still connecting: keeps last tools
        self.assertIn("claude_ai_Gone", m)                                      # not listed yet: kept
        self.assertIsNone(self.r.parse_init("not json"))

    def test_find_and_where(self):
        with self.assertRaises(SystemExit):
            self.r.find(self.cat, "atlassian")                                  # MCP or Rovo: must say which
        k, name, per = self.r.find(self.cat, "Atlassian MCP")
        self.assertEqual((k, sorted(per)), ("claude_ai_Atlassian_MCP", ["claude2"]))
        k, name, per = self.r.find(self.cat, "gmail")
        ca.save("claude", {"five_hour": w(95, time.time() + 999)})
        ca.save("claude2", {"five_hour": w(20, time.time() + 999)})
        self.assertEqual(self.r.where(per), ["claude2", "claude"])               # most usage left first
        with self.assertRaises(SystemExit):
            self.r.find(self.cat, "slack")

    def run_ask(self, args, result="DONE", code=0, loaded=None):
        calls = []

        class P:
            def __init__(s, argv, env=None, **k):
                calls.append((argv, env))
                s.returncode = code

            def communicate(s, timeout=None):
                init = [{"type": "system", "subtype": "init", "tools": loaded.pop(0)}] if loaded else []
                lines = init + [{"type": "assistant", "message": {"content": [
                             {"type": "tool_use", "id": "t1", "name": "mcp__claude_ai_Atlassian_MCP__getJiraIssue"}]}},
                         {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [
                             {"type": "text", "text": json.dumps({"key": "PROJ-1", "body": "line one\nline two"})}]}]}},
                         {"type": "result", "result": result, "usage": {"input_tokens": 3, "cache_read_input_tokens": 9000}}]
                return "\n".join(json.dumps(x) for x in lines), ""
        old = self.r.subprocess.Popen
        self.r.subprocess.Popen = P
        self.addCleanup(setattr, self.r.subprocess, "Popen", old)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.r.ask(list(args))
        return rc, out.getvalue(), calls

    def test_ask_loads_only_the_named_read_tools(self):
        rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "get PROJ-1"])
        argv, env = calls[0]
        self.assertEqual(rc, 0)
        self.assertEqual(env[ca.VAR], W2)                                       # on the account that has it
        self.assertEqual(argv[argv.index("--model") + 1], "haiku")
        allowed = argv[argv.index("--allowedTools") + 1:argv.index("--disallowedTools")]
        denied = argv[argv.index("--disallowedTools") + 1:argv.index("--")]
        self.assertEqual(allowed, ["mcp__claude_ai_Atlassian_MCP__getJiraIssue"])
        self.assertIn("mcp__claude_ai_Gmail", denied)                            # every other connector left out
        self.assertIn("mcp__claude_ai_Atlassian_MCP__createJiraIssue", denied)  # and the unused tools
        self.assertEqual(argv[-1], "get PROJ-1")
        self.assertIn("DONE", out)
        self.assertIn("9k tokens there", out)

    def test_ask_saves_results_and_reuses_them(self):
        rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "get PROJ-1"], result="SAVED: 1 issue")
        saved = re.search(r"\[saved: (\S+),", out).group(1)
        self.assertEqual(stat.S_IMODE(os.stat(saved).st_mode), 0o600)
        with open(saved) as f:
            text = f.read()
        self.assertIn("SAVED: 1 issue", text)
        self.assertIn("### getJiraIssue", text)
        self.assertIn("key: PROJ-1\nbody:\n  line one\n  line two", text)      # one fact per line, for grep
        self.assertIn("stream-json", calls[0][0])
        rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "get PROJ-1"])
        self.assertEqual(calls, [])                                              # same request: from the file
        self.assertIn("0 tokens", out)
        self.assertIn("SAVED: 1 issue", out)
        rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "--fresh", "get PROJ-1"])
        self.assertEqual(len(calls), 1)
        rc, out, calls = self.run_ask(["atlassian mcp", "x"], result="FAILED: no access")
        self.assertNotIn("[saved:", out)                                         # a failure is never reused

    def test_ask_renews_the_catalog_when_a_tool_is_gone(self):
        renewed = []
        self.addCleanup(setattr, self.r, "refresh", self.r.refresh)
        self.r.refresh = lambda: renewed.append(1)
        tool = "mcp__claude_ai_Atlassian_MCP__getJiraIssue"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):                                    # gone, then back after renewing
            rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "a"], loaded=[[], [tool]])
        self.assertEqual((rc, len(calls), renewed), (0, 2, [1]))
        self.assertIn("trying again", err.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):                          # still gone: one retry, then FAILED
            rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "getJiraIssue", "b"], loaded=[[], []])
        self.assertEqual((rc, len(calls)), (1, 2))
        self.assertIn("FAILED: claude.ai Atlassian MCP does not have getJiraIssue now", out)

    def test_write_guard(self):
        for t in ("getJiraIssue", "listJiraIssueComments", "search_threads", "atlassianUserInfo", "executeRead"):
            self.assertTrue(self.r.is_read(t), t)
        for t in ("getAndUpdateIssue", "list_and_delete", "createJiraIssue", "batch_update", "executeWrite",
                  "addOrEditJiraIssueComment", "sync", "atlassianHome"):
            self.assertFalse(self.r.is_read(t), t)

    def test_doctor_catalog_health(self):
        old = time.time() - 3 * 86400
        write(self.r.path(), json.dumps({"claude2": {"at": time.time(), "version": "2.1.333", "servers": self.cat["claude2"]["servers"]}}))
        self.assertEqual(self.r.health("2.1.333")[0][0], "OK")
        self.assertIn("now 2.1.400", self.r.health("2.1.400")[0][1])                # Claude Code updated
        write(self.r.path(), json.dumps({"claude2": {"at": old, "version": "2.1.333", "servers": {}}}))
        self.assertIn("not renewed for 3 days", self.r.health("2.1.333")[0][1])
        write(self.r.path(), json.dumps({"claude2": {"at": time.time(), "pending": 4, "servers": {}}}))
        self.assertIn("still connecting", self.r.health(None)[0][1])
        os.unlink(self.r.path())
        self.assertEqual(self.r.health(None)[0][0], "WARN")

    def test_output_works_on_windows_character_set(self):
        buf = io.BytesIO()
        old = sys.stdout
        sys.stdout = io.TextIOWrapper(buf, encoding="cp1252")
        try:
            ca.utf8_output()
            print("▶ █")
            sys.stdout.flush()
            got = buf.getvalue()
        finally:
            sys.stdout = old
        self.assertEqual(got.decode("utf-8").strip(), "▶ █")

    def test_ask_never_changes_data_without_write(self):
        with self.assertRaises(SystemExit):
            self.run_ask(["atlassian mcp", "--tools", "createJiraIssue", "make one"])
        rc, out, calls = self.run_ask(["atlassian mcp", "list mine"])           # no --tools: read ones only
        allowed = calls[0][0][calls[0][0].index("--allowedTools") + 1:calls[0][0].index("--disallowedTools")]
        self.assertEqual(sorted(allowed), ["mcp__claude_ai_Atlassian_MCP__atlassianUserInfo",
                                           "mcp__claude_ai_Atlassian_MCP__getJiraIssue"])
        rc, out, calls = self.run_ask(["atlassian mcp", "--tools", "createJiraIssue", "--write", "make one"])
        self.assertIn("mcp__claude_ai_Atlassian_MCP__createJiraIssue", calls[0][0])
        rc, out, calls = self.run_ask(["atlassian mcp", "x"], result="FAILED: no access")
        self.assertEqual(rc, 1)
        rc, out, calls = self.run_ask(["atlassian mcp", "x"], result="y" * 9000)
        self.assertIn("[cut: 7500 more characters", out)                         # never floods the chat
        with self.assertRaises(SystemExit):
            self.run_ask(["atlassian mcp", "--tools", "nope", "x"])

    def test_auto_hook(self):
        now = time.time()
        moved = []
        stubs = {"sessions": lambda: [{"id": "abc12345", "kind": "background"}], "job": lambda i: {},
                 "why_not": lambda s, st: None, "queue_move": lambda i, to: moved.append((i, to)),
                 "find": lambda ref, every: every[0]}
        for name, f in stubs.items():
            self.addCleanup(setattr, ca, name, getattr(ca, name))
            setattr(ca, name, f)
        bg = {"CLAUDE_JOB_DIR": "/x/jobs/abc12345"}
        ca.save("claude", {"five_hour": w(92, now + 999)})
        ca.save("claude2", {"five_hour": w(30, now + 999)})
        self.assertIsNone(self.r.hook({}, 90, now))                              # terminal chat: never moved
        self.assertIsNone(self.r.hook(bg, 95, now))                              # under the level
        self.assertIn("Moving this chat to work", self.r.hook(bg, 90, now))
        self.assertEqual(moved, [("abc12345", "claude2")])
        self.assertIsNone(self.r.hook(bg, 90, now))                              # once per 30 minutes
        ca.save("claude2", {"five_hour": w(85, now + 999)})
        os.unlink(os.path.join(ca.STATE, "auto-moved-abc12345"))
        self.assertIsNone(self.r.hook(bg, 90, now))                              # other one nearly full too
        ca.save("claude", {"five_hour": w(95, now + 999), "seven_day": w(40, now + 9e5)})
        ca.save("claude2", {"five_hour": w(5, now + 999), "seven_day": w(30, now + 9e5)})
        self.assertIsNone(self.r.hook(bg, 70, now, "7d"))                        # weekly only: 40% is under 70
        ca.save("claude", {"five_hour": w(10, now + 999), "seven_day": w(72, now + 9e5)})
        self.assertIn("72% of its weekly limit", self.r.hook(bg, 70, now, "7d"))
        os.unlink(os.path.join(ca.STATE, "auto-moved-abc12345"))
        ca.pin({"id": "abc12345", "sessionId": "abc12345-0"})
        self.assertIsNone(self.r.hook(bg, 70, now, "7d"))                        # moved by hand: stays there

    def test_auto_on_off_keeps_other_hooks(self):
        p = os.path.join(self.tmp.name, "settings.json")
        old, ca.SETTINGS = ca.SETTINGS, p
        self.addCleanup(setattr, ca, "SETTINGS", old)
        write(p, json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}))
        with contextlib.redirect_stdout(io.StringIO()):
            self.r.auto(["on", "--at", "85"])
        self.assertEqual(self.r.setting(), (85, "higher"))
        with contextlib.redirect_stdout(io.StringIO()):
            self.r.auto(["on", "--at", "70", "--limit", "7d"])
        self.assertEqual(self.r.setting(), (70, "7d"))
        self.assertEqual(len(read(p)["hooks"]["Stop"]), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            self.r.auto(["off"])
        self.assertIsNone(self.r.setting())
        self.assertEqual(read(p)["hooks"]["Stop"][0]["hooks"][0]["command"], "mine.sh")

    def test_start_uses_most_usage_left_and_opus(self):
        ca.save("claude", {"five_hour": w(92, time.time() + 999)})
        ca.save("claude2", {"five_hour": w(10, time.time() + 999)})
        got = []
        self.addCleanup(setattr, ca.subprocess, "call", ca.subprocess.call)
        ca.subprocess.call = lambda argv, env: got.append((argv[1:], env.get(ca.VAR)))     # Windows
        self.addCleanup(setattr, ca.os, "execve", ca.os.execve)
        ca.os.execve = lambda exe, argv, env: got.append((argv[1:], env.get(ca.VAR)))
        with contextlib.redirect_stderr(io.StringIO()):
            ca.start_chat(["-c"])
            ca.start_chat(["--model", "sonnet"])
        self.assertEqual(got, [(["--model", "opus", "-c"], W2), (["--model", "sonnet"], W2)])


if __name__ == "__main__":
    unittest.main()
