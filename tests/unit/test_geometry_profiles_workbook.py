from openpyxl import load_workbook

from geosurf.geometry.prototype_workbook import compare_result, write_result


PROFILES = [
    {"id": "P1", "rect": (5, 0, 170, 100), "line": "12а", "method": "auto"},
    {"id": "P2", "rect": (4, 140, 180, 260), "line": None, "method": "manual"},
    {"id": "P3", "rect": (4, 300, 180, 420), "line": "16", "method": "manual"},
]


def _well(number, profile_id, z):
    return dict(number=number, profile_id=profile_id, collar_elevation=100, drilled_depth=20,
                water_depth=2, top=[20, 0], bottom=[20, 110],
                layers=[dict(x=20, y=50, depth=100-z, elevation=z, kind="contact")])


def test_xlsx_records_empty_profiles_and_unassigned_wells(tmp_path):
    path = tmp_path / "profiles.xlsx"
    wells = [_well("07", "P1", 88), _well("07", "P2", 86), _well(None, None, 82)]
    write_result(wells, path, profiles=PROFILES)
    book = load_workbook(path)
    profiles = list(book["Профили"].values)
    assert profiles[1][:8] == ("P1", "12а", "Автоматически", 5, 0, 170, 100, 1)
    assert profiles[2][:3] == ("P2", None, "Вручную")
    assert [row[7] for row in profiles[1:]] == [1, 1, 0, 1]
    assert profiles[4][0] is None and profiles[4][-1] == "Область не определена"
    assert book["Sheet1"]["AQ2"].value == "12а" and book["Sheet1"]["AQ3"].value is None
    assert str(list(book["Sheet1"].merged_cells.ranges)[0]) == "AN1:AO1"
    for sheet, column in [("Sheet1", "AP"), ("Скважины", "M"), ("Подошвы", "I")]:
        assert [book[sheet][f"{column}{r}"].value for r in (2, 3, 4)] == ["P1", "P2", None]
    assert book["Sheet1"]["A2"].value == "07"
    book.close()


def test_match_repeated_numbers_only_in_the_correct_profile(tmp_path):
    ref, result, report = (tmp_path / f"{n}.xlsx" for n in ("ref", "result", "report"))
    a, b = _well("7", "P1", 88), _well("7", "P2", 86)
    write_result([a, b], ref, profiles=PROFILES)
    write_result([b, a], result, profiles=PROFILES)
    metrics = compare_result(result, ref, report)
    assert (metrics["matched_wells"], metrics["matched"]) == (2, 2)
    book = load_workbook(report, read_only=True)
    assert [row[-1] for row in list(book["Сопоставление"].values)[1:]] == ["P2", "P1"]
    book.close()
    write_result([dict(a, profile_id="P2"), dict(b, profile_id="P1")], result, profiles=PROFILES)
    assert compare_result(result, ref, report)["matched"] == 0
    # A missing reference profile or missing predicted profile cannot disambiguate duplicate numbers.
    unscoped = tmp_path / "legacy.xlsx"
    write_result([dict(a, profile_id=None), dict(b, profile_id=None)], unscoped)
    assert compare_result(result, unscoped, report)["matched_wells"] == 0
    assert compare_result(unscoped, ref, report)["matched_wells"] == 0


def test_unique_number_in_wrong_profile_and_legacy_reference(tmp_path):
    ref, result, report = (tmp_path / f"{n}.xlsx" for n in ("ref", "result", "report"))
    a = _well("7", "P1", 95)
    write_result([a], ref, profiles=PROFILES)
    write_result([dict(a, profile_id="P2")], result, profiles=PROFILES)
    assert compare_result(result, ref, report)["matched_wells"] == 0
    write_result([dict(a, profile_id=None)], ref)
    metrics = compare_result(result, ref, report)
    assert (metrics["matched_wells"], metrics["matched"]) == (1, 1)
