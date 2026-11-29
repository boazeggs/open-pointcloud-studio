"""Check cold index construction, warm reuse and one same-size source edit."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time

import numpy as np
import psutil


def build(binary, source, cache, label):
    with tempfile.TemporaryFile(mode="w+") as log:
        start = time.monotonic()
        with subprocess.Popen([binary, "--index", source], stdout=log, stderr=subprocess.STDOUT,
                              env={**os.environ, "XDG_CACHE_HOME": str(cache)}) as proc:
            process = psutil.Process(proc.pid)
            peak = 0
            while proc.poll() is None:
                try:
                    peak = max(peak, process.memory_info().rss)
                except psutil.NoSuchProcess:
                    break
                try:
                    proc.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    continue
            status = proc.wait()
        seconds = time.monotonic() - start
        log.seek(0)
        output = log.read().strip()
    if status:
        raise RuntimeError(output)
    summary = re.search(r"Index ready: (\d+) points, (\d+) nodes \((\d+) leaves, depth (\d+)\)", output)
    assert summary, output
    print(label, output, flush=True)
    return dict(zip(("points", "nodes", "leaves", "depth"), map(int, summary.groups())),
                seconds=seconds, sampled_peak_rss_bytes=peak)


def files(directory):
    return {p: (s.st_ino, s.st_size, s.st_mtime_ns)
            for p in directory.rglob("*") if p.is_file() for s in [p.stat()]}


def verify(directory, count, revised):
    dtype = np.dtype({"names": ["xyz", "ordinal"], "formats": [("<f8", (3,)), "<u8"],
                      "offsets": [0, 32], "itemsize": 40})
    seen = np.zeros(count, dtype=bool)
    total = 0
    leaves = [p for p in directory.glob("*.bin") if re.fullmatch(r"r[0-7]*\.bin", p.name)]
    for leaf in leaves:
        assert leaf.stat().st_size % dtype.itemsize == 0
        rows = np.fromfile(leaf, dtype=dtype)
        ordinal = rows["ordinal"]
        assert np.all(ordinal < count)
        seen[ordinal] = True
        x, y, z = rows["xyz"].T
        expected_z = (ordinal // 1_000_000).astype(float)
        if revised:
            expected_z[ordinal == count - 1] -= 0.5
        assert np.array_equal(x, ordinal % 1000) and np.array_equal(y, ordinal // 1000 % 1000)
        assert np.array_equal(z, expected_z), leaf
        total += len(rows)
    assert total == count and seen.all(), "missing or duplicate source ordinals"
    return len(leaves)


def check(binary, levels, folder):
    count = levels * 1_000_000
    source = folder / "grid.ply"
    cache = folder / "cache"
    header = (f"ply\nformat binary_little_endian 1.0\nelement vertex {count}\n"
              "property float x\nproperty float y\nproperty float z\nend_header\n").encode()
    plane = np.empty((1_000_000, 3), dtype="<f4")
    plane[:, 0] = np.tile(np.arange(1000), 1000)
    plane[:, 1] = np.repeat(np.arange(1000), 1000)
    with source.open("xb") as output:
        output.write(header)
        for z in range(levels):
            plane[:, 2] = z
            plane.tofile(output)
    size = source.stat().st_size
    assert size == len(header) + 12 * count
    cold = build(binary, source, cache, "cold")
    manifest, = cache.rglob("cloud.json")
    assert cold["points"] == count and verify(manifest.parent, count, False) == cold["leaves"]
    original = files(cache)
    metadata = manifest.read_bytes()
    warm = build(binary, source, cache, "warm")
    warm_files = files(cache)
    assert warm["points"] == count and warm_files.keys() == original.keys()
    assert metadata == manifest.read_bytes(), "cached point metadata changed"
    assert all(warm_files[p] == original[p] for p in original if p != manifest), "cached octree changed"
    mtime = source.stat().st_mtime_ns
    with source.open("r+b") as output:
        output.seek(-4, os.SEEK_END)
        assert struct.unpack("<f", output.read(4)) == (levels - 1,)
        output.seek(-4, os.SEEK_END)
        output.write(struct.pack("<f", levels - 1.5))
    assert source.stat().st_size == size and source.stat().st_mtime_ns != mtime
    rebuild = build(binary, source, cache, "revised")
    current = files(cache)
    changed, = [p for p in current if p.name == "cloud.json" and current[p] != warm_files.get(p)]
    assert rebuild["points"] == count and verify(changed.parent, count, True) == rebuild["leaves"]
    return {"version": subprocess.check_output([binary, "--version"], text=True).strip(),
            "source_bytes": size, "cold": cold, "warm": warm, "revised": rebuild,
            "original_index_file_bytes": sum(s[1] for s in original.values()),
            "ordinals_and_coordinates_verified_per_revision": count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--levels", type=int, required=True)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        result = check(args.binary.resolve(), args.levels, Path(folder))
    args.result.write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
