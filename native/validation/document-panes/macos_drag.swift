import AppKit
import CoreGraphics
import Foundation

func stop(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}
guard CGPreflightPostEventAccess() else { stop("The runner has no permission to send pointer events.") }
let pid = Int32(CommandLine.arguments[1])!
let label = CommandLine.arguments[2]
let app = NSRunningApplication(processIdentifier: pid)!
app.activate(options: [.activateIgnoringOtherApps])
Thread.sleep(forTimeInterval: 0.4)
guard app.isActive else { stop("Studio is not the frontmost application.") }
let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)! as! [[String: Any]]
guard let window = windows.first(where: { ($0[kCGWindowOwnerPID as String] as? Int32) == pid && ($0[kCGWindowLayer as String] as? Int) == 0 }),
      let bounds = window[kCGWindowBounds as String] as? [String: Double],
      let x = bounds["X"], let y = bounds["Y"], let w = bounds["Width"], let h = bounds["Height"]
else { stop("Studio's onscreen window was not found.") }
let midY = (152 + h - 22) / 2
let start: CGPoint
let end: CGPoint
switch label {
case "plan": start = CGPoint(x:135, y:168); end = CGPoint(x:w/2,y:h-45)
case "elevation": start = CGPoint(x:395,y:midY+10); end = CGPoint(x:w-253,y:midY+80)
case "photo": start = CGPoint(x:395,y:168); end = CGPoint(x:w-253,y:(168+midY)/2)
default: stop("Unknown gesture.")
}
func send(_ type: CGEventType, _ at: CGPoint) {
    let point = CGPoint(x:x+at.x,y:y+at.y)
    guard CGDisplayBounds(CGMainDisplayID()).contains(point) else { stop("Gesture outside the screen.") }
    let e = CGEvent(mouseEventSource:nil,mouseType:type,mouseCursorPosition:point,mouseButton:.left)!
    e.post(tap:.cghidEventTap)
    Thread.sleep(forTimeInterval:0.15)
}
send(.mouseMoved,start)
send(.leftMouseDown,start)
send(.leftMouseDragged,CGPoint(x:start.x+12,y:start.y))
for step in 1...6 {
    let t = Double(step)/6
    send(.leftMouseDragged,CGPoint(x:start.x+(end.x-start.x)*t,y:start.y+(end.y-start.y)*t))
}
send(.leftMouseUp,end)
send(.mouseMoved,CGPoint(x:5,y:5))
print(String(data:try! JSONSerialization.data(withJSONObject:["label":label,"bounds":bounds,"start":[start.x,start.y],"end":[end.x,end.y]]),encoding:.utf8)!)
