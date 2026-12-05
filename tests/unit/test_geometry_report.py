import json

import cv2 as cv
import numpy as np
import pytest

from geosurf.geometry import prototype_report as report
from geosurf.geometry import prototype_report_cache as geometry
from geosurf.geometry.prototype_report_values import qualify_wells, reconcile


def test_catalog_is_scoped_and_invalidates_changed_png(tmp_path):
    legend = tmp_path / "rule.png"
    legend.write_bytes(b"first legend")
    sheet = tmp_path / "drawing.PNG"
    sheet.write_bytes(b"section")
    manifest = {"report_id":"test", "sheets":[
        {"file":sheet.name, "kind":"section", "sha256":geometry.digest(sheet), "legend":"23"},
        {"file":legend.name, "kind":"legend", "sha256":geometry.digest(legend), "appendix":"23"}]}
    fresh = tmp_path / "new.png"
    fresh.write_bytes(b"new")
    rows = report.inventory(tmp_path, manifest)["sheets"]
    assert report.linked_legend(manifest["sheets"][0], rows)["file"] == legend.name
    assert {r["file"]:r["status"] for r in rows}[fresh.name] == "new"
    legend.write_bytes(b"second legend")
    assert report.linked_legend(manifest["sheets"][0], report.inventory(tmp_path, manifest)["sheets"]) is None
    sheet.unlink()
    assert report.inventory(tmp_path, manifest)["sheets"][0]["status"] == "missing"


def _well(depth, collar, x):
    return dict(number=str(x), profile_id="P1", top=[x,30], bottom=[x,230], drilled_depth=depth,
                collar_elevation=collar, layers=[dict(y=130)])


def test_anomalous_collar_does_not_invalidate_relative_depth():
    group = [_well(100, 1200, 10), _well(100, 1200.5, 40), _well(100, 120, 70)]
    qualify_wells(group)
    assert group[-1]["raw_collar_elevation"] == 120
    assert group[-1]["layers"][0] == dict(y=130, depth=50, elevation=None)


def test_conflicting_depths_and_consensus_across_panels():
    group = [_well(100, 1200, 10), _well(100, 1200, 30), _well(12, 1200, 50), _well(16, 11200, 70)]
    qualify_wells(group, shared_scale=.5)
    assert group[0]["layers"][0]["elevation"] == 1150
    assert group[-1]["layers"][0]["depth"] is None
    assert group[-1]["collar_elevation"] is None
    ambiguous = [_well(100, 1200, 10), _well(16, 1200, 30)]
    qualify_wells(ambiguous)
    assert all(w["drilled_depth"] is None for w in ambiguous)


def test_ambiguous_interval_labels_are_preserved_separately():
    w = _well(100, 1200, 10)
    w["issues"] = []
    w["ore_intervals"] = [dict(top_depth_m=1., bottom_depth_m=2., grade="gte_0_01")]
    label = dict(top_depth_m=1.2, bottom_depth_m=2.1, grade_percent=.01, thickness_consistent=True)
    w["ore_labels"] = [label, dict(label)]
    reconcile(w)
    assert "label_index" not in w["ore_intervals"][0]
    w["ore_labels"].pop()
    reconcile(w)
    assert w["ore_intervals"][0]["reported_grade_percent"] == .01


def test_batch_entry_point_and_cache_recovery(tmp_path, monkeypatch):
    folder, cache = tmp_path/"source", tmp_path/"cache"
    folder.mkdir()
    cache.mkdir()
    image = np.full((300, 240, 3), 255, np.uint8)
    path = folder / "example.png"
    cv.imwrite(str(path), image)
    calls = []

    def fixture(_image):
        calls.append(True)
        return [_well(100, 1200, 50)], [dict(id="P1", rect=[0,0,240,300], line=None)]

    monkeypatch.setattr(geometry, "extract_sheet", fixture)
    (cache/"example.png.json").write_bytes(b"{broken")
    info = {"report_id":"example", "sheets":[dict(file=path.name, kind="section", sha256=geometry.digest(path))]}
    dest = tmp_path/"output"
    assert report.measure(folder, info, dest, cache) == 0
    result = json.loads((dest/"example.png.json").read_text())
    assert result["wells"][0]["layers"][0]["depth"] == 50
    assert result["legend_file"] is None and result["wells"][0]["station_m"] is None
    assert report.measure(folder, info, tmp_path/"new-output", cache) == 0
    assert len(calls) == 1
    with pytest.raises(FileExistsError):
        report.measure(folder, info, dest, cache)
    before = json.loads((cache/"example.png.json").read_text())
    assert geometry.geometry_signature(before) == geometry.geometry_signature(dict(before, geometry_seconds=123.45))
