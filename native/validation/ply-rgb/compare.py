"""Verify PLY mesh vertex colours through the desktop --mesh-export command."""
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


COLOURS = [(0, 1, 255), (128, 17, 93), (200, 251, 10)]
POSITIONS = [(0, 0, 0), (2, 0, 0), (0, 3, 0)]
# Both the short and explicit red fields have deliberately different values.
CASES = {
    "short": (["b", "r", "g"], [2, 0, 1]),
    "standard": (["blue", "red", "green"], [2, 0, 1]),
    "diffuse": (["diffuse_blue", "diffuse_red", "diffuse_green"], [2, 0, 1]),
    "collision": (["b", "r", "g", "red"], [2, None, 1, 0]),
    "partial": (["b", "g"], [2, 1]),
}


def write_fixture(path, encoding, names, order):
    lines = ["ply", f"format {encoding} 1.0", "element vertex 3"]
    lines.extend(f"property float {name}" for name in "xyz")
    lines.extend(f"property uchar {name}" for name in names)
    lines.extend(["element face 1", "property list uchar int vertex_indices", "end_header"])
    data = bytearray(("\n".join(lines) + "\n").encode())
    for xyz, rgb in zip(POSITIONS, COLOURS):
        fields = [73 if i is None else rgb[i] for i in order]
        if encoding == "ascii":
            data.extend((" ".join(map(str, (*xyz, *fields))) + "\n").encode())
        else:
            data.extend(struct.pack("<3f", *xyz) + bytes(fields))
    data.extend(b"3 0 1 2\n" if encoding == "ascii" else struct.pack("<B3i", 3, 0, 1, 2))
    path.write_bytes(data)


def linear(byte):
    s = byte / 255
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def check_export(path, coloured):
    glb = path.read_bytes()
    magic, version, length, json_length, kind = struct.unpack_from("<4sIII4s", glb)
    assert (magic, version, length, kind) == (b"glTF", 2, len(glb), b"JSON")
    end = 20 + json_length
    doc = json.loads(glb[20:end])
    payload = glb[end + 8:]
    assert struct.unpack_from("<I4s", glb, end) == (len(payload), b"BIN\0")
    primitive = doc["meshes"][0]["primitives"][0]

    def read(index, fmt, component_type, shape):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        assert (accessor["componentType"], accessor["type"], accessor["count"]) == (component_type, shape, 3)
        return struct.unpack_from(fmt, payload, view.get("byteOffset", 0) + accessor.get("byteOffset", 0))

    attributes = primitive["attributes"]
    assert read(attributes["POSITION"], "<9f", 5126, "VEC3") == (0, 0, 0, 2, 0, 0, 0, 0, -3)
    assert read(primitive["indices"], "<3I", 5125, "SCALAR") == (0, 1, 2)
    assert ("COLOR_0" in attributes) == coloured
    actual = ()
    if coloured:
        actual = read(attributes["COLOR_0"], "<9f", 5126, "VEC3")
        expected = [linear(v) for row in COLOURS for v in row]
        assert all(math.isclose(a, b, rel_tol=0, abs_tol=2e-7) for a, b in zip(actual, expected))
    return {"payload_sha256": hashlib.sha256(payload).hexdigest(), "linear_rgb": actual}


def run(binary):
    result = {}
    with tempfile.TemporaryDirectory() as temp:
        # Keep names stable within the files across operating systems.
        directory = Path(temp)
        for encoding in ("ascii", "binary_little_endian"):
            for name, (names, order) in CASES.items():
                source, output = directory / "input.ply", directory / "output.glb"
                write_fixture(source, encoding, names, order)
                output.unlink(missing_ok=True)
                subprocess.run([binary, "--mesh-export", source.name, output.name], cwd=temp, check=True)
                result[f"{encoding}/{name}"] = check_export(output, name != "partial")
    for name in CASES:
        assert result["ascii/" + name] == result["binary_little_endian/" + name]
        if name != "partial":
            assert result["ascii/" + name] == result["ascii/standard"]
    return result


if __name__ == "__main__":
    report = run(Path(sys.argv[1]).resolve())
    Path(sys.argv[2]).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
