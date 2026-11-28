"""Check all points, attributes, and the station of the TLSLeAF 0628 summer scan."""
from itertools import islice
import json
from pathlib import Path
import sys

import numpy as np
import pye57


def compare(source, exported, expect_station, section):
    with source.open("rb") as stream, pye57.E57(str(exported)) as e57:
        cells = int(stream.readline()) * int(stream.readline())
        station = np.loadtxt(list(islice(stream, 1)))
        axes = np.loadtxt(list(islice(stream, 3)))
        transform = np.loadtxt(list(islice(stream, 4)))
        assert e57.scan_count == 1
        header = e57.get_header(0)
        assert header.has_pose() == expect_station
        if expect_station:
            np.testing.assert_array_equal(header.translation, station)
            np.testing.assert_allclose(header.rotation_matrix.T, axes, rtol=0, atol=1e-8)
        data = e57.read_scan(0, intensity=True, colors=True, ignore_missing_fields=True)
        count = valid = read_cells = 0
        maximum = 0.0
        while lines := list(islice(stream, 65536)):
            rows = np.loadtxt(lines, ndmin=2)
            read_cells += len(rows)
            rows = rows[np.any(rows[:, :3] != 0, axis=1)]
            valid += len(rows)
            world = rows[:, :3] @ transform[:3, :3] + transform[3, :3]
            if section:
                keep = np.all((world >= [-5, -5, -1]) & (world <= [5, 5, 15]), axis=1)
                rows, world = rows[keep], world[keep]
            if not len(rows):
                continue
            selection = slice(count, count + len(rows))
            xyz = np.column_stack([data["cartesian" + axis][selection] for axis in "XYZ"])
            maximum = max(maximum, float(np.max(np.abs(world - xyz))))
            assert np.all(np.isfinite(xyz)) and maximum <= 1e-9
            for i, field in enumerate(["colorRed", "colorGreen", "colorBlue"]):
                np.testing.assert_array_equal(data[field][selection], rows[:, i + 4])
            assert np.all((rows[:, 3] >= 0) & (rows[:, 3] <= 1))
            intensity = np.floor(rows[:, 3] * 65535 + 0.5)
            np.testing.assert_array_equal(data["intensity"][selection], intensity)
            count += len(rows)
        assert read_cells == cells == 10943152 and valid == 6488111
        assert count == header.point_count and count > 0
        assert (count < valid) == section
        return dict(source_points=valid, exported_points=count, rgb_matches=count,
                    intensity_matches=count, maximum_world_xyz_error_m=maximum,
                    station_xyz=station.tolist() if expect_station else None,
                    maximum_axis_error=float(np.max(np.abs(header.rotation_matrix.T - axes)))
                    if expect_station else None)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    reports = {name: compare(root / "forest.ptx", root / (name + ".e57"),
                             name != "release", name == "pr-section")
               for name in ("release", "pr", "pr-section")}
    print(json.dumps(reports, indent=2))
