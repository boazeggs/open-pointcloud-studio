"""Check a UTF-8 BOM CSV produced from the PDAL Autzen field survey."""
import codecs
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def run(binary, *args, success=True):
    result = subprocess.run([binary, *args], text=True, capture_output=True)
    if success:
        result.check_returncode()
    else:
        assert result.returncode and "invalid coordinate on line 1" in result.stderr, result


def compare(expected_path, actual_path):
    classes = set()
    count = 0
    max_error = 0.0
    with expected_path.open(newline="") as a, actual_path.open(newline="") as b:
        expected, actual = csv.DictReader(a), csv.DictReader(b)
        assert expected.fieldnames == actual.fieldnames
        for left, right in zip(expected, actual, strict=True):
            for name in ("intensity", "red", "green", "blue", "classification"):
                assert left[name] == right[name], (count, name, left[name], right[name])
            for name in ("x", "y", "z"):
                max_error = max(max_error, abs(float(left[name]) - float(right[name])))
            count += 1
            classes.add(int(left["classification"]))
    assert count == 110000 and len(classes) > 1 and max_error < 1e-6
    return {"points": count, "classes": sorted(classes), "max_coordinate_error": max_error}


def main():
    released, current, source = [Path(x).resolve() for x in sys.argv[1:]]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == "73df3c251cb3a7504e13557fd6cba87a533815cc6c27c233638c905f6deb40a3"
    folder = source.parent
    plain, marked = folder / "survey.csv", folder / "Meting – Étage 2.csv"
    run(released, "--export", source, plain)
    with plain.open("rb") as src, marked.open("wb") as dst:
        dst.write(codecs.BOM_UTF8)
        for line in src:
            dst.write(line.rstrip(b"\r\n") + b"\r\n")
    run(released, "--export", marked, folder / "unsupported.las", success=False)
    run(current, "--index", marked)
    run(current, "--index", marked)
    stats = {}
    for extension in ("las", "laz"):
        saved = folder / ("restored." + extension)
        reopened = folder / (extension + ".csv")
        run(current, "--export", marked, saved)
        run(current, "--export", saved, reopened)
        stats[extension] = compare(plain, reopened)
    assert stats["las"] == stats["laz"]
    Path("csv-result.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
