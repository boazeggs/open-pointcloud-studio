"""Test the published DMG using normal browser download and Launch Services."""
import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import time

temp = Path(os.environ["RUNNER_TEMP"])
scan = temp / "room_scan1.pcd"
asset = "open-pointcloud-studio_2026.48.0_macos-universal.dmg"
downloads = Path.home() / "Downloads"
dmg = downloads / asset
app = Path.home() / "Applications/Open Pointcloud Studio.app"
gui = runpy.run_path(str(Path(__file__).with_name("gui-smoke.py")))
profile = temp / "studio-profile"
expected_dmg = "7facef62cbd6dc3dbce8b79a052ca4bc6b5db2b1c55a8f0c8a7ca75e5793b430"
expected_scan = "52c373a67d8beaa318b5e8c024f06e219f14acc1db28fa7333ff5dc73840428b"


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def verify_hash(path, expected):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == expected, f"SHA-256 mismatch for {path.name}"
    print(path.name, digest)


def wait_for(test, mode):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        result = test()
        if result:
            return result
        subprocess.run([temp / "dialog", mode], timeout=12, check=True)
        time.sleep(1)
    subprocess.run(["screencapture", "-x", f"proof/{mode}-timeout.png"])
    raise RuntimeError(f"Timed out in {mode}")


assert not dmg.exists() and not app.exists() and not profile.exists()
verify_hash(scan, expected_scan)
print("macOS", output("sw_vers", "-productVersion"), "Safari", output("/usr/libexec/PlistBuddy", "-c", "Print CFBundleShortVersionString", "/Applications/Safari.app/Contents/Info.plist"))
print("Gatekeeper:", output("spctl", "--status"))
url = "https://github.com/OpenAEC-Foundation/open-pointcloud-studio/releases/download/v2026.48.0/" + asset
subprocess.run(["open", "-a", "Safari", url], check=True)
wait_for(dmg.is_file, "download")
verify_hash(dmg, expected_dmg)
quarantine = output("xattr", "-p", "com.apple.quarantine", dmg)
print("DMG quarantine", quarantine)
assert quarantine.split(";")[2] == "Safari"
print(output("spctl", "--assess", "--verbose=4", "--type", "open", "--context", "context:primary-signature", dmg))
print(output("xcrun", "stapler", "validate", dmg))

mount = temp / "studio-volume"
mount.mkdir()
app.parent.mkdir(exist_ok=True)
subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, dmg], check=True)
try:
    subprocess.run(["ditto", "--rsrc", "--extattr", mount / app.name, app], check=True)
finally:
    subprocess.run(["hdiutil", "detach", mount], check=True)
q = subprocess.run(["xattr", "-p", "com.apple.quarantine", app], capture_output=True, text=True)
print("Copied app quarantine", q.stdout.strip() if q.returncode == 0 else "absent")
subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
signature = output("codesign", "-dv", "--verbose=4", app)
assert "TeamIdentifier=7KFV4QY98M" in signature.splitlines()
print(output("spctl", "--assess", "--verbose=4", "--type", "execute", app))
print(output("xcrun", "stapler", "validate", app))

config = profile / "config"
cache = profile / "cache"
environment = {**os.environ, "XDG_CONFIG_HOME": str(config), "XDG_CACHE_HOME": str(cache)}
opener = subprocess.Popen(["open", "-n", "-a", app, "--env", f"XDG_CONFIG_HOME={config}", "--env", f"XDG_CACHE_HOME={cache}", scan])
instance = wait_for(lambda: next(config.glob("open-pointcloud-studio-native/instances/instance-*.json"), None), "launch")
assert opener.wait(timeout=15) == 0
pid = int(instance.stem.split("-")[-1])
server = gui["Server"](str(app / "Contents/MacOS/open-pointcloud-studio"), environment)
try:
    initialized = server.request("initialize", {"protocolVersion":"2025-11-25", "clientInfo":{"name":"safari-install","version":"1"}, "capabilities":{}})
    version = initialized["serverInfo"]["version"]
    assert version == "2026.48.0"
    server.notify("notifications/initialized")
    server.tool("select_instance", pid=pid)
    for _ in range(90):
        clouds = server.tool("status")["result"]["clouds"]
        if len(clouds) == 1 and os.path.samefile(clouds[0]["path"], scan) and clouds[0]["points"] == 112586:
            break
        time.sleep(.5)
    else:
        raise RuntimeError("Room scan did not open with exactly 112586 points")
    server.tool("zoom_all")
    server.tool("set_point_size", size=3)
    images = []
    for visible in (True, False):
        server.tool("set_visible", index=0, visible=visible)
        assert server.tool("wait_until_idle", timeout_seconds=60)["idle"]
        path = Path("proof", "room.png" if visible else "hidden.png").resolve()
        server.tool("screenshot", path=str(path), max_edge=1024)
        images.append(gui["read_png"](path))
    assert images[0][:2] == images[1][:2]
    changed = sum(a != b for a,b in zip(images[0][2], images[1][2]))
    assert changed > 1000
    print(f"Studio {version}, 112586 points, viewport {images[0][:2]}, changed pixels {changed}")
finally:
    server.close()
    gui["end_process"](pid)
