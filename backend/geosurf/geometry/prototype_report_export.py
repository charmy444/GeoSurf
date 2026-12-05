"""Export an inventory and its measured PNG files to a new standalone XLSX."""

import argparse
import errno
import json
import os
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from .prototype_workbook import KIND_LABELS, _append, _save, _table


_PROFILE = ["Исходный PNG", "Приложение", "Файл легенды", "ID профиля", "Поисковая линия", "Название профиля"]
_WELL = [*_PROFILE, "Ствол на листе", "Номер скважины", "Станция, м"]
_HEADERS = {
    "Охват": ["Отчёт", "Исходный PNG", "Тип", "Проверка файла", "Статус обработки", "Приложение",
              "№ легенды", "Файл легенды", "Профили", "Стволы", "Примечание"],
    "Профили": [*_PROFILE, "Способ выделения", "X начало, px", "Y начало, px", "X конец, px", "Y конец, px"],
    "Скважины": [*_WELL, "Устье, м абс.", "Глубина забоя, м", "Забой, м абс.", "Глубина воды, м", "Вода, м абс.",
                 "Начало отсчёта станции", "X устья, px", "Y устья, px", "X забоя, px", "Y забоя, px", "Замечания"],
    "Подошвы": [*_WELL, "№ подошвы", "Глубина, м", "Отметка, м абс.", "X, px", "Y, px", "Признак",
                "Кандидат породы", "Замечания"],
    "Рудные интервалы": [*_WELL, "№ интервала", "Цвет", "Полезное ископаемое", "Класс по легенде",
                         "Кровля, м", "Подошва, м", "Мощность по рисунку, м", "Y кровли, px", "Y подошвы, px",
                         "№ связанной подписи", "Содержание по подписи, %", "Замечания"],
    "Печатные подписи": [*_WELL, "№ подписи", "Кровля, м", "Подошва, м", "Мощность, м", "Содержание, %",
                         "МС, м·%", "Согласована мощность", "Текст на рисунке", "Рамка на PNG, px"],
}
_GRADE = {"below_0_01": "Менее 0,01%", "gte_0_01": "От 0,01%"}


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _inventory(data):
    names = set()
    legends = {}
    for row in data["sheets"]:
        name = row["file"]
        if (not isinstance(name, str) or Path(name).name != name or PureWindowsPath(name).name != name
                or not name.lower().endswith(".png") or name in names):
            raise ValueError(f"Недопустимый или повторный файл в реестре: {name!r}")
        names.add(name)
        if row.get("status") == "verified" and row.get("kind") == "legend" and row.get("appendix") and row.get("sha256"):
            legends.setdefault(row["appendix"], []).append(row)
    return legends


def _measurement(folder, row, report_id, legend):
    state = row.get("measurement")
    if row.get("status") != "verified" or row.get("kind") != "section" or state not in {"ok", "error"}:
        return None, "Не обрабатывался", None
    try:
        result = _read(folder / (row["file"] + ".json"))
    except (OSError, ValueError) as error:
        return None, "Ошибка чтения", str(error)
    expected = {"report_id": report_id, "file": row["file"], "image_sha256": row.get("sha256"),
                "appendix": row.get("appendix"), "legend": row.get("legend"),
                "legend_file": legend.get("file"), "legend_sha256": legend.get("sha256")}
    if (not isinstance(result, dict) or not expected["image_sha256"] or
            any(result.get(key) != value for key, value in expected.items())):
        return None, "Данные не соответствуют реестру", None
    if state == "error" or result.get("status") != "ok":
        return None, "Ошибка обработки", result.get("error")
    return result, "Обработан", None


def _difference(a, b):
    return a - b if a is not None and b is not None else None


def _append_sheet(book, result, source, legend):
    profiles = {}
    for p in result["profiles"]:
        if p["id"] in profiles:
            raise ValueError(f"Повторный профиль {p['id']} на {source[0]}")
        profile = [p["id"], p.get("line"), p.get("name")]
        profiles[p["id"]] = profile
        _append(book["Профили"], [*source, *profile, p.get("method"), *p["rect"]])
    supports_labels = legend.get("inscription_format") == "depths_thickness_grade_product"
    for n, w in enumerate(result["wells"], 1):
        profile_id = w.get("profile_id")
        key = [*source, *profiles.get(profile_id, [profile_id, None, None]), n, w.get("number"), w.get("station_m")]
        issues = "\n".join(w.get("issues", [])) or None
        collar, bottom, water = w.get("collar_elevation"), w.get("drilled_depth"), w.get("water_depth")
        _append(book["Скважины"], [*key, collar, bottom, _difference(collar, bottom), water, _difference(collar, water),
                                  w.get("station_origin"), *w["top"], *w["bottom"], issues])
        for i, layer in enumerate(w.get("layers", []), 1):
            _append(book["Подошвы"], [*key, i, layer.get("depth"), layer.get("elevation"), layer.get("x"),
                                     layer.get("y"), KIND_LABELS.get(layer.get("kind"), layer.get("kind")),
                                     layer.get("lithology_candidate") if legend else None, issues])
        labels = w.get("ore_labels", [])
        for i, label in enumerate(labels, 1):
            values = [label.get(k) if supports_labels else None for k in
                      ("top_depth_m", "bottom_depth_m", "thickness_m", "grade_percent", "product", "thickness_consistent")]
            rect = ", ".join(map(str, label.get("rect") or [])) or None
            # Percentages use printed percent units, e.g. 0.008 means 0.008%.
            _append(book["Печатные подписи"], [*key, i, *values, label.get("raw_text"), rect],
                    number_formats={len(key) + 5: "0.000", len(key) + 6: "0.0000"})
        for i, interval in enumerate(w.get("ore_intervals", []), 1):
            color = interval.get("color")
            grade = interval.get("grade")
            mapped = legend.get("grade_by_color", {}).get(color)
            lo, hi = interval.get("top_depth_m"), interval.get("bottom_depth_m")
            thickness = _difference(hi, lo)
            idx = interval.get("label_index")
            linked = supports_labels and type(idx) is int and 0 <= idx < len(labels)
            percent = interval.get("reported_grade_percent") if linked else None
            if linked and percent != labels[idx].get("grade_percent"):
                raise ValueError(f"Содержание не совпадает с привязанной подписью на {source[0]}, ствол {n}")
            category = _GRADE.get(grade) if mapped == grade else None
            commodity = legend.get("commodity") if category or linked else None
            _append(book["Рудные интервалы"], [*key, i, color, commodity, category, lo, hi, thickness,
                    interval.get("top_y_px"), interval.get("bottom_y_px"), idx + 1 if linked else None,
                    percent, issues], number_formats={len(key) + 11: "0.000"})


def export_report(results, output):
    """Write all scoped measurements; existing workbooks are never replaced."""
    folder, target = Path(results), Path(output)
    if target.suffix.lower() != ".xlsx":
        raise ValueError("Ожидался файл .xlsx")
    if os.path.lexists(target):
        raise FileExistsError(f"Файл уже существует: {target}")
    manifest = _read(folder / "inventory.json")
    if not isinstance(manifest.get("report_id"), str) or not manifest["report_id"].strip():
        raise ValueError("В реестре отсутствует идентификатор отчёта")
    legends = _inventory(manifest)
    book = Workbook()
    book.remove(book.active)
    for name, headers in _HEADERS.items():
        _table(book, name, headers, [max(14, min(44, len(h)+9)) for h in headers])
    for row in manifest["sheets"]:
        verified = row.get("status") == "verified"
        matches = legends.get(row.get("legend"), []) if row.get("kind") == "section" and verified else []
        legend = matches[0] if len(matches) == 1 else {}
        result, status, message = _measurement(folder, row, manifest["report_id"], legend)
        source = [row["file"], row.get("appendix"), legend.get("file")]
        _append(book["Охват"], [manifest["report_id"], row["file"], row.get("kind") if verified else "unverified",
                               row.get("status"), status, row.get("appendix") if verified else None,
                               row.get("legend") if verified else None, legend.get("file"),
                               len(result["profiles"]) if result else None, len(result["wells"]) if result else None, message])
        if result is not None:
            _append_sheet(book, result, source, legend)
    for sheet in book:
        sheet.auto_filter.ref = sheet.dimensions
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as stage:
        ready = Path(stage) / "ready.xlsx"
        _save(book, ready)
        try:
            os.link(ready, target)  # Atomic, exclusive publication on filesystems supporting links.
            return
        except OSError as error:
            if error.errno not in {errno.ENOSYS, errno.ENOTSUP, errno.EPERM}:
                raise
        # FAT and other filesystems without links still permit an exclusive reservation.
        with target.open("xb"):
            pass
        try:
            os.replace(ready, target)
        except OSError:
            target.unlink(missing_ok=True)
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="Каталог с inventory.json и результатами PNG")
    parser.add_argument("output", type=Path, help="Новая книга .xlsx")
    args = parser.parse_args(argv)
    try:
        export_report(args.results, args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
