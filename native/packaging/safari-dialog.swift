import Vision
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

// Some system dialogs are visible on the desktop but absent from the AX tree.
// Only click the OCR-located Open button when the complete matching prompt is visible.
if !download {
    let screenshot = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("studio-confirmation.png")
    let grab = Process()
    grab.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
    grab.arguments = ["-x", "-D", "1", screenshot.path]
    try grab.run()
    grab.waitUntilExit()
    if grab.terminationStatus != 0 { exit(0) }
    defer { try? FileManager.default.removeItem(at: screenshot) }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    try VNImageRequestHandler(url: screenshot).perform([request])
    let lines = (request.results ?? []).compactMap { item in item.topCandidates(1).first.map { ($0.string.lowercased(), item.boundingBox) } }
    let text = lines.map { $0.0 }.joined(separator: " ")
    guard text.contains("open pointcloud studio"), text.contains("downloaded from the internet"),
          text.contains("are you sure you want to open it"), text.contains("safari downloaded"),
          text.contains("apple checked"), lines.contains(where: { $0.0 == "cancel" }),
          let button = lines.first(where: { $0.0 == "open" })?.1 else { exit(0) }
    let bounds = CGDisplayBounds(CGMainDisplayID())
    let point = CGPoint(x: bounds.minX + button.midX * bounds.width, y: bounds.minY + (1 - button.midY) * bounds.height)
    let proof = URL(fileURLWithPath: "proof/first-launch-confirmation.png")
    if !FileManager.default.fileExists(atPath: proof.path) {
        try FileManager.default.copyItem(at: screenshot, to: proof)
    }
    print("Observed the macOS internet-download confirmation for Open Pointcloud Studio. Clicked Open.")
    for type in [CGEventType.leftMouseDown, CGEventType.leftMouseUp] {
        CGEvent(mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: .left)?.post(tap: .cghidEventTap)
        usleep(100000)
    }
}
