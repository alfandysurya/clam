// Menu bar view of clam: usage of both accounts and which chats use which login.
// Built and started by `clam menubar`. All data comes from `clam status --json`.
import Cocoa

struct Window: Decodable { let used_percentage: Double; let resets_at: Double }
struct Account: Decodable { let name: String; let label: String; let updated_at: Double?; let logged_in: Bool?; let five_hour: Window?; let seven_day: Window? }
struct Chat: Decodable { let id: String; let name: String; let account: String }
struct Snapshot: Decodable { let now: Double; let accounts: [Account]; let chats: [Chat] }

func color(_ p: Double) -> NSColor { p < 60 ? .systemGreen : p < 85 ? .systemYellow : .systemRed }
func highest(_ a: Account) -> Double { max(a.five_hour?.used_percentage ?? 0, a.seven_day?.used_percentage ?? 0) }

let mono = NSFont.monospacedSystemFont(ofSize: 13, weight: .regular)
let dim: [NSAttributedString.Key: Any] = [.font: mono, .foregroundColor: NSColor.secondaryLabelColor]

func text(_ s: String, _ attrs: [NSAttributedString.Key: Any] = [.font: mono, .foregroundColor: NSColor.labelColor]) -> NSMutableAttributedString {
    NSMutableAttributedString(string: s, attributes: attrs)
}

func clock(_ t: Double, _ now: Double) -> String {
    let f = DateFormatter()
    f.dateFormat = t - now < 86400 ? "HH:mm" : "EEE dd"
    return f.string(from: Date(timeIntervalSince1970: t))
}

func ago(_ t: Double?, _ now: Double) -> String {
    guard let t = t else { return "no data yet" }
    let s = Int(now - t)
    return s < 120 ? "live" : s < 3600 ? "\(s / 60)m ago" : s < 86400 ? "\(s / 3600)h ago" : "\(s / 86400)d ago"
}

func bar(_ label: String, _ w: Window?, _ now: Double) -> NSAttributedString {
    let out = text(label + "  ")
    guard let w = w else { return { out.append(text("new window", dim)); return out }() }
    let p = min(100, max(0, w.used_percentage)), n = Int(p / 10 + 0.5)
    out.append(text(String(repeating: "█", count: n), [.font: mono, .foregroundColor: color(p)]))
    out.append(text(String(repeating: "░", count: 10 - n), dim))
    out.append(text(String(format: " %3d%%", Int(p)), [.font: mono, .foregroundColor: color(p)]))
    out.append(text("  resets " + clock(w.resets_at, now), dim))
    return out
}

final class App: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    let clam = Bundle.main.object(forInfoDictionaryKey: "ClamCommand") as? String ?? "clam"
    lazy var command = ProcessInfo.processInfo.environment["CLAUDE_ACCOUNTS_COMMAND"] ?? clam + " status --json"   // override: checks with made-up data
    var snap: Snapshot?
    var failed = false
    var busy = false

    func applicationDidFinishLaunching(_ n: Notification) {
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        draw()
        refresh()
        Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.refresh() }
    }

    func menuWillOpen(_ m: NSMenu) { refresh() }

    func refresh() {
        if busy { return }
        busy = true
        let command = self.command
        DispatchQueue.global().async {
            let p = Process(), out = Pipe()
            p.executableURL = URL(fileURLWithPath: "/bin/sh")
            p.arguments = ["-c", command]
            p.standardOutput = out
            p.standardError = FileHandle.nullDevice
            var snap: Snapshot?
            if (try? p.run()) != nil {
                let data = out.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                snap = try? JSONDecoder().decode(Snapshot.self, from: data)
            }
            DispatchQueue.main.async {
                self.busy = false
                self.failed = snap == nil
                if let s = snap { self.snap = s }
                self.draw()
            }
        }
    }

    // Menu bar: the higher of the 5-hour and weekly use, per account. P = personal, W = work.
    func title(_ s: Snapshot) -> NSAttributedString {
        let font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        let out = NSMutableAttributedString()
        for (i, a) in s.accounts.enumerated() {
            let p = highest(a)
            out.append(NSAttributedString(string: (i > 0 ? "  " : "") + String(a.label.prefix(1)).uppercased() + " ",
                                          attributes: [.font: font, .foregroundColor: NSColor.secondaryLabelColor]))
            out.append(NSAttributedString(string: "\(Int(p))%",
                                          attributes: [.font: font, .foregroundColor: p < 60 ? NSColor.labelColor : color(p)]))
        }
        return out
    }

    func add(_ s: NSAttributedString, action: Selector? = nil, key: String = "") {
        let i = NSMenuItem(title: s.string, action: action, keyEquivalent: key)
        i.attributedTitle = s
        i.target = self
        menu.addItem(i)
    }

    func draw() {
        menu.removeAllItems()
        guard let s = snap else {
            item.button?.title = "Claude …"
            add(text(failed ? "Could not read usage. Run: clam doctor" : "Loading…", dim))
            return footer()
        }
        item.button?.attributedTitle = title(s)
        let now = Date().timeIntervalSince1970
        for a in s.accounts {
            let head = text(a.label, [.font: NSFont.boldSystemFont(ofSize: 13), .foregroundColor: NSColor.labelColor])
            head.append(text("  " + a.name + " · " + (a.logged_in == false ? "not logged in" : ago(a.updated_at, now)), dim))
            add(head)
            add(bar("5h", a.five_hour, now))
            add(bar("7d", a.seven_day, now))
            let chats = s.chats.filter { $0.account == a.label }
            let sub = NSMenu()
            sub.autoenablesItems = false
            for c in chats.sorted(by: { $0.name.lowercased() < $1.name.lowercased() }) {
                let i = NSMenuItem(title: (c.name.isEmpty ? "untitled" : c.name) + "   " + c.id, action: #selector(copyID(_:)), keyEquivalent: "")
                i.representedObject = c.id
                i.target = self
                i.toolTip = "Click to copy: claude attach " + c.id
                sub.addItem(i)
            }
            let i = NSMenuItem(title: "\(chats.count) chat\(chats.count == 1 ? "" : "s") on \(a.label)", action: nil, keyEquivalent: "")
            if !chats.isEmpty { i.submenu = sub }
            menu.addItem(i)
            let auth = NSMenuItem(title: a.logged_in == false ? "Log in to \(a.label)…" : "Log out of \(a.label)…",
                                  action: a.logged_in == false ? #selector(login(_:)) : #selector(logout(_:)), keyEquivalent: "")
            auth.representedObject = a.label
            auth.target = self
            menu.addItem(auth)
            menu.addItem(.separator())
        }
        if failed { add(text("Last refresh failed; showing older numbers", dim)) }
        add(text("Menu bar: the higher of 5h and 7d · switch: say \"switch to work\" in a chat", dim))
        footer()
    }

    func footer() {
        menu.addItem(.separator())
        add(NSAttributedString(string: "Refresh"), action: #selector(refreshNow), key: "r")
        add(NSAttributedString(string: "Quit"), action: #selector(quit), key: "q")
    }

    @objc func copyID(_ sender: NSMenuItem) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString("claude attach " + (sender.representedObject as? String ?? ""), forType: .string)
    }

    // Login needs a browser and a terminal: a small .command file opens Terminal with `clam login <account>`.
    @objc func login(_ sender: NSMenuItem) {
        let label = sender.representedObject as? String ?? ""
        let file = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("clam-login-\(label).command")
        try? "#!/bin/sh\n\(clam) login \(label)\n".write(to: file, atomically: true, encoding: .utf8)
        try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: file.path)
        NSWorkspace.shared.open(file)
    }

    @objc func logout(_ sender: NSMenuItem) {
        let label = sender.representedObject as? String ?? ""
        let alert = NSAlert()
        alert.messageText = "Log out of \(label)?"
        alert.informativeText = "Chats on \(label) stop working until you log in again. Chats on the other account keep working."
        alert.addButton(withTitle: "Log out")
        alert.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", clam + " logout " + label]
        p.terminationHandler = { _ in DispatchQueue.main.async { self.refresh() } }
        try? p.run()
    }

    @objc func refreshNow() { refresh() }
    @objc func quit() { NSApp.terminate(nil) }
}

// CLAUDE_ACCOUNTS_PREVIEW=<file.png> <app>: draw the title and the menu into a PNG and exit (for checks).
func preview(_ path: String, _ a: App) {
    guard let s = a.snap else { exit(1) }
    var rows: [NSAttributedString] = [a.title(s), NSAttributedString(string: "")]
    let plain: [NSAttributedString.Key: Any] = [.foregroundColor: NSColor.labelColor]
    rows += a.menu.items.map { $0.isSeparatorItem ? NSAttributedString(string: "────────", attributes: plain) : $0.attributedTitle ?? NSAttributedString(string: $0.title + ($0.submenu != nil ? "  ›" : ""), attributes: [.font: NSFont.menuFont(ofSize: 13), .foregroundColor: NSColor.labelColor]) }
    let size = NSSize(width: 640, height: rows.count * 22 + 16)
    let img = NSImage(size: size, flipped: true) { _ in
        NSColor.windowBackgroundColor.setFill()
        NSRect(origin: .zero, size: size).fill()
        for (i, r) in rows.enumerated() { r.draw(at: NSPoint(x: 12, y: 8 + i * 22)) }
        return true
    }
    let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
    try? rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
    exit(0)
}

let app = NSApplication.shared
let delegate = App()
if let path = ProcessInfo.processInfo.environment["CLAUDE_ACCOUNTS_PREVIEW"] {
    delegate.refresh()
    Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { _ in if delegate.snap != nil { preview(path, delegate) } }
}
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
