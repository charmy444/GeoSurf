"""Spreadsheets for the standalone geometry experiment, outside the web API."""

import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


PRIMARY_TOLERANCE = 0.35
TOLERANCES = (0.20, PRIMARY_TOLERANCE, 0.50)


def _main_headers():
    headers = ["Номер скважины", "Абсолютная отметка устья", "Абсолютная отметка уровня подземных вод"]
    for i in range(1, 19):
        headers.extend([f"Абсолютная отметка подошвы слоя {i}", f"Описание слоя {i}"])
    return [*headers, "Урановые оруднения с бортовым содержанием 0.01% и более", None]


def _table(book, name, headers, widths):
    sheet = book.create_sheet(name)
    sheet.append(headers)
    sheet.freeze_panes = "B2"
    sheet.sheet_view.showGridLines = False
    sheet.row_dimensions[1].height = 48
    for cell, width in zip(sheet[1], widths, strict=True):
        sheet.column_dimensions[cell.column_letter].width = width
        cell.font = Font(name="Calibri", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="26516A")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    return sheet


def _append(sheet, values):
    sheet.append(values)
    # Treat OCR strings as text, even if a misread identifier starts with '='.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"
        elif isinstance(cell.value, float):
            cell.number_format = "0.00"


def _save(book, path):
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError(f"Ожидался файл .xlsx: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".xlsx", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        book.save(temporary)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _number_cell(number):
    if number is not None:
        value = str(number)
        if value.isascii() and value.isdigit() and len(value) <= 15 and str(int(value)) == value:
            return int(value)
        return value


def write_result(wells, output):
    """Write all candidates from the raster. This operation never opens a reference."""
    book = Workbook()
    book.remove(book.active)
    main = _table(book, "Sheet1", _main_headers(), [16, 20, 23] + [21, 22] * 18 + [19, 19])
    main.merge_cells("AN1:AO1")
    main["E1"].comment = Comment("Прототип измеряет подошвы слоёв. Литология не определялась.", "GeoSurf")
    main["AN1"].comment = Comment("Рудные интервалы в этом эксперименте не измерялись.", "GeoSurf")
    shafts = _table(book, "Скважины", [
        "Ствол слева", "Номер скважины", "Устье, м абс.", "Глубина забоя, м", "Забой, м абс.",
        "Глубина воды, м", "Вода, м абс.", "X устья, пикс.", "Y устья, пикс.", "X забоя, пикс.",
        "Y забоя, пикс.", "Число подошв",
    ], [13, 17, 18, 19, 18, 18, 18, 17, 17, 17, 17, 15])
    layers = _table(book, "Подошвы", [
        "Ствол слева", "Номер скважины", "Слой сверху", "X, пикс.", "Y, пикс.",
        "Глубина от устья, м", "Абсолютная отметка, м",
    ], [14, 18, 15, 15, 15, 23, 24])
    for slot, well in enumerate(wells, 1):
        number, collar = well["number"], well["collar_elevation"]
        depth, water = well["drilled_depth"], well["water_depth"]
        bottom_z = collar - depth if collar is not None and depth is not None else None
        water_z = collar - water if collar is not None and water is not None else None
        row = [_number_cell(number), collar, water_z]
        for layer in well["layers"][:18]:
            row.extend([layer["elevation"], None])
        _append(main, row)
        _append(shafts, [slot, number, collar, depth, bottom_z, water, water_z,
                         *well["top"], *well["bottom"], len(well["layers"])])
        for i, layer in enumerate(well["layers"], 1):
            _append(layers, [slot, number, i, layer["x"], layer["y"], layer["depth"], layer["elevation"]])
    for sheet in (shafts, layers):
        sheet.auto_filter.ref = sheet.dimensions
    _save(book, output)


@dataclass
class _Well:
    number: str | None
    collar: float | None
    water_z: float | None
    bases: list = field(default_factory=list)


def _read(path, *, predicted):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if predicted:
            wells = {}
            for slot, number, collar, _, _, _, water_z, *_ in book["Скважины"].iter_rows(min_row=2, values_only=True):
                wells[slot] = _Well(str(number) if number is not None else None, collar, water_z)
            for slot, _, _, _, _, _, elevation in book["Подошвы"].iter_rows(min_row=2, values_only=True):
                wells[slot].bases.append(elevation)
            return list(wells.values())
        sheet = book["Sheet1"]
        if list(next(sheet.values))[:41] != _main_headers():
            raise ValueError("Заголовки Sheet1 эталона не совпадают с шаблоном")
        result = []
        for number, collar, water_z, *pairs in sheet.iter_rows(min_row=2, values_only=True):
            if number is None and collar is None and not any(value is not None for value in pairs):
                continue
            bases = [pairs[i] for i in range(0, 36, 2) if pairs[i] is not None or pairs[i + 1] is not None]
            result.append(_Well(str(number) if number is not None else None, collar, water_z, bases))
        return result
    finally:
        book.close()


def match_bases(predicted, reference, tolerance):
    """Monotonic one-to-one pairs: maximize matches, then minimize total error."""
    # Each DP cell keeps the best ordered alignment for the two prefixes.
    empty = (0, 0.0, ())
    previous = [empty] * (len(reference) + 1)
    for i, actual in enumerate(predicted):
        current = [empty]
        for j, target in enumerate(reference):
            options = [previous[j + 1], current[j]]
            if actual is not None and target is not None:
                error = abs(actual - target)
                if error <= tolerance + 1e-10:
                    count, score, pairs = previous[j]
                    options.append((count + 1, score - error, pairs + ((i, j),)))
            current.append(max(options, key=lambda option: option[:2]))
        previous = current
    return previous[-1][2]


def _safe_paths(paths):
    resolved = [Path(p).resolve() for p in paths]
    if len(set(resolved)) != len(resolved):
        raise ValueError("Результат, эталон и отчёт требуют отдельных путей")
    for i, path in enumerate(resolved):
        for other in resolved[:i]:
            if path.exists() and other.exists() and path.samefile(other):
                raise ValueError("Два пути указывают на один файл")


def compare_result(result_path, reference_path, report_path):
    """Compare the saved predictions with the organizer's Sheet1 by borehole ID."""
    _safe_paths([result_path, reference_path, report_path])
    predictions = _read(result_path, predicted=True)
    reference = _read(reference_path, predicted=False)
    book = Workbook()
    book.remove(book.active)
    totals = _table(book, "Итог", ["Показатель", "Значение"], [54, 27])
    overview = _table(book, "По скважинам", [
        "Номер", "Статус", "Устье, результат, м", "Устье, эталон, м", "Вода, результат, м абс.",
        "Вода, эталон, м абс.", "Найдено подошв", "В эталоне", "Совпало ±0,35 м", "Пропущено", "Лишние",
    ], [17, 31, 23, 23, 24, 24, 17, 16, 19, 15, 15])
    detail = _table(book, "Сопоставление", [
        "Номер", "Статус", "Слой результата", "Слой эталона", "Отметка результата, м",
        "Отметка эталона, м", "Разница результат − эталон, м",
    ], [17, 26, 19, 18, 25, 24, 30])
    by_id = defaultdict(list)
    for index, well in enumerate(reference):
        by_id[well.number].append(index)
    predicted_counts = Counter(w.number for w in predictions)
    used = set()
    comparisons = []
    for well in predictions:
        ids = by_id[well.number]
        if well.number is not None and predicted_counts[well.number] == len(ids) == 1:
            index = ids[0]
            used.add(index)
            comparisons.append((well, reference[index], "Совпадение номера"))
        else:
            status = "Нет пары по номеру" if well.number is not None else "Номер не прочитан"
            comparisons.append((well, None, status))
    comparisons.extend((None, well, "Нет пары в результате") for i, well in enumerate(reference) if i not in used)
    matches = Counter()
    errors = []
    collar_correct = water_correct = 0
    for actual, expected, status in comparisons:
        a = actual.bases if actual else []
        b = expected.bases if expected else []
        number = (actual or expected).number
        for tolerance in TOLERANCES:
            alignment = match_bases(a, b, tolerance)
            matches[tolerance] += len(alignment)
            if tolerance == PRIMARY_TOLERANCE:
                pairs = alignment
        if actual and expected:
            collar_correct += _same_value(actual.collar, expected.collar)
            water_correct += _same_value(actual.water_z, expected.water_z)
        _append(overview, [number, status, actual.collar if actual else None, expected.collar if expected else None,
                           actual.water_z if actual else None, expected.water_z if expected else None,
                           len(a), len(b), len(pairs), len(b) - len(pairs), len(a) - len(pairs)])
        mapped = {j: i for i, j in pairs}
        matched_predictions = set(mapped.values())
        for j, z in enumerate(b):
            if j in mapped:
                i = mapped[j]
                error = a[i] - z
                errors.append(abs(error))
                _append(detail, [number, "Совпала", i + 1, j + 1, a[i], z, error])
            else:
                _append(detail, [number, "Пропущена", None, j + 1, None, z, None])
        for i, z in enumerate(a):
            if i not in matched_predictions:
                _append(detail, [number, "Лишняя", i + 1, None, z, None, None])
    n_found = sum(len(w.bases) for w in predictions)
    n_ref = sum(len(w.bases) for w in reference)
    n_matched = matches[PRIMARY_TOLERANCE]
    mae = mean(errors) if errors else None
    summary = dict(predicted_wells=len(predictions), reference_wells=len(reference), matched_wells=len(used),
                   exact_collars=collar_correct, exact_water=water_correct, predicted_bases=n_found, reference_bases=n_ref,
                   matched=n_matched, missed=n_ref - n_matched, extra=n_found - n_matched, matched_mae_m=mae,
                   matches_by_tolerance={f"{t:.2f}": matches[t] for t in TOLERANCES})
    for label, value in [
        ("Скважины в результате", len(predictions)), ("Скважины в эталоне", len(reference)),
        ("Совпало уникальных номеров", len(used)), ("Точных отметок устья", collar_correct),
        ("Точных отметок воды", water_correct), ("Подошвы в результате", n_found), ("Подошвы в эталоне", n_ref),
        ("Совпало при допуске ±0,35 м", n_matched), ("Пропущено при ±0,35 м", n_ref - n_matched),
        ("Лишние при ±0,35 м", n_found - n_matched), ("Средняя абсолютная ошибка совпавших подошв, м", mae),
        ("Совпало при ±0,20 м", matches[0.20]), ("Совпало при ±0,50 м", matches[0.50]),
        ("Полнота при ±0,35 м", n_matched / n_ref if n_ref else None),
        ("Точность при ±0,35 м", n_matched / n_found if n_found else None),
    ]:
        _append(totals, [label, value])
    for row in (totals.max_row - 1, totals.max_row):
        totals.cell(row, 2).number_format = "0.0%"
    for sheet in (overview, detail):
        sheet.auto_filter.ref = sheet.dimensions
    _save(book, report_path)
    return summary


def _same_value(a, b):
    return a is not None and b is not None and abs(a - b) < 1e-8
