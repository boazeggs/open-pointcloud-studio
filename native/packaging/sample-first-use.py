"""Drive the first-use workflow by pointer. The Studio API is read only."""
import csv
import ctypes
import ctypes.util
import hashlib
import io
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import time
from urllib.request import Request, urlopen
from PIL import ImageGrab

proof = Path("proof")
temp = Path(os.environ["RUNNER_TEMP"])
download = Path.home() / "Downloads/room_scan1.pcd"


def wait(read, label, seconds=40):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        value = read()
        if value:
            return value
        time.sleep(.35)
    raise RuntimeError("Timed out: " + label)


def x(*args):
    return subprocess.check_output(["xdotool", *map(str, args)], text=True).strip()


def window(kind, value):
    result = subprocess.run(["xdotool", "search", "--onlyvisible", kind, value],
                            capture_output=True, text=True)
    return next(iter(result.stdout.splitlines()), None)


def capture(name):
    image = ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).convert("RGB")
    image.save(proof / (name + ".png"))
    return image


def words(image, box):
    crop = image.crop(box)
    crop = crop.resize((crop.width * 2, crop.height * 2))
    buf = io.BytesIO()
    crop.save(buf, format="PNG")
    result = subprocess.check_output(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
                                     input=buf.getvalue(), stderr=subprocess.DEVNULL)
    for row in csv.DictReader(result.decode().splitlines(), delimiter="\t"):
        if row["text"].strip():
            yield row["text"].lower(), (box[0] + (int(row["left"]) + int(row["width"])/2)/2,
                                         box[1] + (int(row["top"]) + int(row["height"])/2)/2)


def word(image, box, prefix):
    items = list(words(image, box))
    for text, point in items:
        if text.strip("[](").startswith(prefix):
            return tuple(round(v) for v in point)
    raise RuntimeError(f"{prefix!r} absent from crop; words {[v[0] for v in items]}")


def click(point):
    x("mousemove", *point, "click", 1)


def source_points():
    data = download.read_bytes()
    header, packed = data.split(b"DATA binary_compressed\n", 1)
    assert b"FIELDS x y z\n" in header and b"SIZE 4 4 4\n" in header
    size, raw_size = struct.unpack_from("<II", packed)
    # The pinned PCL file has 3,911 zero padding bytes after the LZF stream.
    compressed = packed[8:8+size]
    assert len(compressed) == size and raw_size == 112586 * 12
    assert packed[8+size:] == bytes(3911)
    lib = ctypes.CDLL(ctypes.util.find_library("lzf"))
    raw = ctypes.create_string_buffer(raw_size)
    assert lib.lzf_decompress(compressed, size, raw, raw_size) == raw_size
    coords = struct.unpack("<" + str(raw_size//4) + "f", raw.raw)
    n = raw_size//12
    return set(zip(coords[:n], coords[n:2*n], coords[2*n:]))


def run():
    config = temp / "first-use-config"
    config.mkdir()
    os.environ.update(XDG_CONFIG_HOME=str(config), XDG_CACHE_HOME=str(temp/"first-use-cache"))
    subprocess.run(["xdg-mime","default","google-chrome.desktop","x-scheme-handler/https"],check=True)
    assert not download.exists()
    assert subprocess.check_output(["xdg-mime","query","default","x-scheme-handler/https"], text=True).strip() == "google-chrome.desktop"
    subprocess.Popen(["openbox"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    subprocess.Popen(["google-chrome", "--no-first-run", "--disable-search-engine-choice-screen","about:blank"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    browser = wait(lambda: window("--class", "google-chrome"), "Chrome")
    x("windowminimize", browser)
    app = subprocess.Popen([temp/"studio/open-pointcloud-studio"], stdout=subprocess.DEVNULL)
    info = config / f"open-pointcloud-studio-native/instances/instance-{app.pid}.json"
    wait(info.exists, "new Studio profile")
    discovery = json.loads(info.read_text())
    def status():
        req = Request(f"http://127.0.0.1:{discovery['port']}/exec",b'{"command":"status"}',
                      {"X-OPS-Token":discovery["token"],"Content-Type":"application/json"})
        return json.load(urlopen(req, timeout=10))["result"]
    wid = wait(lambda: window("--pid", str(app.pid)), "Studio")
    x("windowmove",wid,10,25,"windowsize",wid,1540,950,"windowactivate","--sync",wid)
    wait(lambda: status()["viewport_size"][0]>500,"canvas")
    time.sleep(2)
    empty = capture("01-start")
    click(word(empty,(320,260,1250,830),"download"))
    wait(lambda: download.exists() and download.stat().st_size==603904, "browser download",60)
    digest=hashlib.sha256(download.read_bytes()).hexdigest()
    assert digest=="52c373a67d8beaa318b5e8c024f06e219f14acc1db28fa7333ff5dc73840428b"
    assert not status()["clouds"]
    print("Browser download:",download.name,download.stat().st_size,digest,flush=True)

    x("windowactivate","--sync",wid)
    subprocess.Popen(["thunar",download.parent],stdout=subprocess.DEVNULL)
    files = wait(lambda: window("--class","thunar"),"Downloads window")
    x("windowmove",files,20,140,"windowsize",files,640,500,"windowactivate","--sync",files)
    x("key","ctrl+2")
    time.sleep(1.5)
    explorer = capture("02-downloads")
    source = word(explorer,(25,145,690,695),"room")
    x("mousemove",*source,"mousedown",1)
    for i in range(1,31):
        x("mousemove",round(source[0]+(950-source[0])*i/30),round(source[1]+(500-source[1])*i/30))
        time.sleep(.035)
    time.sleep(.4)
    x("mouseup",1)
    def loaded():
        s=status()
        if len(s["clouds"]) == 1 and not s["imports"] and s["clouds"][0]["points"]==112586:
            return s["clouds"][0]
    layer=wait(loaded,"Thunar drop")
    assert Path(layer["path"]).samefile(download)
    x("windowactivate","--sync",wid,"key","f")
    time.sleep(2)
    loaded_image=capture("03-room")
    click(word(loaded_image, (200,40,1500,205),"distance"))
    wait(lambda: status()["measure_mode"]=="distance","Distance tool")
    # Pick visible scan pixels where the same pixel of the empty view was
    # white. Separate the targets so the second click finishes a real length.
    pixels=loaded_image.load(); blank=empty.load()
    candidates=[(px,py) for px in range(380,1130,3) for py in range(300,850,3)
                if min(blank[px,py])>225 and max(pixels[px,py])<155]
    assert len(candidates)>20, len(candidates)
    chosen=[]
    for fraction in (.28,.72):
        target=candidates[round(fraction*(len(candidates)-1))]
        click(target)
        expected=len(chosen)+1
        wait(lambda: len((status()["measure"] or {}).get("points",[]))>=expected,"pick "+str(expected),9)
        chosen.append(target)
    m=status()["measure"]
    assert m["finished"] and len(m["points"])==2 and m["length"]>.01
    records=source_points()
    for point in m["points"]:
        assert min(math.dist(point,record) for record in records)<1e-6
    assert math.isclose(math.dist(*m["points"]),m["length"],rel_tol=1e-8)
    capture("04-distance")
    report={"binary_commit":"d7c81f056269bc7749fbce48623b9dea7325d282","download_sha256":digest,
            "points":layer["points"],"distance_metres":m["length"],"picked_coordinates":m["points"]}
    (proof/"result.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)


try:
    run()
except Exception:
    capture("last-state")
    raise
