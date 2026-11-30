"""Compare the CLI exports and registered station of one UTF-8 tagged forest scan."""
import codecs
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def invoke(binary, *args, success=True):
    result = subprocess.run([binary, *args], capture_output=True, text=True)
    if success:
        result.check_returncode()
    else:
        assert result.returncode and "invalid PTX columns in scan 1" in result.stderr, result
    return result.stdout.splitlines()


def main():
    released, current, plain = map(Path, sys.argv[1:])
    marked = plain.with_name("marked.ptx")
    with plain.open("rb") as src, marked.open("wb") as dest:
        dest.write(codecs.BOM_UTF8)
        shutil.copyfileobj(src, dest)

    baseline = plain.with_suffix(".ply")
    actual = marked.with_suffix(".ply")
    invoke(released, "--export", plain, baseline)
    invoke(released, "--export", marked, actual, success=False)
    invoke(current, "--export", marked, actual)
    assert digest(baseline) == digest(actual)
    with actual.open("rb") as stream:
        header = []
        for line in stream:
            header.append(line.strip())
            if line.strip() == b"end_header":
                break
        assert b"element vertex 6488111" in header
    station = invoke(released, "--scans", plain)
    assert station == invoke(current, "--scans", marked)
    assert station[0].strip() == "1 scan position(s)"
    result = {"points": 6488111, "registered_station": station, "ply_sha256": digest(actual)}
    Path("forest-result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
