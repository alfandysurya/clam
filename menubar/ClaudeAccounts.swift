// clam in the menu bar: usage of both Claude accounts, their chats, log in/out and chat sync.
// Built and started by `clam menubar`. All data comes from `clam status --json`; actions run `clam ...`.
import Cocoa
import SwiftUI

struct Window: Decodable { let used_percentage: Double; let resets_at: Double }
struct Account: Decodable, Identifiable {
    let name: String; let label: String; let display: String?; let updated_at: Double?; let logged_in: Bool?
    let five_hour: Window?; let seven_day: Window?
    var id: String { name }
    var title: String { display ?? label }
    var highest: Double { max(five_hour?.used_percentage ?? 0, seven_day?.used_percentage ?? 0) }
    // What the menu bar shows: "5h", "7d", or the higher of the two (the one closest to blocking you).
    func use(_ limit: String) -> Double {
        limit == "5h" ? five_hour?.used_percentage ?? 0 : limit == "7d" ? seven_day?.used_percentage ?? 0 : highest
    }
}
struct Chat: Decodable, Identifiable { let id: String; let name: String; let account: String }
struct Sync: Decodable { let on: Bool; let at: Double? }
struct Health: Decodable { let ok: Bool; let problems: [String] }
struct Auto: Decodable { let on: Bool; let at: Int?; let limit: String? }
struct Snapshot: Decodable { let now: Double; let accounts: [Account]; let chats: [Chat]; let sync: Sync?; let auto: Auto? }

// "at 70% weekly · personal over": what clam auto watches, and which account has passed it.
func autoText(_ au: Auto, _ accounts: [Account]) -> String {
    guard au.on, let at = au.at else { return "off · clam auto on" }
    let lim = au.limit ?? "higher"
    let over = accounts.filter { $0.logged_in != false && $0.use(lim) >= Double(at) }.map { $0.title }
    return "at \(at)% " + (lim == "7d" ? "weekly" : lim == "5h" ? "5-hour" : "of 5h/7d") + (over.isEmpty ? "" : " · " + over.joined(separator: ", ") + " over")
}

// Orange, not yellow: yellow is unreadable on a light menu bar and light panel.
func color(_ p: Double) -> Color { p < 60 ? .green : p < 85 ? .orange : .red }
func nsColor(_ p: Double) -> NSColor { p < 60 ? .systemGreen : p < 85 ? .systemOrange : .systemRed }

func clock(_ t: Double) -> String {
    let f = DateFormatter()
    f.dateFormat = t - Date().timeIntervalSince1970 < 86400 ? "HH:mm" : "EEE d"
    return f.string(from: Date(timeIntervalSince1970: t))
}

func ago(_ t: Double?) -> String {
    guard let t = t else { return "no data yet" }
    let s = Int(Date().timeIntervalSince1970 - t)
    return s < 120 ? "live" : s < 3600 ? "\(s / 60)m ago" : s < 86400 ? "\(s / 3600)h ago" : "\(s / 86400)d ago"
}

final class Model: ObservableObject {
    @Published var snap: Snapshot?
    @Published var failed = false
    @Published var syncing = false
    @Published var shown = false          // bars grow from 0 each time the panel opens
    @Published var copied: String?
    @Published var open: Set<String> = []     // accounts whose chat list is open
    @Published var moving: String?            // chat being moved
    @Published var editing: String?           // account whose name is being edited
    @Published var draft = ""
    @Published var health: Health?
    var healthAt = Date.distantPast
    var alerted = Set(UserDefaults.standard.stringArray(forKey: "alerted") ?? [])
    let previewing = ProcessInfo.processInfo.environment["CLAUDE_ACCOUNTS_PREVIEW"] != nil
    @Published var barMode = UserDefaults.standard.string(forKey: "barMode") ?? "both" {
        didSet { UserDefaults.standard.set(barMode, forKey: "barMode"); onChange() }
    }
    @Published var limit = UserDefaults.standard.string(forKey: "limit") ?? "higher" {
        didSet { UserDefaults.standard.set(limit, forKey: "limit"); onChange() }
    }
    var onChange: () -> Void = {}
    let clam = Bundle.main.object(forInfoDictionaryKey: "ClamCommand") as? String ?? "clam"
    lazy var command = ProcessInfo.processInfo.environment["CLAUDE_ACCOUNTS_COMMAND"] ?? clam + " status --json"   // override: checks with made-up data
    var busy = false

    func run(_ cmd: String, errors: Bool = false, _ done: @escaping (Data?) -> Void) {
        DispatchQueue.global().async {
            let p = Process(), out = Pipe()
            p.executableURL = URL(fileURLWithPath: "/bin/sh")
            p.arguments = ["-c", cmd]
            p.standardOutput = out
            p.standardError = errors ? out : FileHandle.nullDevice
            var data: Data?
            if (try? p.run()) != nil {
                data = out.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
            }
            DispatchQueue.main.async { done(data) }
        }
    }

    func refresh() {
        if busy { return }
        busy = true
        run(command) { data in
            self.busy = false
            let s = data.flatMap { try? JSONDecoder().decode(Snapshot.self, from: $0) }
            self.failed = s == nil
            if let s = s {
                if !self.previewing { self.alert(s) }
                self.snap = s
            }
            self.onChange()
        }
    }

    // macOS notification at 85% and 95% of a limit (once per window), and when a limit that was high resets.
    func alert(_ s: Snapshot) {
        func windows(_ a: Account) -> [(String, String, Window?)] { [("5h", "5-hour", a.five_hour), ("7d", "weekly", a.seven_day)] }
        for a in s.accounts {
            for (key, name, w) in windows(a) {
                guard let w = w else { continue }
                for t in [85.0, 95.0] where w.used_percentage >= t {
                    let k = "\(a.name)-\(key)-\(Int(w.resets_at))-\(Int(t))"
                    if alerted.insert(k).inserted {
                        notify("\(a.title): \(name) limit at \(Int(w.used_percentage))%",
                               "Resets \(clock(w.resets_at)). In a chat, say: switch to the account with more usage")
                    }
                }
            }
        }
        for old in snap?.accounts ?? [] {
            guard let new = s.accounts.first(where: { $0.name == old.name }) else { continue }
            for ((_, name, w), (_, _, nw)) in zip(windows(old), windows(new)) {
                if let w = w, w.used_percentage >= 85, nw == nil || nw!.resets_at != w.resets_at {
                    notify("\(old.title): \(name) limit reset", "Full \(name) limit available again.")
                }
            }
        }
        UserDefaults.standard.set(Array(alerted.sorted().suffix(200)), forKey: "alerted")
    }

    func notify(_ title: String, _ body: String) {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", "on run a\ndisplay notification (item 2 of a) with title (item 1 of a)\nend run", title, body]
        try? p.run()
    }

    // `clam doctor --json`, at most every 10 minutes: are the two logins still separate?
    func checkHealth() {
        if previewing || Date().timeIntervalSince(healthAt) < 600 { return }
        healthAt = Date()
        run(clam + " doctor --json") { d in self.health = d.flatMap { try? JSONDecoder().decode(Health.self, from: $0) } }
    }

    func move(_ c: Chat, to a: Account) {
        let alert = NSAlert()
        alert.messageText = "Move “\(c.name.isEmpty ? c.id : c.name)” to \(a.title)?"
        alert.informativeText = "Same chat and history, on the \(a.title) login. The whole chat is sent to that account. It closes for a few seconds."
        alert.addButton(withTitle: "Move")
        alert.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        withAnimation { moving = c.id }
        run(clam + " switch \(a.label) --session \(c.id)", errors: true) { d in
            withAnimation { self.moving = nil }
            let out = String(data: d ?? Data(), encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            self.notify(c.name.isEmpty ? c.id : c.name, out.isEmpty ? "Move finished" : out)
            self.refresh()
        }
    }

    // New chat: Terminal with that account's command (claude / claude2) in the home folder.
    func newChat(_ a: Account) {
        let file = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("clam-new-\(a.label).command")
        let start = a.name == "claude" ? "unset CLAUDE_SECURESTORAGE_CONFIG_DIR; exec claude" : "exec \(a.name)"
        try? "#!/bin/sh\ncd ~ && \(start)\n".write(to: file, atomically: true, encoding: .utf8)
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: file.path)
        NSWorkspace.shared.open(file)
    }

    func startRename(_ a: Account) { draft = a.display ?? a.label; withAnimation { editing = a.name } }

    func rename(_ a: Account) {
        let name = draft.trimmingCharacters(in: .whitespaces)
        withAnimation { editing = nil }
        run(clam + " rename \(a.label) " + name.replacingOccurrences(of: "'", with: "").split(separator: " ").map { "'\($0)'" }.joined(separator: " "),
            errors: true) { _ in self.refresh() }
    }

    func sync() {
        syncing = true
        run(clam + " sync") { _ in self.syncing = false; self.refresh() }
    }

    func copy(_ c: Chat) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString("claude attach " + c.id, forType: .string)
        withAnimation { copied = c.id }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { withAnimation { if self.copied == c.id { self.copied = nil } } }
    }

    // Login needs a browser and a terminal: a small .command file opens Terminal with `clam login <account>`.
    func login(_ a: Account) {
        let file = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("clam-login-\(a.label).command")
        try? "#!/bin/sh\n\(clam) login \(a.label)\n".write(to: file, atomically: true, encoding: .utf8)
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: file.path)
        NSWorkspace.shared.open(file)
    }

    func logout(_ a: Account) {
        let alert = NSAlert()
        alert.messageText = "Log out of \(a.title)?"
        alert.informativeText = "Chats on \(a.title) stop working until you log in again. The other account keeps working."
        alert.addButton(withTitle: "Log out")
        alert.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        run(clam + " logout " + a.label) { _ in self.refresh() }
    }
}

struct UsageBar: View {
    let label: String
    let w: Window?
    let shown: Bool
    var body: some View {
        let p = min(100, max(0, w?.used_percentage ?? 0))
        HStack(spacing: 8) {
            Text(label).font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(.secondary).frame(width: 18, alignment: .leading)
            GeometryReader { g in
                ZStack(alignment: .leading) {
                    Capsule().fill(.quaternary)
                    Capsule().fill(color(p).gradient).frame(width: shown && w != nil ? max(6, g.size.width * p / 100) : 0)
                }
            }
            .frame(height: 6)
            // Like the macOS Battery menu: plain gray numbers (readable in light mode), red only near the limit.
            Text(w == nil ? "–" : "\(Int(p))%").font(.system(size: 12)).monospacedDigit()
                .foregroundStyle(w != nil && p >= 85 ? Color.red : Color.secondary).frame(width: 36, alignment: .trailing)
            Text(w.map { clock($0.resets_at) } ?? "new").font(.system(size: 11)).foregroundStyle(.secondary).frame(width: 40, alignment: .trailing)
        }
        .contentShape(Rectangle())
        .help(w.map { "\(label == "5h" ? "5-hour" : "Weekly") limit: \(Int(p))% used, resets " +
                      Date(timeIntervalSince1970: $0.resets_at).formatted(date: .abbreviated, time: .shortened) }
              ?? "No number since the limit reset")
    }
}

struct AccountCard: View {
    @ObservedObject var model: Model
    let a: Account
    let chats: [Chat]
    var open: Bool { model.open.contains(a.name) }
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Circle().fill(a.logged_in == false ? Color.gray : color(a.highest)).frame(width: 7, height: 7)
                    .help(a.logged_in == false ? "Not logged in" : "Highest use: \(Int(a.highest))%")
                if model.editing == a.name {
                    TextField("name", text: $model.draft).textFieldStyle(.roundedBorder).font(.system(size: 12)).frame(width: 120)
                        .onSubmit { model.rename(a) }.onExitCommand { withAnimation { model.editing = nil } }
                } else {
                    Text(a.title).font(.system(size: 13, weight: .semibold))
                        .onTapGesture(count: 2) { model.startRename(a) }.help("Double-click to rename")
                }
                Text(a.logged_in == false ? "not logged in" : ago(a.updated_at)).font(.system(size: 11)).foregroundStyle(.secondary)
                    .help(a.logged_in == false ? "Log in with the person icon" : "How old these numbers are")
                Spacer()
                Button { model.newChat(a) } label: { Image(systemName: "plus.bubble").font(.system(size: 12)) }
                    .buttonStyle(.plain).foregroundStyle(.secondary).help("New chat on \(a.title)")
                    .disabled(a.logged_in == false)
                Button { a.logged_in == false ? model.login(a) : model.logout(a) } label: {
                    Image(systemName: a.logged_in == false ? "person.crop.circle.badge.plus" : "rectangle.portrait.and.arrow.right")
                        .font(.system(size: 12))
                }
                .buttonStyle(.plain).foregroundStyle(.secondary)
                .help(a.logged_in == false ? "Log in to \(a.title)" : "Log out of \(a.title)")
            }
            UsageBar(label: "5h", w: a.five_hour, shown: model.shown)
                .animation(.spring(response: 0.7, dampingFraction: 0.8), value: model.shown)
            UsageBar(label: "7d", w: a.seven_day, shown: model.shown)
                .animation(.spring(response: 0.7, dampingFraction: 0.8).delay(0.08), value: model.shown)
            Button { withAnimation(.snappy) { _ = open ? model.open.remove(a.name) : model.open.insert(a.name).memberAfterInsert } } label: {
                HStack(spacing: 4) {
                    Image(systemName: "chevron.right").font(.system(size: 9, weight: .bold)).rotationEffect(.degrees(open ? 90 : 0))
                    Text("\(chats.count) chat\(chats.count == 1 ? "" : "s")").font(.system(size: 11))
                    Spacer()
                }.contentShape(Rectangle()).foregroundStyle(.secondary)
            }.buttonStyle(.plain).disabled(chats.isEmpty)
                .help(chats.isEmpty ? "No background chats on \(a.title)" : (open ? "Hide" : "Show") + " background chats on \(a.title)")
            if open {
                let list = VStack(alignment: .leading, spacing: 2) {
                        ForEach(chats.sorted { $0.name.lowercased() < $1.name.lowercased() }) { c in
                            Button { model.copy(c) } label: {
                                HStack {
                                    Text(c.name.isEmpty ? "untitled" : c.name).lineLimit(1)
                                    Spacer()
                                    Text(model.copied == c.id ? "Copied" : c.id).font(.system(size: 10, design: .monospaced))
                                        .foregroundStyle(model.copied == c.id ? Color.green : Color.secondary)
                                    if model.moving == c.id {
                                        ProgressView().controlSize(.mini)
                                    } else if let to = model.snap?.accounts.first(where: { $0.name != a.name }) {
                                        Button { model.move(c, to: to) } label: { Image(systemName: "arrow.left.arrow.right").font(.system(size: 10)) }
                                            .buttonStyle(.plain).foregroundStyle(.secondary).help("Move to \(to.title)")
                                            .disabled(model.moving != nil || to.logged_in == false)
                                    }
                                }.font(.system(size: 12)).padding(.vertical, 3).padding(.horizontal, 6).contentShape(Rectangle())
                            }.buttonStyle(.plain).help("Click to copy: claude attach " + c.id)
                        }
                }
                Group {
                    if chats.count > 6 { ScrollView { list }.frame(height: 150) } else { list }
                }.transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(.quaternary.opacity(0.6)))
    }
}

struct Panel: View {
    @ObservedObject var model: Model
    var body: some View {
        VStack(spacing: 10) {
            HStack {
                Text("clam").font(.system(size: 13, weight: .bold, design: .rounded))
                Spacer()
                if model.failed { Text("refresh failed").font(.system(size: 10)).foregroundStyle(.red).help("clam status --json failed; retrying every 30 seconds") }
                if let h = model.health {
                    Image(systemName: h.ok && h.problems.isEmpty ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                        .font(.system(size: 12)).foregroundStyle(h.ok ? (h.problems.isEmpty ? Color.green : Color.orange) : Color.red)
                        .help(h.problems.isEmpty ? "clam doctor: all checks OK" : "clam doctor:\n" + h.problems.joined(separator: "\n"))
                }
            }
            if let s = model.snap {
                ForEach(s.accounts) { a in AccountCard(model: model, a: a, chats: s.chats.filter { $0.account == a.label }) }
                HStack(spacing: 6) {
                    Button { model.sync() } label: {
                        Label(model.syncing ? "Syncing chats…" : "Sync chats", systemImage: "arrow.triangle.2.circlepath")
                            .symbolEffect(.rotate, isActive: model.syncing)
                    }.disabled(model.syncing || s.sync?.on != true).foregroundStyle(s.sync?.on == true ? Color.accentColor : Color.secondary)
                    .help(s.sync?.on == true ? "Index this Mac's chats and send/get notes with your other devices (clam sync)" : "Sync is off. Set it up once: clam memory sync <private repo URL>")
                    Spacer()
                    Text(s.sync?.on == true ? "synced " + ago(s.sync?.at).replacingOccurrences(of: "live", with: "just now") : "off · clam memory sync <repo>").font(.system(size: 10)).foregroundStyle(.secondary)
                }.font(.system(size: 12)).buttonStyle(.plain)
                if let au = s.auto {
                    HStack(spacing: 6) {
                        Label("Auto move", systemImage: "arrow.left.arrow.right.circle")
                            .foregroundStyle(au.on ? Color.accentColor : Color.secondary)
                        Spacer()
                        Text(autoText(au, s.accounts)).font(.system(size: 10)).foregroundStyle(.secondary)
                    }.font(.system(size: 12))
                    .help(au.on ? "When a reply ends and a background chat's account is at \(au.at ?? 90)% or more, and the other is under \(max(0, (au.at ?? 90) - 10))%, the chat moves there. Change: clam auto on --at N --limit 7d|5h|higher. Off: clam auto off"
                                : "Off: chats stay on their account. Turn on: clam auto on --at 70 --limit 7d")
                }
            } else {
                ProgressView().controlSize(.small).padding()
            }
            Divider()
            HStack(spacing: 6) {
                Image(systemName: "menubar.rectangle").font(.system(size: 12)).foregroundStyle(.secondary).help("What the menu bar shows")
                Picker("", selection: $model.barMode) {
                    Text("Both accounts").tag("both")
                    ForEach(model.snap?.accounts ?? []) { a in Text(a.title + " only").tag(a.label) }
                    Text("Numbers").tag("numbers")
                }.pickerStyle(.menu).labelsHidden().fixedSize().font(.system(size: 11))
                    .help("What the menu bar shows: both accounts, one account, or numbers")
                Picker("", selection: $model.limit) {
                    Text("Higher").tag("higher")
                    Text("5-hour").tag("5h")
                    Text("Weekly").tag("7d")
                }.pickerStyle(.menu).labelsHidden().fixedSize().font(.system(size: 11))
                    .help("Which limit the menu bar shows. Higher = the one closest to blocking you")
                Spacer()
                Button { NSApp.terminate(nil) } label: { Image(systemName: "power").font(.system(size: 12)) }
                    .buttonStyle(.plain).foregroundStyle(.secondary).keyboardShortcut("q").help("Quit (until next login)")
            }
        }
        .padding(14)
        .frame(width: 320)
    }
}

final class App: NSObject, NSApplicationDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let popover = NSPopover()
    let model = Model()

    func applicationDidFinishLaunching(_ n: Notification) {
        let host = NSHostingController(rootView: Panel(model: model))
        host.sizingOptions = [.preferredContentSize]
        popover.contentViewController = host
        popover.behavior = .transient
        popover.animates = true
        item.button?.action = #selector(toggle)
        item.button?.target = self
        model.onChange = { [weak self] in self?.drawIcon() }
        drawIcon()
        model.refresh()
        model.checkHealth()
        Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.model.refresh() }
    }

    @objc func toggle() {
        guard let b = item.button else { return }
        if popover.isShown { return popover.performClose(nil) }
        model.shown = false
        model.refresh()
        model.checkHealth()
        popover.show(relativeTo: b.bounds, of: b, preferredEdge: .minY)
        NSApp.activate(ignoringOtherApps: true)
        popover.contentViewController?.view.window?.makeKey()   // tooltips only show in the key window
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { self.model.shown = true }
    }

    // Menu bar: two thin bars (personal on top), one account's bar, or numbers. Colors: orange from 60%, red from 85%.
    func drawIcon() {
        guard let b = item.button else { return }
        guard let s = model.snap else { b.image = nil; b.title = "clam"; return }
        let lim = model.limit, name = lim == "5h" ? "5-hour" : lim == "7d" ? "weekly" : "higher of 5h/7d"
        b.toolTip = s.accounts.map { "\($0.title) \(Int($0.use(lim)))%" }.joined(separator: " · ") + " (" + name + ")"
        let shown = model.barMode == "both" || model.barMode == "numbers" ? s.accounts : s.accounts.filter { $0.label == model.barMode }
        if model.barMode == "numbers" {
            let t = NSMutableAttributedString()
            for (i, a) in shown.enumerated() {
                let p = a.use(lim)
                t.append(NSAttributedString(string: (i > 0 ? " " : "") + "\(Int(p))", attributes: [
                    .font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .semibold),
                    .foregroundColor: p < 85 ? NSColor.labelColor : NSColor.systemRed]))   // yellow text is unreadable on a light menu bar
            }
            b.image = nil
            b.attributedTitle = t
            return
        }
        b.title = ""
        let rows = shown.count == 1 ? [(shown[0], CGFloat(5), CGFloat(6))] : shown.prefix(2).enumerated().map { ($1, CGFloat(3 + $0 * 6), CGFloat(4)) }
        b.image = NSImage(size: NSSize(width: 22, height: 16), flipped: true) { _ in
            for (a, y, h) in rows {
                let p = min(100, max(0, a.use(lim)))
                NSColor.labelColor.withAlphaComponent(0.35).setFill()   // track: visible on light and dark menu bars
                NSBezierPath(roundedRect: NSRect(x: 1, y: y, width: 20, height: h), xRadius: h / 2, yRadius: h / 2).fill()
                (p < 60 ? NSColor.labelColor : nsColor(p)).setFill()
                NSBezierPath(roundedRect: NSRect(x: 1, y: y, width: max(h, 20 * p / 100), height: h), xRadius: h / 2, yRadius: h / 2).fill()
            }
            return true
        }
    }
}

// CLAUDE_ACCOUNTS_PREVIEW=<file.png> <app>: draw the open panel into a PNG and exit (for checks and the README).
@MainActor func preview(_ path: String, _ m: Model) {
    m.shown = true
    m.health = Health(ok: true, problems: [])
    if let a = m.snap?.accounts.last { m.open.insert(a.name) }   // show one chat list
    let r = ImageRenderer(content: Panel(model: m).background(Color(nsColor: .windowBackgroundColor)).environment(\.colorScheme, .dark))
    r.scale = 2
    if let img = r.nsImage, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
       let png = rep.representation(using: .png, properties: [:]) {
        try? png.write(to: URL(fileURLWithPath: path))
    }
    exit(0)
}

UserDefaults.standard.register(defaults: ["NSInitialToolTipDelay": 300])   // tooltips after 0.3 s (macOS default: about 1 s)
let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.accessory)
if let path = ProcessInfo.processInfo.environment["CLAUDE_ACCOUNTS_PREVIEW"] {
    delegate.model.refresh()
    Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { _ in
        if delegate.model.snap != nil { MainActor.assumeIsolated { preview(path, delegate.model) } }
    }
}
app.run()
