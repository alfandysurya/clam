#!/usr/bin/env python3
"""Draws the animated terminals in the README: python3 docs/demo.py
All names, IDs and numbers are made up. The usage bars come from claude_accounts.py itself."""
import html
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.dont_write_bytecode = True
import claude_accounts as ca
ca.display_names = lambda: {}   # never this computer's own account names (clam rename)

os.environ["TZ"] = "UTC"
time.tzset()
NOW = 1767690000   # 6 Jan 2026 09:00 UTC
CW, RH, SIZE, LEFT, TOP, COLS = 8.4, 21, 14, 22, 66, 88
BG = "#0d1117"
COLORS = {"": "#e6edf3", "2": "#8b949e", "31": "#f85149", "32": "#3fb950", "33": "#d29922", "208": "#f0883e", "34": "#79c0ff", "35": "#d2a8ff"}
P, W, DIM, OFF = "\033[34m", "\033[35m", "\033[2m", "\033[0m"


def paint(x, y, text):
    """One line of terminal text with ANSI colors, as SVG. Fixed column widths whatever font the reader has."""
    out, color, bold = [], "", False
    for part in re.split(r"(\033\[[\d;]+m)", text):
        code = re.fullmatch(r"\033\[([\d;]+)m", part)
        if code:
            c = code.group(1)
            for c in ["208"] if c == "38;5;208" else c.split(";"):
                color, bold = ("", False) if c == "0" else (color, True) if c == "1" else (c, bold)
            continue
        for run in re.findall(r"█+|░+|▶|●|[^█░▶●]+", part):
            w, fill = len(run) * CW, COLORS[color]
            if run[0] in "█░":
                out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="12" fill="%s" opacity="%s"/>'
                           % (x, y - 11, w, fill, "1" if run[0] == "█" else ".25"))
            elif run == "▶":
                out.append('<path d="M%.1f %.1fl7 5-7 5z" fill="%s"/>' % (x, y - 10, fill))
            elif run == "●":
                out.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="#d97757"/>' % (x + 4, y - 5))
            elif run.strip():
                t = html.escape(run.strip())
                out.append('<text x="%.1f" y="%.1f" textLength="%.1f" lengthAdjust="spacingAndGlyphs" fill="%s"%s>%s</text>' % (
                    x + (len(run) - len(run.lstrip())) * CW, y, len(run.strip()) * CW, fill,
                    ' font-weight="700"' if bold else "", t.replace(" ", " ")))
            x += w
    return "".join(out)


class Scene:
    def __init__(self, name, title, alt):
        self.name, self.title, self.alt, self.t, self.row, self.items, self.rows = name, title, alt, 0.0, 0, [], 0

    def put(self, text, row=None, at=None, until=None, typed=0):
        """Show text from `at` to `until` (None: to the end of the loop). Without `row`, on the next free row."""
        if row is None:
            row, self.row = self.row, self.row + 1
        plain = re.sub(r"\033\[[\d;]+m", "", text)
        assert len(plain) <= COLS, (len(plain), plain)
        self.rows = max(self.rows, row + 1)
        self.items.append((self.t if at is None else at, until, row, text, plain, typed))
        return row

    def say(self, text, mark="> ", wait=0.7):
        typed = len(text) * 0.045
        self.put(DIM + mark + OFF + text, typed=typed)
        self.t += typed + wait

    def out(self, *lines, wait=1.2, gap=0.12):
        for i, l in enumerate(lines):
            self.put(l)
            self.t += gap
        self.t += wait

    def skip(self, n=1):
        self.row += n

    def write(self, hold=4.0):
        total = self.t + hold
        pct = lambda s: "%.2f%%" % (100.0 * s / total)
        css, body = [], []
        for i, (at, until, row, text, plain, typed) in enumerate(self.items):
            y = TOP + row * RH
            steps = ["0%%{opacity:%d}" % (at <= 0)]
            if at > 0:
                steps += ["%s{opacity:0}" % pct(at), "%s{opacity:1}" % pct(at + .05)]
            if until is not None:
                steps += ["%s{opacity:1}" % pct(until - .01), "%s{opacity:0}" % pct(until), "100%{opacity:0}"]
            else:
                steps += ["%s{opacity:1}" % pct(total - .4), "100%%{opacity:%d}" % (at <= 0)]
            css.append("@keyframes k%d{%s}#i%d{animation:k%d %.2fs linear infinite;opacity:%d}"
                       % (i, "".join(steps), i, i, total, until is None))
            cover = ""
            if typed:   # a cover in the background color shrinks to the right, one column per step
                n = len(plain) - 2
                cover = '<rect class="c" id="c%d" x="%.1f" y="%.1f" width="%.1f" height="%d" fill="%s"/>' % (
                    i, LEFT + 2 * CW, y - 15, n * CW + 2, RH, BG)
                css.append("@keyframes t%d{0%%,%s{transform:scaleX(1);animation-timing-function:steps(%d)}%s,100%%{transform:scaleX(0)}}"
                           "#c%d{animation:t%d %.2fs infinite}" % (i, pct(at + .05), n, pct(at + typed), i, i, total))
            body.append('<g id="i%d">%s%s</g>' % (i, paint(LEFT, y, text), cover))
        width, height = LEFT * 2 + COLS * CW, TOP + self.rows * RH + 4
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="%s">'
               "<title>%s</title><style>text{font:%dpx ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}"
               ".c{transform:scaleX(0);transform-box:fill-box;transform-origin:right}%s"
               "@media(prefers-reduced-motion:reduce){*{animation:none!important}}</style>"
               '<rect x=".5" y=".5" width="%d" height="%d" rx="10" fill="%s" stroke="#30363d"/>'
               '<path d="M1 36h%d" stroke="#30363d"/>'
               '<circle cx="20" cy="18" r="5.5" fill="#ff5f57"/><circle cx="38" cy="18" r="5.5" fill="#febc2e"/>'
               '<circle cx="56" cy="18" r="5.5" fill="#28c840"/>'
               '<text x="%d" y="23" text-anchor="middle" fill="#8b949e">%s</text>%s</svg>\n') % (
            width, height, width, height, html.escape(self.alt), html.escape(self.alt), SIZE, "".join(css),
            width - 1, height - 1, BG, width - 2, width // 2, html.escape(self.title), "".join(body))
        with open(os.path.join(HERE, self.name + ".svg"), "w") as f:
            f.write(svg)


def usage(name, label, h5, d7, active, age=10):
    """A status line row, made by the tool's own code."""
    w = lambda p, left: {"used_percentage": p, "resets_at": NOW + left}
    return ca.line(name, label, {"updated_at": NOW - age, "five_hour": w(h5, 5400 if label == "work" else 12600),
                                 "seven_day": w(d7, 2 * 86400 if label == "work" else 6 * 86400)}, active, NOW)


def move():
    s = Scene("move", "one chat, two accounts", "Saying switch to work in a chat moves it from the personal to the work account: "
              "same row, same name, same ID, and the usage bars switch to the work account.")
    row = lambda who, c: "%s%-8s%s  3f9a1c20  Quarterly report" % (c, who, OFF)
    s.put(DIM + "login     ID        chat" + OFF)
    mine = s.put(row("personal", P), until=99)
    s.put(P + "personal" + OFF + "  8b07d4e5  Holiday plan")
    s.skip()
    s.t = 1.0
    s.say("switch to work")
    s.out("● Moving this chat from personal to work when this reply ends.",
          "  Same chat, same name, same ID (3f9a1c20); no copy.", wait=1.8)
    s.items[1] = s.items[1][:1] + (s.t,) + s.items[1][2:]
    moved = s.t + 1.8
    s.put(DIM + "moving" + OFF + "    3f9a1c20  Quarterly report", row=mine, until=moved)
    s.put(row("work", W) + "   \033[32msame row, same ID: open it again" + OFF, row=mine, at=moved)
    s.skip()
    a = s.put(usage("claude", "personal", 92, 41, True), at=0, until=moved)
    b = s.put(usage("claude2", "work", 18, 35, False, 180), at=0, until=moved)
    s.put(usage("claude2", "work", 18, 35, True), row=a, at=moved)
    s.put(usage("claude", "personal", 92, 41, False, 60), row=b, at=moved)
    s.t = moved
    s.write()


def bars():
    s = Scene("usage", "status line, at the bottom of every chat", "The usage bars of both accounts. The personal 5-hour bar "
              "fills from green to orange to red, then the chat moves to the work account, which has more usage left.")
    steps = [(12, 30), (34, 32), (58, 35), (71, 37), (83, 39), (94, 41)]
    s.skip(4)
    a, b = s.row, s.row + 1
    for i, (h, d) in enumerate(steps):
        end = s.t + 0.9
        last = i == len(steps) - 1
        s.put(usage("claude", "personal", h, d, True), row=a, until=None if last else end)
        s.put(usage("claude2", "work", 18, 35, False, 60 + 60 * i), row=b, until=None if last else end)
        s.t = end
    s.row = 0
    s.say("switch to the account with more usage")
    s.out("● Moving this chat from personal to work when this reply ends.", wait=1.6)
    for i, it in enumerate(s.items):
        if it[2] in (a, b) and it[1] is None:
            s.items[i] = it[:1] + (s.t,) + it[2:]
    s.put(usage("claude2", "work", 18, 35, True), row=a)
    s.put(usage("claude", "personal", 94, 41, False, 120), row=b)
    s.write()


def connector():
    s = Scene("connector", "a connector on the other account", "A personal chat asks for a Jira issue. Jira is connected "
              "on work only, so a small model reads it on work and only the answer comes back. The chat stays on personal.")
    s.put("Chat on " + P + "personal" + OFF, row=0, until=99)
    s.row = 2
    s.t = .8
    s.say("what's the status of PROJ-1234?")
    s.out("● " + DIM + "clam route atlassian mcp" + OFF, wait=.6)
    s.out("  Atlassian MCP: work.", "  read: getJiraIssue, searchJiraIssuesUsingJql, ...", wait=.8)
    s.out("● " + DIM + 'clam ask "atlassian mcp" --tools getJiraIssue "Get PROJ-1234. Return: status, owner"' + OFF, wait=1.6)
    s.out("  In review, Rina", DIM + "  [clam ask: Atlassian MCP on work, haiku, 1 tool, 9.1 s, 10k tokens there]" + OFF, wait=.8)
    s.items[0] = s.items[0][:1] + (s.t,) + s.items[0][2:]
    s.put("Chat on " + P + "personal" + OFF + "   \033[32mstays here; Jira was read on work" + OFF, row=0)
    s.out("● PROJ-1234 is in review, with Rina.")
    s.write()


def chats():
    s = Scene("list", "which chat uses which account", "The list command shows the account of every background chat.")
    s.say("which chats are on work?")
    s.out("● " + DIM + "clam list" + OFF, wait=.5)
    s.out(P + "  personal" + OFF + "  8b07d4e5  Holiday plan", P + "  personal" + OFF + "  c2e61f03  Slide template",
          W + "  work    " + OFF + "  3f9a1c20  Quarterly report", W + "  work    " + OFF + "  a91d5b7c  Voucher rules", wait=.8)
    s.out("● Two chats are on work: Quarterly report and Voucher rules.")
    s.say("move Slide template to work")
    s.out("● Slide template: moved to work (ID c2e61f03).")
    s.write()


def memory():
    s = Scene("memory", "chat memory, separated by account", "A search on the work account finds a decision from a past chat. "
              "The same search on the personal account finds nothing until the project is shared.")
    s.out("Chat on " + W + "work" + OFF, wait=.4)
    s.say("what did we decide about voucher rules?")
    s.out("● " + DIM + "clam memory search voucher rules" + OFF, wait=.5)
    s.out("  [a91d5b7c] Voucher rules, 05 Jan 14:20, claude: one voucher per order, 90 days", wait=.6)
    s.out("● One voucher per order, valid for 90 days. Decided on 5 January.", wait=1.6)
    s.skip()
    s.out("Chat on " + P + "personal" + OFF, wait=.4)
    s.say("what did we decide about voucher rules?")
    s.out("● " + DIM + "clam memory search voucher rules" + OFF, wait=.5)
    s.out("  Nothing found in the chats personal can see in this project (try --all-projects)", wait=.6)
    s.write()


def notes():
    s = Scene("notes", "a new chat that already knows", "With memory on, a new chat starts with short notes on the last chats of the project.")
    s.say("turn memory on")
    s.out("● " + DIM + "clam memory on" + OFF, "  Memory is on for new chats.", wait=1.4)
    s.skip()
    s.out(DIM + "New chat. Given to Claude at the start:" + OFF, wait=.3)
    s.out("- [a91d5b7c] Voucher rules, 05 Jan 14:20", "  Last ask: write the rules down",
          "  Ended with: rules saved in voucher-rules.md",
          "- [3f9a1c20] Quarterly report, 04 Jan 17:05", "  Last ask: check the totals", "  Ended with: totals match, chart 3 still to do")
    s.skip()
    s.say("what is left on the report?")
    s.out("● Chart 3. The totals already match.")
    s.write()


def doctor():
    s = Scene("doctor", "health check", "The doctor command checks that the two logins are separate. Every line says OK.")
    ok = "\033[32mOK\033[0m   "
    s.say("clam doctor", mark="$ ")
    s.out(ok + "claude (personal): logged in, plan pro", ok + "claude Keychain item 'Claude Code-credentials' present",
          ok + "claude2 (work): logged in, plan team", ok + "claude2 Keychain item 'Claude Code-credentials-1a2b3c4d' present",
          ok + "logins are separate", ok + "status line: ...", ok + "claude2 on PATH: ~/.local/bin/claude2",
          "Use the status line for usage. Built-in /usage shares one cache across both accounts.", gap=.45)
    s.write()


def flow():
    """Auto-routing as an animated sequence diagram: lanes, messages that appear one by one, a dot along each arrow."""
    lanes = [("You", "", "#e6edf3"), ("Chat", "personal · Opus", COLORS["34"]), ("clam", "this computer", "#d97757"),
             ("Haiku", "work", COLORS["35"]), ("Jira", "work connector", COLORS["35"])]
    X = [78, 235, 392, 549, 705]   # 5 lanes, boxes 124 wide, 16 px from each edge
    top, row = 128, 24
    steps = []   # (at, kind, data)
    t = [0.6]

    def msg(a, b, label, back=False, gap=1.25, color=None):
        steps.append((t[0], "msg", (a, b, label, back, color)))
        t[0] += gap

    def note(text, gap=1.0, color="#8b949e"):
        steps.append((t[0], "note", (text, color)))
        t[0] += gap
    note("1  clam start: personal 23% weekly, work 75%  ->  new chat on personal, with Opus", 1.8, COLORS["32"])
    msg(0, 1, "comments on PROJ-123?")
    msg(1, 2, "clam route atlassian mcp")
    msg(2, 1, "on work, 28 tools · 0 tokens", True)
    msg(1, 2, "clam ask, 2 tools, plan")
    msg(2, 3, "plan + only 2 tools")
    msg(3, 4, "get cloudId", gap=.9)
    msg(3, 4, "listJiraIssueComments", gap=.9)
    msg(4, 2, "raw comments -> saved file", True, color=COLORS["208"])
    msg(3, 2, "SAVED: 2-line summary", True)
    msg(2, 1, "summary + path · ~80 tokens", True, color=COLORS["32"])
    msg(1, 2, "grep the file", gap=.9)
    msg(2, 1, "1 line", True, gap=.9)
    msg(1, 0, "the answer", True, gap=1.4)
    note("2  same request within 30 minutes", 1.0)
    msg(1, 2, "clam ask (same)", gap=.9)
    msg(2, 1, "from the saved file · 0 tokens", True, color=COLORS["32"], gap=1.6)
    total = t[0] + 5.0
    pct = lambda v: "%.2f%%" % (100.0 * v / total)
    width = 783
    ys, y = [], top
    for at, kind, data in steps:   # a note gets extra room above and below
        y += 12 if kind == "note" and ys else 0
        ys.append(y)
        y += row + (8 if kind == "note" else 0)
    height = y + 52
    css, body = [], []

    def show(i, at):   # appear at `at`, stay to the end of the loop
        css.append("@keyframes f%d{0%%,%s{opacity:0}%s,%s{opacity:1}100%%{opacity:0}}#f%d{opacity:0;animation:f%d %.2fs linear infinite}"
                   % (i, pct(at), pct(at + .25), pct(total - .5), i, i, total))
    for i, (name, sub, color) in enumerate(lanes):
        x = X[i]
        body.append('<rect x="%d" y="50" width="124" height="42" rx="8" fill="#161b22" stroke="%s"/>' % (x - 62, color))
        body.append('<text x="%d" y="68" text-anchor="middle" fill="%s" font-weight="700">%s</text>' % (x, color, name))
        if sub:
            body.append('<text x="%d" y="84" text-anchor="middle" fill="#8b949e" class="u">%s</text>' % (x, html.escape(sub)))
        body.append('<path d="M%d 92V%d" stroke="#30363d" stroke-dasharray="3 4"/>' % (x, height - 44))
    for i, (at, kind, data) in enumerate(steps):
        y = ys[i]
        if kind == "note":
            text, color = data
            body.append('<g id="f%d"><text x="18" y="%d" fill="%s" class="s">%s</text></g>' % (i, y + 4, color, html.escape(text)))
            show(i, at)
            continue
        a, b, label, back, color = data
        x1, x2 = X[a] + (6 if b > a else -6), X[b] + (-6 if b > a else 6)
        color = color or ("#8b949e" if back else "#e6edf3")
        head = "M%d %dl%d -4v8z" % (x2, y, -7 if b > a else 7)
        body.append('<g id="f%d"><text x="%d" y="%d" text-anchor="middle" fill="%s" class="s">%s</text>'
                    '<path d="M%d %dH%d" stroke="%s" stroke-width="1.5"%s/><path d="%s" fill="%s"/></g>'
                    % (i, (x1 + x2) / 2, y - 5, color, html.escape(label), x1, y, x2, color,
                       ' stroke-dasharray="5 4"' if back else "", head, color))
        show(i, at)
        # a dot runs along the arrow once, when it appears
        css.append("@keyframes d%d{0%%,%s{transform:translateX(0);opacity:0}%s{opacity:1}%s{transform:translateX(%dpx);opacity:1}"
                   "%s,100%%{transform:translateX(%dpx);opacity:0}}#d%d{animation:d%d %.2fs linear infinite;opacity:0}"
                   % (i, pct(at), pct(at + .02), pct(at + .55), x2 - x1, pct(at + .6), x2 - x1, i, i, total))
        body.append('<circle id="d%d" cx="%d" cy="%d" r="4" fill="%s"/>' % (i, x1, y, color))
    end = t[0] - .2
    body.append('<g id="fe"><text x="18" y="%d" class="s" fill="#e6edf3">This chat read about 80 tokens. Work used 22k, '
                'mostly cached, in 14 s. The repeat: 0.</text></g>' % (height - 18))
    css.append("@keyframes fe{0%%,%s{opacity:0}%s,%s{opacity:1}100%%{opacity:0}}#fe{opacity:0;animation:fe %.2fs linear infinite}"
               % (pct(end), pct(end + .3), pct(total - .5), total))
    title = "auto-route: a connector on the other account"
    alt = ("Animated sequence: clam start puts a new chat on personal, the account with more usage left. The chat asks for "
           "the comments of a Jira issue. clam route finds Jira on work at no token cost; clam ask runs a short plan with "
           "Haiku on work, with only two tools. The raw comments go to a saved file; the chat gets a two-line summary and "
           "the path, greps one line, and answers. The same request again comes from the file with no tokens.")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="%s">'
           "<title>%s</title><style>text{font:14px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}"
           ".s{font-size:12px}.u{font-size:11px}%s@media(prefers-reduced-motion:reduce){*{animation:none!important;opacity:1!important}}</style>"
           '<rect x=".5" y=".5" width="%d" height="%d" rx="10" fill="%s" stroke="#30363d"/><path d="M1 36h%d" stroke="#30363d"/>'
           '<circle cx="20" cy="18" r="5.5" fill="#ff5f57"/><circle cx="38" cy="18" r="5.5" fill="#febc2e"/>'
           '<circle cx="56" cy="18" r="5.5" fill="#28c840"/>'
           '<text x="%d" y="23" text-anchor="middle" fill="#8b949e">%s</text>%s</svg>\n') % (
        width, height, width, height, html.escape(alt), html.escape(alt), "".join(css), width - 1, height - 1, BG,
        width - 2, width // 2, html.escape(title), "".join(body))
    with open(os.path.join(HERE, "flow.svg"), "w") as f:
        f.write(svg)


if __name__ == "__main__":
    for scene in (move, bars, connector, chats, memory, notes, doctor, flow):
        scene()
