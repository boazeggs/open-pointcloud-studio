"""Compare native exports to the Linux files checked for area, winding and notch coverage."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

OUTLINE = [(0, 0), (4, 0), (4, 4), (3, 4), (3, 1), (1, 1), (1, 4), (0, 4)]
POINTS = [(600000 + x, 500000 + y, 12) for x, y in OUTLINE]
LINUX_SHA256 = "e15d36e8aa7544b61e70cb3e0fb56841f8a1563dbe53a4066936c9b589c4df23"


def write_face(path, encoding, indices):
    coords = "".join(f"{x} {y} {z}\n" for x, y, z in POINTS)
    face = "8 " + " ".join(map(str, indices)) + "\n"
    if encoding == "off":
        path.write_text("OFF\n8 1 0\n" + coords + face, encoding="ascii")
        return
    header = (
        f"ply\nformat {encoding} 1.0\nelement vertex 8\n"
        "property double x\nproperty double y\nproperty double z\n"
        "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
    )
    if encoding == "ascii":
        body = (coords + face).encode("ascii")
    else:
        body = b"".join(struct.pack("<ddd", *point) for point in POINTS)
        body += struct.pack("<B8i", len(indices), *indices)
    path.write_bytes(header.encode("ascii") + body)


def verify(binary, folder):
    digests = {}
    for encoding in ("off", "ascii", "binary_little_endian"):
        for reverse in (False, True):
            for start in range(len(POINTS)):
                direction = -1 if reverse else 1
                indices = [(start + direction * i) % len(POINTS) for i in range(len(POINTS))]
                stem = f"notch-{encoding}-{start}-{int(reverse)}"
                source = folder / (stem + (".off" if encoding == "off" else ".ply"))
                target = folder / (stem + ".glb")
                write_face(source, encoding, indices)
                subprocess.run([binary, "--mesh-export", source, target], check=True)
                digests[stem] = hashlib.sha256(target.read_bytes()).digest()
    fingerprint = hashlib.sha256(b"".join(digests[name] for name in sorted(digests))).hexdigest()
    print(f"{len(digests)} native GLB exports. Combined SHA-256 {fingerprint}", flush=True)
    if len(digests) != 48 or fingerprint != LINUX_SHA256:
        raise ValueError("The exported meshes differ from the verified Linux reference")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temporary:
        verify(Path(sys.argv[1]).resolve(strict=True), Path(temporary))
