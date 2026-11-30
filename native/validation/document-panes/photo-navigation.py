"""Verify issue 16, acceptance point 1, on an isolated 1800x1000 X11 display."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile
import time

from PIL import Image


HERE = Path(__file__).resolve().parent
gui = runpy.run_path(str(HERE.parents[1] / "packaging/gui-smoke.py"))
measure = runpy.run_path(str(HERE / "photo-measure.py"))
pointer, click, wait_for = (measure[key] for key in ("pointer", "click", "wait_for"))
ROOM_SHA256 = "52c373a67d8beaa318b5e8c024f06e219f14acc1db28fa7333ff5dc73840428b"


def marker(before, after):
    # The photo marker is a filled cyan circle. Compare the same area with
    # the marker absent to exclude the scan, then aim inside its solid centre.
    def cyan(pixel):
        red, green, blue = pixel
        return blue > 165 and blue - green > 34 and green - red > 65

    points = {
        (x, y)
        for y in range(210, 825) for x in range(304, 1290)
        if cyan(after.getpixel((x, y))) and not cyan(before.getpixel((x, y)))
    }
    assert points, "The rendered viewport has no new photo marker"

    def density(point):
        x, y = point
        return sum((x + dx, y + dy) in points for dx in range(-3, 4) for dy in range(-3, 4))

    return max(sorted(points), key=density)


def exercise(server, root, scan, output):
    server.request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                   "clientInfo": {"name": "photo-tab-navigation", "version": "1"}})
    server.notify("notifications/initialized")
    tool = server.tool
    pid = tool("start_instance", files=[str(scan)])["started"]["pid"]
    try:
        window = pointer("search", "--sync", "--onlyvisible", "--pid", pid).splitlines()[-1]
        pointer("windowmove", window, 0, 0, "windowsize", window, 1600, 900, "windowfocus", window)
        state = wait_for(lambda: tool("status")["result"], lambda s: s["clouds"] and not s["imports"])
        bounds = state["clouds"][0]["bounds"]
        centre = [(a+b)/2 for a,b in zip(bounds["min"], bounds["max"])]
        tool("set_camera", yaw=.49, pitch=.50, zoom=.86, pan=[0, 0])
        tool("set_scan_poses_visible", visible=True)

        def screenshot(name):
            time.sleep(.6)
            path = output / (name + ".png")
            tool("screenshot", path=str(path), window=True, max_edge=4096)
            with Image.open(path) as image:
                assert image.size == (1600, 900)
                return image.convert("RGB")

        def add(name, position, colour):
            path = root / (name + ".png")
            Image.new("RGB", (512, 256), colour).save(path)
            tool("add_panorama", layer=0, path=str(path), position=position)

        def shown(index):
            return wait_for(lambda: tool("status")["result"]["photos"].get("view"),
                            lambda v: v and v.get("shown") and v["index"] == index)

        def assert_tabs(active):
            tabs = tool("list_tabs")["tabs"]
            assert [(t["kind"], t["index"]) for t in tabs] == [("model", 0), ("photo", 1)], tabs
            assert [t["index"] for t in tabs if t["active"]] == [active], tabs

        before = screenshot("before-marker")
        add("Survey A", centre, (38, 105, 145))
        at = marker(before, screenshot("with-marker"))
        add("Survey B", [centre[0]+.6, *centre[1:]], (164, 72, 33))
        camera = tool("status")["result"]["camera"]
        click(*at)
        shown(0)
        assert_tabs(1)
        tool("set_panorama", yaw=1.2, pitch=.15, field_of_view=1.1)
        pointer("key", "Page_Down")
        shown(1)
        assert_tabs(1)
        screenshot("second-photo")
        pointer("key", "Page_Up")
        shown(0)
        assert_tabs(1)
        tool("show_tab", index=0)
        assert_tabs(0)
        assert tool("status")["result"]["camera"] == camera
        assert hashlib.sha256(scan.read_bytes()).hexdigest() == ROOM_SHA256
        return {"source_sha256": ROOM_SHA256, "click": at, "photo_indices": [0, 1, 0],
                "photo_tab_index": 1, "restored_model_camera": camera}
    finally:
        gui["end_process"](pid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "scan", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        scan = root / "room.pcd"
        shutil.copyfile(args.scan, scan)
        assert hashlib.sha256(scan.read_bytes()).hexdigest() == ROOM_SHA256
        env = {**os.environ, "XDG_CONFIG_HOME": str(root/"config"), "XDG_CACHE_HOME": str(root/"cache"),
               "HOME": str(root), "LANG": "C.UTF-8"}
        server = gui["Server"](str(args.binary.resolve()), env)
        try:
            result = exercise(server, root, scan, output)
        finally:
            server.close()
    (output/"result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
