import json
import errno

import pytest
from openpyxl import load_workbook

from geosurf.geometry import prototype_report_export as exporter


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def fixture(folder, *, with_legend=True):
    source = dict(file="section.png", kind="section", appendix="2", legend="10",
                  status="verified", measurement="ok", sha256="section-hash")
    key = dict(file="legend.png", kind="legend", appendix="10", status="verified", sha256="legend-hash",
               grade_by_color={"red": "gte_0_01"}, commodity="Тестовый компонент",
               inscription_format="depths_thickness_grade_product")
    inventory = dict(report_id="report-a", sheets=[source, key] if with_legend else [source])
    label = dict(top_depth_m=1., bottom_depth_m=2., thickness_m=1., grade_percent=.012,
                 product=.0124, raw_text="=raw", thickness_consistent=True, rect=[4, 5, 6, 7])
    well = dict(number="=1+1", profile_id="P1", collar_elevation=None, drilled_depth=20,
                water_depth=5, top=[15, 20], bottom=[15, 40], station_m=0, station_origin="Левый край",
                issues=["Проверить устье", "=raw"], layers=[dict(kind="local_mark", depth=4., elevation=None,
                x=15, y=24, lithology_candidate="=порода")],
                ore_intervals=[dict(color="red", grade="gte_0_01", top_depth_m=1., bottom_depth_m=2.,
                top_y_px=21, bottom_y_px=22, label_index=0, reported_grade_percent=.012),
                dict(color="green", grade="below_0_01", top_depth_m=3., bottom_depth_m=4.)],
                ore_labels=[label, dict(label, grade_percent=.009)])
    result = dict(report_id="report-a", file="section.png", image_sha256="section-hash",
                  legend_file=key["file"] if with_legend else None, legend_sha256=key["sha256"] if with_legend else None,
                  appendix="2", legend="10", status="ok", profiles=[dict(id="P1", line="Линия 1", name="=область",
                  method="manual", rect=[0,0,50,45]), dict(id="P2", line=None, rect=[50,0,75,45])], wells=[well])
    save(folder/"inventory.json", inventory)
    save(folder/"section.png.json", result)
    return inventory, result


def rows(book, name):
    headers, *body = list(book[name].values)
    return [dict(zip(headers, row)) for row in body]


def test_cli_exports_source_links_values_and_evidence(tmp_path):
    fixture(tmp_path)
    output = tmp_path/"export.xlsx"
    exporter.main([str(tmp_path), str(output)])
    book = load_workbook(output)
    assert [r["Статус обработки"] for r in rows(book,"Охват")] == ["Обработан", "Не обрабатывался"]
    assert len(rows(book,"Профили")) == 2
    shaft, = rows(book,"Скважины")
    assert (shaft["Номер скважины"], shaft["Устье, м абс."], shaft["Станция, м"]) == ("=1+1", None, 0)
    layer, = rows(book,"Подошвы")
    assert (layer["Исходный PNG"], layer["Файл легенды"], layer["ID профиля"], layer["Поисковая линия"],
            layer["Кандидат породы"], layer["Замечания"]) == ("section.png","legend.png","P1","Линия 1","=порода","Проверить устье\n=raw")
    linked, unlinked = rows(book,"Рудные интервалы")
    assert (linked["№ связанной подписи"], linked["Содержание по подписи, %"], linked["Класс по легенде"]) == (1,.012,"От 0,01%")
    assert linked["Полезное ископаемое"] == "Тестовый компонент"
    assert unlinked["№ связанной подписи"] is None and unlinked["Класс по легенде"] is None
    assert unlinked["Полезное ископаемое"] is None
    assert [r["Содержание, %"] for r in rows(book,"Печатные подписи")] == [.012,.009]
    assert book["Печатные подписи"]["N2"].number_format == "0.000"
    assert book["Печатные подписи"]["O3"].number_format == "0.0000"
    for sheet in book:
        assert sheet.auto_filter.ref == sheet.dimensions
        assert not any(c.data_type=="f" for row in sheet for c in row)


def test_unknown_legend_preserves_color_and_raw_text_only(tmp_path):
    fixture(tmp_path,with_legend=False)
    output = tmp_path/"out.xlsx"
    exporter.export_report(tmp_path,output)
    book=load_workbook(output)
    red, green=rows(book,"Рудные интервалы")
    assert [red["Цвет"],green["Цвет"]] == ["red","green"]
    for field in ("Полезное ископаемое","Класс по легенде","Содержание по подписи, %","№ связанной подписи"):
        assert red[field] is None
    assert rows(book,"Печатные подписи")[0]["Текст на рисунке"] == "=raw"
    assert rows(book,"Печатные подписи")[0]["Содержание, %"] is None
    assert rows(book,"Подошвы")[0]["Кандидат породы"] is None


def test_scope_and_failures_are_reported_without_rows_from_stale_files(tmp_path):
    inventory,result=fixture(tmp_path)
    page=inventory["sheets"][0]
    inventory["sheets"] += [dict(page,file="other.png",measurement="error"),dict(page,file="absent.png"),
                            dict(page,file="changed.png",status="changed"),dict(page,file="unused.png",measurement=None)]
    save(tmp_path/"inventory.json",inventory)
    save(tmp_path/"section.png.json",dict(result,image_sha256="stale"))
    save(tmp_path/"other.png.json",dict(result,file="other.png",status="error",error="=Не прочитан"))
    for file in ("changed.png","unused.png","foreign.png"):
        save(tmp_path/(file+".json"),dict(result,file=file))
    output=tmp_path/"out.xlsx"
    exporter.export_report(tmp_path,output)
    book=load_workbook(output)
    statuses={r["Исходный PNG"]:r["Статус обработки"] for r in rows(book,"Охват")}
    assert statuses == {"section.png":"Данные не соответствуют реестру","legend.png":"Не обрабатывался",
                        "other.png":"Ошибка обработки","absent.png":"Ошибка чтения","changed.png":"Не обрабатывался","unused.png":"Не обрабатывался"}
    assert not rows(book,"Скважины") and not rows(book,"Рудные интервалы")


@pytest.mark.parametrize("filename", ["../other.png", "dir\\other.png", "section.png", "README.md"])
def test_unsafe_duplicate_or_non_png_inventory_names_fail(tmp_path,filename):
    inventory,_=fixture(tmp_path)
    inventory["sheets"].append(dict(inventory["sheets"][0],file=filename))
    save(tmp_path/"inventory.json",inventory)
    with pytest.raises(ValueError):
        exporter.export_report(tmp_path,tmp_path/"out.xlsx")
    assert not (tmp_path/"out.xlsx").exists()


def test_existing_or_concurrently_created_output_is_preserved(tmp_path,monkeypatch):
    fixture(tmp_path)
    target=tmp_path/"out.xlsx"
    original=exporter._save
    def competing_file(book, path):
        original(book,path)
        target.write_bytes(b"other writer")
    monkeypatch.setattr(exporter,"_save",competing_file)
    with pytest.raises(FileExistsError):
        exporter.export_report(tmp_path,target)
    assert target.read_bytes() == b"other writer"
    with pytest.raises(FileExistsError):
        exporter.export_report(tmp_path,target)


def test_export_on_filesystem_without_hardlinks(tmp_path, monkeypatch):
    fixture(tmp_path)
    def unsupported(*_):
        raise OSError(errno.ENOTSUP, "No hard links")
    monkeypatch.setattr(exporter.os, "link", unsupported)
    target=tmp_path/"out.xlsx"
    exporter.export_report(tmp_path,target)
    assert len(rows(load_workbook(target),"Скважины"))==1


@pytest.mark.parametrize("substitution", [
    {"report_id":"other-report"}, {"legend_sha256":"stale"}, {"legend_file":"other.png"},
    {"appendix":"other-appendix"},
])
def test_mismatched_metadata_is_excluded(tmp_path, substitution):
    _,result=fixture(tmp_path)
    save(tmp_path/"section.png.json",result|substitution)
    target=tmp_path/"out.xlsx"
    exporter.export_report(tmp_path,target)
    book=load_workbook(target)
    assert rows(book,"Охват")[0]["Статус обработки"]=="Данные не соответствуют реестру"
    assert not rows(book,"Подошвы")
