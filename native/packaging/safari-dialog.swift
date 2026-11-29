import AppKit
import ApplicationServices
import Foundation

func attribute(_ node: AXUIElement, _ key: CFString) -> CFTypeRef? {
    var value: CFTypeRef?
    _ = AXUIElementCopyAttributeValue(node, key, &value)
    return value
}
func nodes(_ root: AXUIElement, depth: Int = 0) -> [AXUIElement] {
    if depth > 13 { return [] }
    return [root] + ((attribute(root, kAXChildrenAttribute as CFString) as? [AXUIElement]) ?? [])
        .flatMap { nodes($0, depth: depth + 1) }
}
let download = CommandLine.arguments.last == "download"
for app in NSWorkspace.shared.runningApplications {
    let id = app.bundleIdentifier ?? ""
    let agents = ["com.apple.CoreServicesUIAgent", "com.apple.SecurityAgent", "com.apple.finder"]
    if !(download ? id == "com.apple.Safari" : agents.contains(id)) { continue }
    let appNode = AXUIElementCreateApplication(app.processIdentifier)
    AXUIElementSetMessagingTimeout(appNode, 1)
    for window in attribute(appNode, kAXWindowsAttribute as CFString) as? [AXUIElement] ?? [] {
        let items = nodes(window)
        let labels = items.flatMap { n in [kAXTitleAttribute,kAXValueAttribute,kAXDescriptionAttribute].compactMap { attribute(n, $0 as CFString) as? String } }
        let title = labels.joined(separator: " ").lowercased()
        let matches = download ? (title.contains("allow downloads") || title.contains("allow you to download") || (title.contains("download") && title.contains("do you want to allow"))) : (title.contains("open pointcloud studio") && title.contains("downloaded from the internet"))
        guard matches else { continue }
        let wanted = download ? "Allow" : "Open"
        for item in items where attribute(item,kAXRoleAttribute as CFString) as? String == "AXButton" && attribute(item,kAXTitleAttribute as CFString) as? String == wanted {
            print("Observed scoped dialog from \(id), button \(wanted).")
            let shot = Process()
            shot.executableURL = URL(fileURLWithPath:"/usr/sbin/screencapture")
            shot.arguments = ["-x",download ? "proof/download-confirmation.png" : "proof/first-launch-confirmation.png"]
            try? shot.run()
            shot.waitUntilExit()
            guard AXUIElementPerformAction(item,kAXPressAction as CFString) == .success else { exit(1) }
            exit(0)
        }
    }
}
