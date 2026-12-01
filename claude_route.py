"""clam route / ask / auto: use each account for what it has, with as few tokens as possible.

Like Cloudflare's Code Mode (developers.cloudflare.com/agents/tools/codemode): the strong model in the chat does not
load a connector's tools. It looks up the tool names (`clam route <connector>`, no tokens), writes a short plan, and
`clam ask` runs that plan with a small model on the account that has the connector. Only that connector's named tools
are loaded there, the calls in between stay there, and only the final result comes back.

Claude Code has no way to call a connector without a model, so the small model runs the plan in place of a sandbox.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

import claude_accounts as ca

CATALOG_TTL = 24 * 3600
ASK_MODEL = "haiku"
ASK_TIMEOUT = 90           # one run once hung with no output: never wait longer
SHOW = 1500                # answer characters printed into the chat; everything is in the saved file
CACHE_FOR = 30 * 60        # the same request again within this time is answered from the saved file: no tokens
KEEP_FOR = 7 * 86400       # saved files older than this are deleted
NO_MODEL = "clam-catalog-only"   # an unknown model: Claude Code lists its tools, then stops before any model call
QUIET = ["--tools", "", "--no-session-persistence", "--settings", '{"disableAllHooks":true}', "--disable-slash-commands"]
SYSTEM = ("You run a tool plan for another agent. Follow the plan, chaining calls when one needs another's result. "
          "Use only the tools you have. Every tool result is saved to a file the other agent can read, so never copy "
          "long data: if the plan asks for full text, long lists or tables, reply SAVED: and a summary of at most two "
          "lines. Otherwise reply with only what the plan asks for, as short as possible: no greeting, no explanation, "
          "no notes about tools, connections or deprecations. If a needed call fails, reply FAILED: and the reason.")
# Without --write only tools that look read-only are loaded. ponytail: name heuristic; an odd read tool needs --write.
READ = re.compile(r"^(get|search|list|fetch|read|query|find|lookup|view|show|describe|discover|retrieve|download|count"
                  r"|check)|info$|^executeread$", re.I)
AUTO_EVENT = "Stop"


def path():
    return os.path.join(ca.STATE, "route.json")


def exe():
    return shutil.which("claude") or os.path.join(ca.BIN, "claude")


def env_for(name):
    """That account's login. Undocumented: Claude Code waits up to this long for connectors before it starts, so
    the tool list is complete (without it, 1 in 4 runs listed the work connectors still connecting)."""
    folder = dict((n, f) for n, _, f in ca.ACCOUNTS)[name]
    return dict(ca.clean_env(), TERM="dumb", CLAUDE_CODE_MCP_STARTUP_WAIT_MS="10000", **({ca.VAR: folder} if folder else {}))


def key(server_name):
    """'claude.ai Atlassian MCP' -> 'claude_ai_Atlassian_MCP', as in the tool names mcp__<key>__<tool>."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", server_name)


# ---------- catalog: which account has which connector and tools (no tokens) ----------

def parse_init(out):
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("type") == "system" and r.get("subtype") == "init":
            servers = {key(s["name"]): {"name": s["name"], "status": s.get("status"), "tools": []}
                       for s in r.get("mcp_servers", []) if s.get("name")}
            for t in r.get("tools", []):
                if t.startswith("mcp__") and "__" in t[5:]:
                    k, tool = t[5:].split("__", 1)
                    servers.setdefault(k, {"name": k, "status": "connected", "tools": []})["tools"].append(tool)
            return servers
    return None


def merge(old, new):
    """A connector still connecting (or not listed yet) when the list was made keeps its tools from last time."""
    for k, s in old.items():
        new.setdefault(k, s)
    for k, s in new.items():
        if s["status"] != "connected" and not s["tools"] and (old.get(k) or {}).get("tools"):
            s["tools"], s["status"] = old[k]["tools"], old[k]["status"]
    return new


def load():
    try:
        with open(path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def listing(names):
    """Each account's connectors and tools, from Claude Code's start-up event. All at once; the unknown model stops
    each run before any model call."""
    runs = {n: subprocess.Popen([exe(), "-p", "--model", NO_MODEL, "--output-format", "stream-json", "--verbose"] + QUIET
                                + ["--", "x"], env=env_for(n), cwd=workdir(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for n in names}
    found = {}
    for n, p in runs.items():
        try:
            found[n] = parse_init(p.communicate(timeout=60)[0])
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            found[n] = None
    return found


def refresh(tries=4):
    """Connectors connect while Claude Code starts, so some are still 'pending' when it lists them: ask again for
    those accounts, keeping each connector's tools from whichever try had them."""
    old = load()
    cat = {n: dict(old[n], servers=dict(old[n].get("servers", {}))) for n in old}
    todo, got = [n for n, _, _ in ca.ACCOUNTS], set()
    for _ in range(tries):
        for n, servers in listing(todo).items():
            if servers is None:   # not logged in, or Claude Code failed: keep what we knew
                continue
            got.add(n)
            prev = (cat.get(n) or {}).get("servers", {})
            cat[n] = {"at": time.time(), "servers": merge(prev, servers)}
        todo = [n for n in todo if n in got and any(s["status"] == "pending" and not s["tools"]
                                                    for s in cat[n]["servers"].values())]
        if not todo:
            break
    os.makedirs(ca.STATE, mode=0o700, exist_ok=True)
    tmp = path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cat, f)
    os.replace(tmp, path())
    return cat


def catalog():
    """Saved catalog; made now when missing, renewed in the background when older than a day."""
    cat = load()
    if not cat:
        return refresh()
    if any(time.time() - (c.get("at") or 0) > CATALOG_TTL for c in cat.values()):
        subprocess.Popen([sys.executable, "-I", os.path.join(ca.REPO, "claude_accounts.py"), "route", "--refresh"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True, env=ca.clean_env())
    return cat


def workdir():
    d = os.path.join(ca.STATE, "ask")   # no project CLAUDE.md here, so none is loaded
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def find(cat, query):
    """Connector by name: 'atlassian mcp', 'Atlassian_MCP', 'notion'. Returns (key, display name, {account: tools})."""
    q = re.sub(r"[^a-z0-9]", "", query.lower().replace("claude.ai", ""))
    found = {}
    for n, c in cat.items():
        for k, s in c.get("servers", {}).items():
            plain = re.sub(r"[^a-z0-9]", "", s["name"].lower().replace("claude.ai", ""))
            if q and (q == plain or q in plain):
                found.setdefault(k, (s["name"], {}, plain == q))[1][n] = s
    exact = [k for k, v in found.items() if v[2]]
    if len(found) > 1 and len(exact) == 1:
        found = {exact[0]: found[exact[0]]}
    if not found:
        sys.exit("no connector matches %r. See them all: clam route" % query)
    if len(found) > 1:
        sys.exit("%r matches %s: say which" % (query, ", ".join(sorted(v[0] for v in found.values()))))
    k, (name, per, _) = next(iter(found.items()))
    return k, name, per


def where(per):
    """Accounts where the connector works, the one with the most usage left first."""
    now = time.time()
    ok = [n for n, s in per.items() if s["status"] == "connected" and s["tools"]]
    return sorted(ok, key=lambda n: ca.usage_score(ca.load(n), now))


def route(args):
    if "--refresh" in args:
        refresh()
        return
    cat = catalog()
    if args:
        k, name, per = find(cat, " ".join(args))
        ok = where(per)
        if not ok:
            return print("%s is not connected on any account (%s). Connect it at claude.ai, Settings, Connectors."
                         % (name, ", ".join("%s: %s" % (ca.label_of(n), s["status"]) for n, s in per.items())))
        tools = per[ok[0]]["tools"]
        read = [t for t in tools if READ.search(t)]
        print("%s: %s%s." % (name, " and ".join(ca.label_of(n) for n in ok),
                             " (%s has more usage left)" % ca.label_of(ok[0]) if len(ok) > 1 else ""))
        print("read: " + ", ".join(read))
        rest = [t for t in tools if t not in read]
        if rest:
            print("change (needs --write, ask the user first): " + ", ".join(rest))
        return
    rows = {}
    for n, c in cat.items():
        for k, s in c.get("servers", {}).items():
            rows.setdefault(s["name"], []).append(
                "%s (%d tools)" % (ca.label_of(n), len(s["tools"])) if s["status"] == "connected"
                else "%s: %s" % (ca.label_of(n), s["status"]))
    for name in sorted(rows, key=str.lower):
        print("%-28s %s" % (name, "; ".join(rows[name])))


# ---------- ask: run a plan with one connector on the account that has it ----------

def command(k, tools, all_tools, cat, plan, model):
    """The claude -p arguments: only `tools` of connector `k` loaded, every other connector and tool left out."""
    others = sorted({"mcp__" + s for c in cat.values() for s in c.get("servers", {}) if s != k})
    unused = ["mcp__%s__%s" % (k, t) for t in all_tools if t not in tools]
    allowed = ["mcp__%s__%s" % (k, t) for t in tools]
    args = ["-p", "--model", model, "--output-format", "stream-json", "--verbose"] + QUIET + ["--system-prompt", SYSTEM,
                                                                        "--allowedTools"] + allowed
    if others + unused:
        args += ["--disallowedTools"] + others + unused
    return args + ["--", plan]


def ask(args):
    def opt(flag, default=None):
        if flag in args:
            i = args.index(flag)
            if i + 1 >= len(args):
                sys.exit("%s needs a value" % flag)
            args.pop(i)
            return args.pop(i)
        return default
    tools_arg, model = opt("--tools"), opt("--model", ASK_MODEL)
    account, timeout = opt("--account"), float(opt("--timeout", ASK_TIMEOUT))
    write, fresh = "--write" in args, "--fresh" in args
    words = [a for a in args if a not in ("--write", "--fresh")]
    if len(words) != 2 or any(w.startswith("--") for w in words):
        sys.exit('use: clam ask <connector> [--tools a,b] [--write] [--fresh] [--model haiku] [--account work] "<plan>"')
    query, plan = words
    cat = catalog()
    k, name, per = find(cat, query)
    ok = where(per)
    if account:
        a = ca.pick(account, None, time.time())
        if a not in ok:
            sys.exit("%s is not connected on %s" % (name, ca.label_of(a)))
        ok = [a]
    if not ok:
        sys.exit("%s is not connected on any account. Connect it at claude.ai, Settings, Connectors." % name)
    to, all_tools = ok[0], per[ok[0]]["tools"]
    tools = all_tools
    if tools_arg:
        tools = [t.split("__")[-1] for t in tools_arg.replace(" ", ",").split(",") if t]
        unknown = [t for t in tools if t not in all_tools]
        if unknown:
            sys.exit("%s has no tool %s. Its tools: clam route %s" % (name, ", ".join(unknown), query))
    if not write:
        blocked = [t for t in tools if not READ.search(t)]
        tools = [t for t in tools if READ.search(t)]
        if not tools:
            sys.exit("%s may change data: ask the user first, then add --write" % ", ".join(blocked))
    saved = os.path.join(results_dir(), hashlib.sha256(json.dumps([to, k, sorted(tools), plan, model]).encode())
                         .hexdigest()[:12] + ".md")
    if not write and not fresh and os.path.exists(saved) and time.time() - os.path.getmtime(saved) < CACHE_FOR:
        with open(saved) as f:
            text = f.read()
        show(text.split("## Answer\n\n", 1)[-1].split("\n\n## Tool results", 1)[0], saved, len(text))
        print("[clam ask: same request %d min ago, from the saved file, 0 tokens]" % ((time.time() - os.path.getmtime(saved)) // 60))
        return 0
    started = time.time()
    p = subprocess.Popen([exe()] + command(k, tools, all_tools, cat, plan, model), env=env_for(to), cwd=workdir(),
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        log(to, k, len(tools), model, time.time() - started, 0, False)
        sys.exit("clam ask: no answer from %s on %s after %d s. Try again, or ask for less." % (name, ca.label_of(to), timeout))
    results, d = parse_stream(out)
    if d is None:
        log(to, k, len(tools), model, time.time() - started, 0, False)
        sys.exit("clam ask failed: " + (err or out).strip()[-300:])
    u = d.get("usage") or {}
    tokens = sum(u.get(x) or 0 for x in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                         "output_tokens"))
    answer = (d.get("result") or "").strip()
    good = not d.get("is_error") and not answer.startswith("FAILED")
    log(to, k, len(tools), model, time.time() - started, tokens, good)
    text = "# clam ask: %s on %s, %s\n\nPlan: %s\n\n## Answer\n\n%s\n\n## Tool results\n" % (
        name, ca.label_of(to), time.strftime("%Y-%m-%d %H:%M"), plan, answer)
    for tool, body in results:
        text += "\n### %s (%d characters)\n\n%s\n" % (tool, len(body), body)
    if good:
        fd = os.open(saved, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
    show(answer, saved if good else None, len(text))
    print("[clam ask: %s on %s, %s, %d tool%s, %.1f s, %dk tokens there]" % (
        name, ca.label_of(to), model, len(tools), "" if len(tools) == 1 else "s", time.time() - started, tokens / 1000))
    return 0 if good else 1


def parse_stream(out):
    """Claude Code's step-by-step output: every tool result as it came from the connector, and the final event."""
    names, results, final = {}, [], None
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        content = (r.get("message") or {}).get("content")
        if r.get("type") == "assistant" and isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    names[c.get("id")] = (c.get("name") or "tool").split("__")[-1]
        elif r.get("type") == "user" and isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    body = c.get("content")
                    if isinstance(body, list):
                        body = "\n".join(x.get("text", "") for x in body if isinstance(x, dict))
                    results.append((names.get(c.get("tool_use_id"), "tool"), readable(str(body or ""))))
        elif r.get("type") == "result":
            final = r
    return results, final


def readable(body):
    """Connector JSON as `path: value` lines, long texts with their own line breaks: grep then finds one fact,
    not one huge line."""
    try:
        data = json.loads(body)
    except ValueError:
        return body
    out = []

    def walk(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, path + [str(k)])
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, path + [str(i)])
        elif isinstance(v, str) and "\n" in v:
            out.append(".".join(path) + ":")
            out.extend("  " + line for line in v.splitlines())
        else:
            out.append("%s: %s" % (".".join(path), json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v))
    walk(data, [])
    return "\n".join(out)


def results_dir():
    d = os.path.join(ca.STATE, "ask", "results")
    os.makedirs(d, mode=0o700, exist_ok=True)
    for f in os.listdir(d):
        p = os.path.join(d, f)
        if time.time() - os.path.getmtime(p) > KEEP_FOR:
            os.unlink(p)
    return d


def show(answer, saved, size):
    if len(answer) > SHOW:
        answer = answer[:SHOW] + "\n[cut: %d more characters, all in the file below]" % (len(answer) - SHOW)
    print(answer)
    if saved:
        print("[saved: %s, %d characters (about %dk tokens). Read only the part you need: grep it, or Read with "
              "offset and limit.]" % (saved, size, max(1, size // 4000)))


def log(account, k, n, model, seconds, tokens, ok):
    """What ran, never what it said."""
    with open(os.path.join(ca.STATE, "ask.log"), "a") as f:
        f.write(json.dumps({"at": int(time.time()), "account": account, "connector": k, "tools": n, "model": model,
                            "seconds": round(seconds, 1), "tokens": tokens, "ok": ok}) + "\n")


# ---------- auto: move a background chat off an account that is nearly used up ----------

def is_ours(entry):
    return any("claude_accounts.py" in h.get("command", "") and "auto hook" in h.get("command", "")
               for h in (entry.get("hooks") or []) if isinstance(h, dict))


LIMITS = {"higher": "the higher of 5-hour and weekly", "5h": "5-hour", "7d": "weekly"}


def setting():
    """(level, limit) the automatic move is on at, or None when off."""
    try:
        with open(ca.SETTINGS) as f:
            for e in (json.load(f).get("hooks") or {}).get(AUTO_EVENT, []):
                for h in (e.get("hooks") or []) if is_ours(e) else []:
                    words = h["command"].split("auto hook")[1].split()
                    return int(words[0]), words[1] if len(words) > 1 and words[1] in LIMITS else "higher"
    except (OSError, ValueError, AttributeError, IndexError, KeyError):
        pass
    return None


def set_auto(at, limit="higher"):
    def change(d):
        hooks = d.setdefault("hooks", {})
        kept = [e for e in hooks.get(AUTO_EVENT, []) if not is_ours(e)]
        if at:
            kept.append({"hooks": [{"type": "command", "timeout": 10,
                                    "command": ca.own_command("auto hook %d %s" % (at, limit))}]})
        if kept:
            hooks[AUTO_EVENT] = kept
        else:
            hooks.pop(AUTO_EVENT, None)
        if not hooks:
            d.pop("hooks")
    ca.edit_settings(change)


def used(name, limit, now):
    """Use of one account on `limit`: "higher" = closest to blocking, as everywhere else; a reset window = 0%."""
    d = ca.load(name)
    if limit == "higher":
        return ca.usage_score(d, now)
    w = ca.window((d or {}).get(dict(ca.WINDOWS)[limit]))
    return 50 if not w else w["used_percentage"] if w["resets_at"] > now else 0


def hook(env, at, now=None, limit="higher"):
    """Stop hook: when this background chat's account reached `at`% on `limit` and the other has room, move the chat.
    Reads only saved usage numbers, so it uses no tokens. Once per chat per 30 minutes."""
    now = now or time.time()
    me, job_dir = ca.active(env), env.get("CLAUDE_JOB_DIR")
    if not me or not job_dir or used(me, limit, now) < at:
        return None
    to = min((n for n, _, _ in ca.ACCOUNTS if n != me), key=lambda n: used(n, limit, now))
    if used(to, limit, now) > at - 10:
        return None
    ident = os.path.basename(job_dir.rstrip("/"))
    stamp = os.path.join(ca.STATE, "auto-moved-" + ident)
    if os.path.exists(stamp) and now - os.path.getmtime(stamp) < 1800:
        return None
    os.makedirs(ca.STATE, mode=0o700, exist_ok=True)
    open(stamp, "w").close()
    try:
        s = ca.find(ident, ca.sessions())
    except SystemExit:
        return None
    what = "" if limit == "higher" else " of its %s limit" % LIMITS[limit]
    bad = ca.why_not(s, ca.job(s["id"]))
    if bad:
        return "clam: %s is at %d%%%s, but this chat was not moved: %s." % (ca.label_of(me), used(me, limit, now), what, bad)
    ca.queue_move(s["id"], to)
    return ("clam: %s is at %d%%%s. Moving this chat to %s (%d%%): it closes for a few seconds, then open it again "
            "from the session list." % (ca.label_of(me), used(me, limit, now), what, ca.label_of(to), used(to, limit, now)))


def auto(args):
    if args[:1] == ["hook"]:
        try:
            msg = hook(os.environ, int(args[1]), limit=args[2] if len(args) > 2 and args[2] in LIMITS else "higher")
        except Exception:   # a hook must never break the chat
            msg = None
        if msg:
            print(json.dumps({"systemMessage": msg}))
        return
    if args[:1] == ["refresh"]:   # install: point an existing hook at this folder
        if setting():
            set_auto(*setting())
        return
    at, limit = 90, "higher"
    if "--at" in args:
        at = int(args[args.index("--at") + 1])
        if not 50 <= at <= 99:
            sys.exit("--at must be between 50 and 99")
    if "--limit" in args:
        limit = args[args.index("--limit") + 1]
        if limit not in LIMITS:
            sys.exit("--limit must be higher, 5h or 7d")
    if args[:1] == ["on"]:
        set_auto(at, limit)
        return print("On: a background chat moves to the other account when its account reaches %d%% (%s) and the "
                     "other is under %d%%. Chats running directly in a terminal are not moved. Off: clam auto off"
                     % (at, LIMITS[limit], at - 10))
    if args[:1] == ["off"]:
        set_auto(None)
        return print("Off: chats stay on their account.")
    t = setting()
    print("Automatic move: %s." % ("on at %d%% (%s)" % (t[0], LIMITS[t[1]]) if t else "off (clam auto on)"))


def main(argv):
    cmd, rest = argv[0], argv[1:]
    if cmd == "route":
        return route(rest)
    if cmd == "ask":
        return ask(rest)
    return auto(rest)
