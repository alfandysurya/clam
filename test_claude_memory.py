"""Run: python3 -I test_claude_memory.py -v"""
import io
import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import claude_accounts as ca  # noqa: E402
import claude_memory as cm  # noqa: E402

W2 = ca.ACCOUNTS[1][2]
P = "-w-shop"


class Memory(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = os.path.realpath(t.name)
        for mod, name, val in ((ca, "STATE", "state"), (ca, "JOBS", "jobs"), (cm, "PROJECTS", "projects"),
                               (ca, "SETTINGS", "settings.json")):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, os.path.join(self.root, val))
        self.addCleanup(setattr, cm, "second_login_since", cm.second_login_since)
        cm.second_login_since = lambda: "2026-06-01T00:00:00"
        self.popen = cm.subprocess.Popen
        self.addCleanup(setattr, cm.subprocess, "Popen", cm.subprocess.Popen)
        cm.subprocess.Popen = lambda *a, **k: None
        self.c = cm.connect()
        self.addCleanup(self.c.close)

    def chat(self, sid, *said, project=P, at="2026-07-01T10:00:00", extra=(), append=False):
        d = os.path.join(cm.PROJECTS, project)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sid + ".jsonl"), "a" if append else "w") as f:
            for x in list(extra) + [{"type": r, "timestamp": at + ".000Z", "message": {"content": t}} for r, t in said]:
                f.write((x if isinstance(x, str) else json.dumps(x)) + "\n")
        return os.path.join(d, sid + ".jsonl")

    def saw(self, sid, *accounts):
        with self.c:
            for a in accounts:
                cm.note_seen(self.c, sid, a)

    def hits(self, words, account="claude", **k):
        cm.index(self.c)
        return [r[1] for r in cm.search(self.c, words, P, account, **k)]

    # --- sync between devices
    def device(self, name):
        ca.STATE = os.path.join(self.root, name)
        cm.PROJECTS = os.path.join(self.root, name + "-projects")
        c = cm.connect()
        self.addCleanup(c.close)
        return c

    def test_sync_between_two_devices(self):
        cm.subprocess.Popen = self.popen
        bare = os.path.join(self.root, "remote.git")
        cm.git("init", "-q", "--bare", bare, cwd=self.root)
        a = self.device("a")
        self.chat("aaa1", ("user", "mango plan"), ("assistant", "done, result: shipped"))
        with a:
            cm.note_seen(a, "aaa1", "claude2")
        self.assertEqual(cm.sync(a, bare), (1, (0, 0)))
        with self.assertRaises(cm.SyncError):
            cm.sync(a, bare)                                       # already set up
        b = self.device("b")
        self.chat("bbb1", ("user", "papaya"))
        self.assertEqual(cm.sync(b, bare)[1], (1, 1))
        self.assertEqual([r[1] for r in cm.search(b, "mango", P, "claude2")], ["aaa1"])
        self.assertEqual(cm.search(b, "mango", P, "claude"), [])   # still only the account that ran it
        self.assertEqual(cm.sync(b)[1], (1, 1))                    # again: no duplicates
        self.assertEqual(len(cm.search(b, "mango", P, "claude2")), 1)
        with b:
            b.execute("insert into forgotten values('aaa1')")
        self.assertEqual(cm.sync(b)[1], (0, 0))                    # forgotten here stays forgotten
        ca.STATE = os.path.join(self.root, "a")
        cm.PROJECTS = os.path.join(self.root, "a-projects")
        self.assertEqual(cm.sync(a)[1], (1, 1))                    # device a gets b's chat
        out = cm.git("log", "--format=%an %ae", cwd=bare)
        self.assertEqual(set(out.split("\n")) - {""}, {"clam clam@localhost"})   # no personal name or email

    def test_sync_helpers(self):
        self.assertFalse(cm.is_public(os.path.join(self.root, "x.git")))   # not GitHub: nothing to ask
        self.assertTrue(cm.GITHUB.match("git@github.com:me/notes.git"))
        home = cm.re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(ca.HOME))
        self.assertEqual(cm.portable(home + "-Documents-x", True), "~-Documents-x")
        self.assertEqual(cm.portable("~-Documents-x", False), home + "-Documents-x")
        self.assertFalse(cm.sync_due())                            # not set up

    # --- who may see what
    def test_account_sees_only_chats_it_ran(self):
        self.chat("per1", ("user", "mango budget"))
        self.chat("work1", ("user", "mango launch"))
        self.chat("none1", ("user", "mango unknown"))
        self.saw("per1", "claude"), self.saw("work1", "claude2")
        self.assertEqual(self.hits("mango"), ["per1"])
        self.assertEqual(self.hits("mango", "claude2"), ["work1"])
        self.assertEqual(self.hits("mango", "claude2", all_projects=True), ["work1"])
        self.assertEqual([r[0] for r in cm.recent(self.c, P, "claude2")], ["work1"])
        for ref in ("per1", "", "%", "none1"):                     # show and forget go through the same gate
            if ref in ("", "%"):
                self.assertEqual(cm.find_chat(self.c, ref, P, "claude2")[0], "work1")
            else:
                with self.assertRaises(SystemExit):
                    cm.find_chat(self.c, ref, P, "claude2")

    def test_moved_chat_is_seen_by_both(self):
        self.chat("m1", ("user", "mango"))
        self.saw("m1", "claude", "claude2")
        self.assertEqual(self.hits("mango"), ["m1"])
        self.assertEqual(self.hits("mango", "claude2"), ["m1"])

    def test_share_is_per_project_and_reversible(self):
        self.chat("a1", ("user", "mango"))
        self.chat("b1", ("user", "mango private"), project="-w-private")
        self.saw("a1", "claude"), self.saw("b1", "claude")
        self.c.execute("insert into shared values(?)", (P,)), self.c.commit()
        self.assertEqual(self.hits("mango", "claude2", all_projects=True), ["a1"])
        self.c.execute("delete from shared"), self.c.commit()
        self.assertEqual(self.hits("mango", "claude2", all_projects=True), [])

    def test_projects_are_separate_and_worktrees_belong(self):
        self.chat("x1", ("user", "mango elsewhere"), project="-w-other")
        self.chat("x2", ("user", "mango"), project=P + "--claude-worktrees-fix")
        self.saw("x1", "claude"), self.saw("x2", "claude")
        self.assertEqual(self.hits("mango"), ["x2"])
        self.assertEqual(sorted(self.hits("mango", all_projects=True)), ["x1", "x2"])

    def test_owner_counts_only_before_second_login(self):
        cm.org_accounts, old = (lambda: {"orgW": "claude2"}), cm.org_accounts
        self.addCleanup(setattr, cm, "org_accounts", old)
        o = {"type": "session-owner", "organizationUuid": "orgW"}
        self.chat("old1", ("user", "mango"), at="2026-05-01T10:00:00", extra=[o])
        self.chat("new1", ("user", "mango"), at="2026-07-01T10:00:00", extra=[o])   # label may be wrong now
        self.assertEqual(self.hits("mango", "claude2"), ["old1"])

    def test_background_chat_login_from_saved_state(self):
        self.chat("j1", ("user", "mango"))
        os.makedirs(os.path.join(ca.JOBS, "j1"))
        with open(os.path.join(ca.JOBS, "j1", "state.json"), "w") as f:
            json.dump({"sessionId": "j1", "providerEnv": {ca.VAR: W2}}, f)
        self.assertEqual(self.hits("mango"), [])
        self.assertEqual(self.hits("mango", "claude2"), ["j1"])

    # --- what is kept
    def test_secrets_private_and_tool_output_stay_out(self):
        fake = {"key": "sk-ant-" + "api03-" + "A" * 40, "gh": "ghp_" + "b" * 36, "aws": "AKIA" + "C" * 16,
                "jwt": "eyJ" + "d" * 20 + "." + "e" * 20 + "." + "f" * 20}
        pw = "hunter2" + "hunter2"
        p = self.chat("s1", ("user", "keep1 " + " ".join(fake.values()) + " DB_PASSWORD=" + pw + " Authorization: Bearer " + "z" * 30),
                      ("user", "keep2 <private>topsecretplan</private> <system-reminder>noise1</system-reminder> keep3"),
                      extra=[{"type": "user", "timestamp": "2026-07-01T10:00:00Z", "message": {"content": [
                          {"type": "tool_result", "content": "toolresultword"}]}},
                          {"type": "assistant", "timestamp": "2026-07-01T10:00:00Z", "message": {"content": [
                              {"type": "thinking", "thinking": "thoughtword"},
                              {"type": "tool_use", "name": "Bash", "input": {"command": "bashword"}},
                              {"type": "tool_use", "name": "Edit", "input": {"file_path": "/w/plan.md", "new_string": "editbody"}}]}},
                          {"type": "user", "isMeta": True, "message": {"content": "metaword"}},
                          {"type": "user", "isSidechain": True, "message": {"content": "sideword"}}])
        self.saw("s1", "claude")
        self.assertEqual(self.hits("keep1"), ["s1"])
        self.assertEqual(self.hits("keep3"), ["s1"])
        self.assertEqual(self.hits("plan.md"), ["s1"])
        self.c.commit()
        with open(cm.db_path(), "rb") as f:
            raw = f.read()
        for s in list(fake.values()) + [pw, "z" * 30, "topsecretplan", "noise1", "toolresultword", "thoughtword", "bashword",
                                        "editbody", "metaword", "sideword"]:
            self.assertNotIn(s.encode(), raw)
        self.assertIn("masked", cm.clean("token: abcdefgh12345"))
        self.assertEqual(cm.clean("the token count is 5"), "the token count is 5")
        self.assertEqual(stat.S_IMODE(os.stat(cm.db_path()).st_mode), 0o600)
        os.unlink(p)

    def test_incremental_partial_rewritten_and_deleted(self):
        p = self.chat("i1", ("user", "first"))
        self.saw("i1", "claude")
        self.assertEqual(self.hits("first"), ["i1"])
        with open(p, "a") as f:
            f.write('{"type":"user","timestamp":"2026-07-01T11:00:00Z","message":{"content":"seco')   # still being written
        self.assertEqual(self.hits("second"), [])
        with open(p, "a") as f:
            f.write('nd"}}\nnot json\n[1]\n')
        self.assertEqual(self.hits("second"), ["i1"])
        cm.index(self.c)
        self.assertEqual(self.c.execute("select count(*) from said").fetchone()[0], 2)     # nothing twice
        self.chat("i1", ("user", "third"))                                                  # shorter file: read again
        self.assertEqual(self.hits("first"), [])
        self.assertEqual(self.hits("third"), ["i1"])
        os.unlink(p)
        self.assertEqual(self.hits("third"), [])

    def test_forget(self):
        self.chat("f1aaaa", ("user", "durianword"))
        self.saw("f1aaaa", "claude")
        self.assertEqual(self.hits("durianword"), ["f1aaaa"])
        old_cwd, out, sys.stdout = cm.project_of_cwd, sys.stdout, io.StringIO()
        cm.project_of_cwd, env = (lambda cwd: P), os.environ.pop(ca.VAR, None)
        try:
            cm.main(["forget", "f1aa"])
        finally:
            cm.project_of_cwd, sys.stdout = old_cwd, out
            if env is not None:
                os.environ[ca.VAR] = env
        self.assertEqual(self.hits("durianword"), [])                                       # indexing does not bring it back
        with open(cm.db_path(), "rb") as f:
            self.assertNotIn(b"durianword", f.read())

    # --- asking
    def test_search_is_safe_and_falls_back(self):
        self.chat("q1", ("user", "alpha beta"), ("assistant", "gamma"))
        self.saw("q1", "claude")
        self.assertEqual(self.hits("alpha zeta"), ["q1"])                                   # not all words: any word
        self.assertEqual(self.hits("alph"), ["q1"])                                         # start of a word
        for odd in ('"', "alpha OR", "NEAR(", "a' or 1=1 --", "*", "", "text:alpha", "-"):
            self.hits(odd)                                                                  # no crash

    def test_copied_chat_is_not_listed_twice(self):
        for s in ("d1", "d2"):
            self.chat(s, ("user", "papaya note"))
            self.saw(s, "claude")
        self.assertEqual(len(self.hits("papaya")), 1)

    def test_show_uses_compaction_summary(self):
        self.chat("c1", ("user", "do it"), ("assistant", "All good.\nresult: shipped the thing"), extra=[
            {"type": "custom-title", "customTitle": "My title"},
            {"type": "user", "isCompactSummary": True, "timestamp": "2026-07-01T09:00:00Z", "message": {"content": "SUMMARYTEXT"}}])
        self.saw("c1", "claude")
        cm.index(self.c)
        s = cm.show(self.c, cm.find_chat(self.c, "my title", P, "claude"))
        self.assertIn("SUMMARYTEXT", s)
        self.assertIn("do it", s)
        self.assertIn("Ended with: shipped the thing", cm.digest(cm.recent(self.c, P, "claude")))

    # --- hook
    def run_hook(self, source, env, sid="now"):
        old, cm.project_of_cwd = cm.project_of_cwd, lambda cwd: P
        try:
            return cm.hook(io.StringIO(json.dumps({"source": source, "cwd": "/w/shop", "session_id": sid})), env)
        finally:
            cm.project_of_cwd = old

    def test_hook(self):
        self.chat("h1", ("user", "ask " + "long " * 2000), ("assistant", "done"))
        self.chat("now", ("user", "this chat"))
        self.saw("h1", "claude")
        cm.index(self.c)
        out = json.loads(self.run_hook("startup", {}))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("[h1]", out["additionalContext"])
        self.assertNotIn("this chat", out["additionalContext"])
        self.assertLessEqual(len(out["additionalContext"]), cm.MAX_CONTEXT + 4)
        self.assertEqual(self.run_hook("startup", {ca.VAR: W2}), "")                        # work gets nothing of personal's
        self.assertEqual(self.run_hook("resume", {}), "")
        self.assertEqual(self.run_hook("startup", {ca.VAR: "/elsewhere"}), "")              # unknown login
        self.assertEqual(cm.hook(io.StringIO("junk"), {}), "")
        self.run_hook("resume", {ca.VAR: W2}, sid="h1")                                     # chat moved to work
        self.assertIn("[h1]", self.run_hook("startup", {ca.VAR: W2}))

    def test_hook_setting_keeps_other_hooks(self):
        other = {"matcher": "startup", "hooks": [{"type": "command", "command": "other"}]}
        before = {"theme": "dark", "hooks": {"SessionStart": [other], "Stop": [other]}}
        with open(ca.SETTINGS, "w") as f:
            json.dump(before, f)
        cm.set_hook(True), cm.set_hook(True)
        with open(ca.SETTINGS) as f:
            self.assertEqual(len(json.load(f)["hooks"]["SessionStart"]), 2)                 # ours once, theirs kept
        self.assertTrue(cm.hook_is_on())
        cm.set_hook(False)
        with open(ca.SETTINGS) as f:
            self.assertEqual(json.load(f), before)
        os.unlink(ca.SETTINGS)
        cm.set_hook(False)
        self.assertFalse(os.path.exists(ca.SETTINGS))


if __name__ == "__main__":
    unittest.main()
