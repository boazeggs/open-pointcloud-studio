"""Check the state a new managed process reads after a failed project autosave."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import signal
import socket
import subprocess
import tempfile
import time
import urllib.request

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("binary", type=Path)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
expected = os.environ["EXPECTED_MESH_STEP"]
assert expected in ("skipped", "not_run")
args.output.mkdir(parents=True, exist_ok=True)


@contextmanager
def window(work, profile, log):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, XDG_CONFIG_HOME=str(profile), XDG_CACHE_HOME=str(work / "cache"),
               OPENAEC_MAP=str(work), OPENAEC_BEHEERD="1", OPENAEC_TAAL="en")
    with log.open("w") as stream:
        process = subprocess.Popen([args.binary, "--api-port", str(port)], env=env,
                                   stdout=stream, stderr=subprocess.STDOUT)
        try:
            info = profile / "open-pointcloud-studio-native/instances" / f"instance-{process.pid}.json"
            deadline = time.monotonic() + 45
            while not info.exists():
                assert process.poll() is None and time.monotonic() < deadline, "window did not start"
                time.sleep(.1)
            token = json.loads(info.read_text())["token"]

            def command(name, **fields):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{port}/exec",
                    json.dumps(dict(command=name, **fields)).encode(),
                    {"Content-Type": "application/json", "X-OPS-Token": token})
                with urllib.request.urlopen(request, timeout=30) as response:
                    data = json.load(response)
                assert data["ok"], data
                return data

            yield command
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
            assert process.wait(timeout=30) == 0, "managed shutdown failed"


def mesh_state(reply):
    return next(step["status"] for step in reply["mesh_to_plans"]["steps"] if step["id"] == "mesh")


with tempfile.TemporaryDirectory() as sandbox:
    root = Path(sandbox)
    work = root / "documents"
    folder = work / "Office"
    folder.mkdir(parents=True)
    file = folder / "project.ops-m2p.json"
    file.write_text(json.dumps({"format": "open-pointcloud-studio-mesh-to-plans", "version": 1,
                                "id": "Office", "name": "Office", "created": 1, "modified": 1,
                                "sources": []}))
    profile = root / "config"
    with window(work, profile, args.output / "first-window.log") as command:
        initial = mesh_state(command("mesh_to_plans_action", action="resume", folder=str(folder)))
        assert initial == "not_run"
        command("mesh_to_plans_view", open=True, step="mesh")
        parked = work / "temporarily-offline"
        folder.rename(parked)
        folder.write_text("Folder unavailable during autosave")
        accepted = mesh_state(command("mesh_to_plans_action", action="skip"))
        assert accepted == "skipped"
        deadline = time.monotonic() + 30
        while True:
            status = command("status")["result"]["status"]
            if "Could not save the project" in status:
                break
            assert time.monotonic() < deadline, status
            time.sleep(.05)
        folder.unlink()
        parked.rename(folder)
    saved = json.loads(file.read_text()).get("steps", {}).get("mesh", {}).get("status", "not_run")
    with window(work, profile, args.output / "reopened-window.log") as command:
        reopened = mesh_state(command("mesh_to_plans_action", action="resume", folder=str(folder)))
    report = dict(architecture=platform.machine(), initial=initial, accepted=accepted,
                  write_error_seen=True, saved=saved, reopened=reopened, expected=expected)
    print(json.dumps(report), flush=True)
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    assert saved == reopened == expected, report
