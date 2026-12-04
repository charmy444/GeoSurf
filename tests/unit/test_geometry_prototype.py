import cv2
import numpy as np

from geosurf.geometry.prototype import detect_axes, detect_contacts


def test_geometry_on_synthetic_section():
    image = np.full((800, 1200, 3), 255, dtype=np.uint8)
    ink = (24, 24, 24)
    contact = (115, 115, 115)
    water = (175, 95, 10)
    x = 440

    # A horizontal contact, a dipping contact and a separate water level.
    cv2.line(image, (95, 310), (985, 310), contact, 1)
    cv2.line(image, (140, 470), (740, 530), contact, 1)
    cv2.line(image, (95, 205), (985, 205), water, 2)
    cv2.line(image, (95, 140), (985, 140), contact, 1)
    cv2.line(image, (x, 140), (x, 650), ink, 2)
    cv2.line(image, (x - 11, 650), (x + 11, 650), ink, 2)
    cv2.polylines(
        image, [np.array([[x - 8, 140], [x, 120], [x + 8, 140]])], True, ink, 2
    )

    axes = detect_axes(image)
    assert len(axes) == 1
    top, bottom = axes[0]
    np.testing.assert_allclose(top, (x, 140), atol=3)
    np.testing.assert_allclose(bottom, (x, 650), atol=3)
    contacts = detect_contacts(image, top, bottom)
    np.testing.assert_allclose(contacts, [(x, 310), (x, 500)], atol=3)


def test_blank_image_has_no_well_axes():
    image = np.full((400, 640, 3), 255, dtype=np.uint8)
    assert detect_axes(image) == []


def test_labelled_datum_requires_a_caption():
    from geosurf.geometry.prototype import labelled_datums

    image = np.full((800, 1200, 3), 255, dtype=np.uint8)
    axes = [((240, 100), (240, 700)), ((925, 90), (932, 710))]
    for y in [360, 480]:
        cv2.line(image, (95, y), (1040, y), (90, 90, 90))
    cv2.putText(image, "H.1100", (95, 357), cv2.FONT_HERSHEY_SIMPLEX, .43, (0, 0, 0), 1)
    assert labelled_datums(image, axes) == [360]


def test_comparison_uses_each_base_once_and_prefers_lower_total_error():
    from geosurf.geometry.prototype_workbook import match_bases

    assert match_bases([101.0, 100.9, 100.0], [100.85, 100.05], 0.35) == ((1, 0), (2, 1))
    assert match_bases([None, 99.0], [100.0, 98.0], 0.35) == ()


def test_local_marks_are_opt_in_and_colored_logs_are_ignored():
    from geosurf.geometry.prototype_cli import _layer_points

    image = np.full((300, 240, 3), 255, dtype=np.uint8)
    top, bottom = (120, 25), (120, 275)
    cv2.line(image, top, bottom, (15, 15, 15), 2)
    cv2.line(image, (85, 95), (155, 95), (140, 50, 15), 2)
    cv2.line(image, (123, 130), (131, 130), (30, 30, 190), 2)
    cv2.line(image, (114, 175), (121, 175), (80, 80, 80), 1)
    cv2.line(image, (135, 220), (145, 220), (80, 80, 80), 1)
    assert _layer_points(image, top, bottom, [], False) == []
    assert _layer_points(image, top, bottom, [], True) == [(120, 175, "local_mark")]


def test_both_limbs_of_turn_must_continue_beyond_the_shaft():
    from geosurf.geometry.prototype_ticks import shaft_features

    top, bottom = (130, 20), (130, 300)
    image = np.full((330, 260, 3), 255, dtype=np.uint8)
    cv2.line(image, top, bottom, (20, 20, 20), 1)
    shape = np.array([(195, 115), (120, 130), (195, 145)], np.int32)
    cv2.polylines(image, [shape], False, (65, 65, 65), 1)
    turns, _, _ = shaft_features(image, top, bottom)
    np.testing.assert_allclose(sorted(turns), [(130, 128), (130, 132)], atol=1)
    # A local half-symbol ending at the shaft cannot establish a second layer.
    image[:, 132:] = 255
    assert shaft_features(image, top, bottom)[0] == []


def test_comparison_counts_local_marks_separately_and_reads_old_workbooks(tmp_path):
    from openpyxl import load_workbook
    from geosurf.geometry.prototype_workbook import write_result, compare_result

    well = dict(number="7", collar_elevation=100, drilled_depth=20, water_depth=2,
                top=[10, 0], bottom=[10, 100], layers=[
                    dict(x=10, y=50, depth=10, elevation=90, kind="contact"),
                    dict(x=10, y=51, depth=10.2, elevation=89.8, kind="local_mark"),
                ])
    ref, result, report = (tmp_path / name for name in ("ref.xlsx", "new.xlsx", "report.xlsx"))
    write_result([dict(well, layers=well["layers"][:1])], ref)
    write_result([well], result)
    metrics = compare_result(result, ref, report)
    assert (metrics["matched"], metrics["extra"]) == (1, 1)
    assert metrics["by_kind"]["local_mark"] == {"predicted": 1, "matched": 0, "extra": 1}
    book = load_workbook(result)
    assert book["Подошвы"]["H3"].value == "Локальный штрих"
    book["Подошвы"].delete_cols(8)
    book.save(result)
    assert compare_result(result, ref, report)["by_kind"]["unknown"]["predicted"] == 2
    previous = tmp_path / "previous.xlsx"
    write_result([dict(well, layers=[])], previous)
    history = compare_result(result, ref, report, previous_path=previous)["previous"]
    assert history["recovered"] == 1 and history["lost_previous_matches"] == 0
    before = load_workbook(report, read_only=True, data_only=True)
    missed = list(before["Прежние пропуски"].values)
    assert len(missed) == 2 and "Найдена" in missed[1]
    before.close()
