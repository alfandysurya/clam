"""Run: python3 -I test_claude_accounts.py -v"""
import io
import json
import os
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


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = ca.STATE
        ca.STATE = os.path.join(self.tmp.name, "state")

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
    def test_rules(self):
        k = "five_hour"
        self.assertEqual(ca.merge({k: w(40, 6000)}, {k: w(30, 6000)}), {k: w(40, 6000)})   # no rollback
        self.assertEqual(ca.merge({k: w(40, 6000)}, {k: w(41, 6010)}), {k: w(41, 6010)})   # same window, jitter
        self.assertEqual(ca.merge({k: w(90, 6000)}, {k: w(2, 60000)}), {k: w(2, 60000)})   # new window
        self.assertEqual(ca.merge({k: w(2, 60000)}, {k: w(90, 6000)}), {k: w(2, 60000)})   # stale session late
        self.assertEqual(ca.merge({"seven_day": w(5, 9)}, {k: w(1, 9)}), {"seven_day": w(5, 9), k: w(1, 9)})

    def test_bad_input(self):
        for bad in (None, 5, "x", {}, {"used_percentage": None, "resets_at": 1},
                    {"used_percentage": True, "resets_at": 1}, {"used_percentage": 1}):
            self.assertEqual(ca.merge({}, {"five_hour": bad}), {})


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

    def test_corrupt_state_file(self):
        os.makedirs(ca.STATE)
        write(os.path.join(ca.STATE, "claude.json"), "[1,2")
        self.assertIn("no data yet", ca.statusline(io.StringIO("{}"), {}, 1, probes=False))


class Probe(Base):
    def test_schedule(self):
        now = 100000
        self.assertTrue(ca.should_probe({}, now))
        self.assertFalse(ca.should_probe({"updated_at": now - 60}, now))                      # fresh
        self.assertFalse(ca.should_probe({"updated_at": 0, "probe_after": now + 1}, now))    # backoff
        self.assertTrue(ca.should_probe({"updated_at": now - ca.PROBE_EVERY}, now))

    def test_lock(self):
        os.makedirs(ca.STATE)
        p = ca.lock("claude", time.time())
        self.assertTrue(p)
        self.assertIsNone(ca.lock("claude", time.time()))                                     # held
        self.assertTrue(ca.lock("claude", time.time() + 121))                                 # stale

    def fake_claude(self, body):
        d = os.path.join(self.tmp.name, "bin")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "claude")
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(p, 0o755)
        self.addCleanup(os.environ.__setitem__, "PATH", os.environ["PATH"])
        os.environ["PATH"] = d + ":" + os.environ["PATH"]

    def test_probe_success_uses_isolated_folder(self):
        reset = "2099-01-01T00:00:00+00:00"
        self.fake_claude(
            '[ "$CLAUDE_SECURESTORAGE_CONFIG_DIR" = "%s" ] || exit 3\n'
            '[ "$(pwd -P)" = "$(cd "$CLAUDE_CONFIG_DIR" && pwd -P)" ] || exit 4\n'
            'ms=$(($(date +%%s)*1000))\n'
            'printf \'{"cachedUsageUtilization":{"fetchedAtMs":%%s,"utilization":{"five_hour":'
            '{"utilization":7,"resets_at":"%s"}}}}\' $ms > "$CLAUDE_CONFIG_DIR/.claude.json"\n' % (W2, reset))
        os.makedirs(ca.STATE)
        ca.probe("claude2", ca.lock("claude2", time.time()))
        d = ca.load("claude2")
        self.assertEqual(d["five_hour"]["used_percentage"], 7)
        self.assertLess(time.time() - d["updated_at"], 5)
        self.assertFalse(os.path.exists(os.path.join(ca.STATE, ".probe-claude2.lock")))     # lock released

    def test_probe_failure_backs_off(self):
        self.fake_claude("exit 1\n")
        os.makedirs(ca.STATE)
        ca.save("claude", {"five_hour": w(50, 9e9), "updated_at": 5})
        ca.probe("claude", ca.lock("claude", time.time()))
        d = ca.load("claude")
        self.assertEqual(d["five_hour"], w(50, 9e9))                                          # old data kept
        self.assertEqual(d["updated_at"], 5)                                                  # not marked fresh
        self.assertGreater(d["probe_after"], time.time() + ca.BACKOFF - 10)
        self.assertFalse(ca.should_probe(d, time.time()))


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
        self.assertEqual(open(p).read(), "{broken")                   # untouched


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

    def test_command(self):
        c = ca.switch_command("claude2", "/a b/it's", "1234-uuid", False)
        self.assertEqual(c, "cd '/a b/it'\"'\"'s' && %s --resume 1234-uuid --fork-session" % os.path.join(ca.BIN, "claude2"))
        self.assertTrue(ca.switch_command("claude", "/x", None, False).endswith("--continue --fork-session"))
        self.assertIn("env -u %s " % ca.VAR, ca.switch_command("claude", "/x", None, True))
        self.assertFalse(ca.switch_command("claude2", "/x", "id", True).endswith("--fork-session"))   # --new

    def test_applescript_quoting(self):
        s = ca.applescript("Apple_Terminal", 'cd "/a\\b" && x')
        self.assertIn('do script "cd \\"/a\\\\b\\" && x"', s)
        self.assertIn("write text", ca.applescript("iTerm.app", "x"))
        self.assertIsNone(ca.applescript("vscode", "x"))                       # unknown terminal: print instead


if __name__ == "__main__":
    unittest.main()
