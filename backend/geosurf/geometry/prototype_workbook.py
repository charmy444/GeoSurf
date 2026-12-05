"""Spreadsheets for the standalone geometry experiment, outside the web API."""

import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell import Cell
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill


PRIMARY_TOLERANCE = 0.35
TOLERANCES = (0.20, PRIMARY_TOLERANCE, 0.50)
KIND_LABELS = {"contact": "Протяжённая граница", "local_mark": "Локальный штрих", "unknown": "Тип не записан"}
PROFILE_COLUMN = "ID профиля"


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


def _append(sheet, values, *, number_formats=None):
    """Append typed cells in one pass, without scanning previously written rows."""
    cells = []
    for column, value in enumerate(values, 1):
        cell = Cell(sheet, value=value)
        if isinstance(value, str):
            # A misread identifier starting with '=' must remain literal text.
            cell.data_type = "s"
        if number_formats and column in number_formats:
            cell.number_format = number_formats[column]
        elif isinstance(value, float):
            cell.number_format = "0.00"
        cells.append(cell)
    sheet.append(cells)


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


def _write_profiles(book, profiles, wells):
    with_names = any(p.get("name") for p in profiles)
    sheet = _table(book, "Профили", [
        PROFILE_COLUMN, "Поисковая линия", "Способ выделения", "X начало, пикс.", "Y начало, пикс.",
        "X конец, пикс.", "Y конец, пикс.", "Число скважин", "Состояние области",
    ] + (["Название области оператора"] if with_names else []),
        [16, 24, 21, 17, 17, 17, 17, 16, 29] + ([29] if with_names else []))
    sheet["B1"].comment = Comment("Обозначение поисковой линии на исходном листе. "
                                  "Пустая ячейка означает, что оно не определено.", "GeoSurf")
    for cell in ("F1", "G1"):
        sheet[cell].comment = Comment("Правая и нижняя границы не входят в область.", "GeoSurf")
    counts = Counter(w.get("profile_id") for w in wells)
    lines = {}
    for profile in profiles:
        key = profile["id"]
        if not key or key in lines:
            raise ValueError(f"ID профиля должен быть непустым и уникальным: {key!r}")
        lines[key] = profile["line"]
        method = {"auto": "Автоматически", "manual": "Вручную"}[profile["method"]]
        status = "Скважины найдены" if counts[key] else "Скважины не найдены"
        _append(sheet, [key, lines[key], method, *profile["rect"], counts[key], status])
        if profile.get("name"):
            cell = sheet.cell(sheet.max_row, 10, profile["name"])
            cell.data_type = "s"
    for key, count in counts.items():
        if key not in lines:
            _append(sheet, [key, None, None, None, None, None, None, count, "Область не определена"])
    sheet.auto_filter.ref = sheet.dimensions
    return lines


def write_result(wells, output, *, profiles=None):
    """Write all candidates from the raster. This operation never opens a reference."""
    wells = list(wells)
    scoped = profiles is not None or any(w.get("profile_id") is not None for w in wells)
    profile_header = [PROFILE_COLUMN] if scoped else []
    profile_width = [16] if scoped else []
    book = Workbook()
    book.remove(book.active)
    main = _table(book, "Sheet1", _main_headers() + ([PROFILE_COLUMN, "Поисковая линия"] if scoped else []),
                  [16, 20, 23] + [21, 22] * 18 + [19, 19] + ([16, 24] if scoped else []))
    main.merge_cells("AN1:AO1")
    guide = "Все отметки и их координаты на оси скважины приведены на листе «Подошвы», включая записи после 18-й."
    if any(layer.get("kind") == "local_mark" for well in wells for layer in well["layers"]):
        guide += " Жёлтым выделены локальные штрихи. Сверьте эти места с исходным разрезом."
        main["D1"].fill = PatternFill("solid", fgColor="845700")
    main["D1"].comment = Comment(guide, "GeoSurf")
    main["E1"].comment = Comment("Прототип измеряет подошвы слоёв. Литология не определялась.", "GeoSurf")
    main["AN1"].comment = Comment("Рудные интервалы в этом эксперименте не измерялись.", "GeoSurf")
    shaft_header = "Ствол по порядку" if scoped else "Ствол слева"
    shafts = _table(book, "Скважины", [
        shaft_header, "Номер скважины", "Устье, м абс.", "Глубина забоя, м", "Забой, м абс.",
        "Глубина воды, м", "Вода, м абс.", "X устья, пикс.", "Y устья, пикс.", "X забоя, пикс.",
        "Y забоя, пикс.", "Число подошв",
    ] + profile_header, [13, 17, 18, 19, 18, 18, 18, 17, 17, 17, 17, 15] + profile_width)
    layers = _table(book, "Подошвы", [
        shaft_header, "Номер скважины", "Слой сверху", "X, пикс.", "Y, пикс.",
        "Глубина от устья, м", "Абсолютная отметка, м", "Тип признака",
    ] + profile_header, [14, 18, 15, 15, 15, 23, 24, 26] + profile_width)
    lines = _write_profiles(book, profiles or [], wells) if scoped else {}
    mark_fill = PatternFill("solid", fgColor="FFF2CD")
    for slot, well in enumerate(wells, 1):
        number, collar = well["number"], well["collar_elevation"]
        depth, water = well["drilled_depth"], well["water_depth"]
        bottom_z = collar - depth if collar is not None and depth is not None else None
        water_z = collar - water if collar is not None and water is not None else None
        row = [_number_cell(number), collar, water_z]
        for layer in well["layers"][:18]:
            row.extend([layer["elevation"], None])
        profile_id = well.get("profile_id")
        suffix = [profile_id] if scoped else []
        if scoped:
            row.extend([None] * (41 - len(row)) + [profile_id, lines.get(profile_id)])
        _append(main, row)
        _append(shafts, [slot, number, collar, depth, bottom_z, water, water_z,
                         *well["top"], *well["bottom"], len(well["layers"]), *suffix])
        for i, layer in enumerate(well["layers"], 1):
            kind = layer.get("kind", "unknown")
            label = KIND_LABELS[kind]
            _append(layers, [slot, number, i, layer["x"], layer["y"], layer["depth"], layer["elevation"], label,
                             *suffix])
            if i <= 18:
                cell = main.cell(slot + 1, 2 * i + 2)
                cell.comment = Comment(f"{label}. На исходном изображении X = {layer['x']}, Y = {layer['y']} пикс.",
                                       "GeoSurf")
                if kind == "local_mark":
                    cell.fill = mark_fill
    for sheet in (shafts, layers):
        sheet.auto_filter.ref = sheet.dimensions
    _save(book, output)


@dataclass
class _Well:
    number: str | None
    collar: float | None
    water_z: float | None
    bases: list = field(default_factory=list)
    kinds: list = field(default_factory=list)
    base_numbers: list = field(default_factory=list)
    profile_id: str | None = None


def _profile_column(headers):
    return next((i for i, col in enumerate(headers) if col in (PROFILE_COLUMN, "profile_id")), None)


def _profile_id(row, column):
    value = row[column] if column is not None else None
    return str(value) if value is not None else None


def _read(path, *, predicted):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if predicted:
            wells = {}
            shaft_rows = iter(book["Скважины"].values)
            column = _profile_column(next(shaft_rows))
            for row in shaft_rows:
                slot, number, collar, _, _, _, water_z, *_ = row
                wells[slot] = _Well(str(number) if number is not None else None, collar, water_z,
                                    profile_id=_profile_id(row, column))
            codes = {label: code for code, label in KIND_LABELS.items()}
            for slot, _, order, _, _, _, elevation, label in book["Подошвы"].iter_rows(
                min_row=2, max_col=8, values_only=True
            ):
                wells[slot].bases.append(elevation)
                wells[slot].base_numbers.append(order)
                # The first experiment stored only the seven numeric/identity columns.
                wells[slot].kinds.append("unknown" if label is None else codes[label])
            return list(wells.values())
        sheet = book["Sheet1"]
        rows = iter(sheet.values)
        headers = next(rows)
        if list(headers[:41]) != _main_headers():
            raise ValueError("Заголовки Sheet1 эталона не совпадают с шаблоном")
        column = _profile_column(headers)
        result = []
        for row in rows:
            number, collar, water_z, *pairs = row[:41]
            if all(value is None for value in row[:41]):
                continue
            populated = [i for i in range(0, 36, 2) if pairs[i] is not None or pairs[i + 1] is not None]
            result.append(_Well(str(number) if number is not None else None, collar, water_z,
                                bases=[pairs[i] for i in populated], base_numbers=[i // 2 + 1 for i in populated],
                                profile_id=_profile_id(row, column)))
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
        raise ValueError("Для каждой входной книги и отчёта нужен отдельный путь")
    for i, path in enumerate(resolved):
        for other in resolved[:i]:
            if path.exists() and other.exists() and path.samefile(other):
                raise ValueError("Два пути указывают на один файл")


def _evaluate(predictions, reference):
    """Align the same unique IDs and ordered layers for both report generations."""
    by_number = defaultdict(list)
    by_profile = defaultdict(list)
    for index, well in enumerate(reference):
        by_number[well.number].append(index)
        if well.profile_id is not None:
            by_profile[well.profile_id, well.number].append(index)
    predicted_counts = Counter(w.number for w in predictions)
    scoped_counts = Counter((w.profile_id, w.number) for w in predictions)
    used = set()
    rows = []
    matches = Counter()
    hits = {}
    for actual in predictions:
        key = actual.profile_id, actual.number
        indices = by_profile[key]
        if indices:
            unambiguous = scoped_counts[key] == 1 and len(indices) == 1
        else:
            # A legacy, unscoped reference can only establish a globally unique number.
            indices = by_number[actual.number]
            unambiguous = (predicted_counts[actual.number] == 1 and len(indices) == 1
                           and reference[indices[0]].profile_id is None)
        if actual.number is None or not unambiguous:
            status = "Нет пары по номеру" if actual.number is not None else "Номер не прочитан"
            rows.append((actual, None, status, ()))
            continue
        index = indices[0]
        used.add(index)
        expected = reference[index]
        alignments = {t: match_bases(actual.bases, expected.bases, t) for t in TOLERANCES}
        matches.update({t: len(pairs) for t, pairs in alignments.items()})
        pairs = alignments[PRIMARY_TOLERANCE]
        for i, j in pairs:
            hits[index, j] = actual.bases[i], KIND_LABELS[actual.kinds[i]]
        rows.append((actual, expected, "Совпадение номера", pairs))
    rows.extend((None, well, "Нет пары в результате", ()) for i, well in enumerate(reference) if i not in used)
    return rows, matches, hits


def _add_history(book, reference, previous, current_hits, current_counts, current_total):
    _, previous_counts, previous_hits = _evaluate(previous, reference)
    previous_total = sum(len(w.bases) for w in previous)
    n_reference = sum(len(w.bases) for w in reference)
    prior_tp, current_tp = len(previous_hits), len(current_hits)
    overview = _table(book, "Было и стало", ["Показатель", "Прежний прогон", "Новый прогон"], [39, 23, 23])
    _append(overview, ["Подошв в эталоне", n_reference, n_reference])
    _append(overview, ["Кандидатов", previous_total, current_total])
    for tolerance in TOLERANCES:
        label = f"Совпало при ±{tolerance:.2f} м".replace(".", ",")
        _append(overview, [label, previous_counts[tolerance], current_counts[tolerance]])
    _append(overview, ["Лишние при ±0,35 м", previous_total - prior_tp, current_total - current_tp])
    _append(overview, ["Пропущено при ±0,35 м", n_reference - prior_tp, n_reference - current_tp])
    for label, old_denom, new_denom in [("Точность", previous_total, current_total), ("Полнота", n_reference, n_reference)]:
        _append(overview, [label + " при ±0,35 м", prior_tp / old_denom if old_denom else None,
                           current_tp / new_denom if new_denom else None])
        for column in (2, 3):
            overview.cell(overview.max_row, column).number_format = "0.0%"
    missed = _table(book, "Прежние пропуски", [
        "Номер скважины", "Слой эталона", "Отметка эталона, м", "Новый прогон, ±0,35 м",
        "Тип признака", "Новая отметка, м", "Разница результат − эталон, м", "Порядок скважины в эталоне", PROFILE_COLUMN,
    ], [17, 15, 23, 26, 26, 22, 30, 18, 16])
    missed["H1"].comment = Comment("Порядковый номер скважины среди непустых записей эталона, "
                                   "начиная с 1. Различает повторяющиеся или отсутствующие номера.", "GeoSurf")
    for slot, well in enumerate(reference):
        for j, target in enumerate(well.bases):
            key = slot, j
            if key in previous_hits:
                continue
            if key in current_hits:
                z, label = current_hits[key]
                row = ["Найдена", label, z, z - target]
            else:
                row = ["Пропущена", None, None, None]
            _append(missed, [well.number, well.base_numbers[j], target, *row, slot + 1, well.profile_id])
    missed.auto_filter.ref = missed.dimensions
    return dict(predicted_bases=previous_total, matched=prior_tp, missed=n_reference - prior_tp,
                extra=previous_total - prior_tp, matches_by_tolerance={f"{t:.2f}": previous_counts[t] for t in TOLERANCES},
                recovered=len(current_hits.keys() - previous_hits.keys()),
                lost_previous_matches=len(previous_hits.keys() - current_hits.keys()))


def compare_result(result_path, reference_path, report_path, *, previous_path=None):
    """Compare saved forecasts with the same reference; optionally trace previously missed layers."""
    paths = [result_path, reference_path, report_path]
    if previous_path is not None:
        paths.append(previous_path)
    _safe_paths(paths)
    predictions = _read(result_path, predicted=True)
    reference = _read(reference_path, predicted=False)
    book = Workbook()
    book.remove(book.active)
    totals = _table(book, "Итог", ["Показатель", "Значение"], [54, 27])
    overview = _table(book, "По скважинам", [
        "Номер", "Статус", "Устье, результат, м", "Устье, эталон, м", "Вода, результат, м абс.",
        "Вода, эталон, м абс.", "Найдено подошв", "В эталоне", "Совпало ±0,35 м", "Пропущено", "Лишние", PROFILE_COLUMN,
    ], [17, 31, 23, 23, 24, 24, 17, 16, 19, 15, 15, 16])
    detail = _table(book, "Сопоставление", [
        "Номер", "Статус", "Слой результата", "Слой эталона", "Отметка результата, м",
        "Отметка эталона, м", "Разница результат − эталон, м", "Тип признака", PROFILE_COLUMN,
    ], [17, 26, 19, 18, 25, 24, 30, 26, 16])
    by_kind = _table(book, "По типу признака", [
        "Тип признака", "Кандидатов", "Совпало ±0,35 м", "Лишние", "Доля совпавших кандидатов",
    ], [26, 17, 20, 16, 25])
    comparisons, matches, current_hits = _evaluate(predictions, reference)
    matched_wells = sum(actual is not None and expected is not None for actual, expected, _, _ in comparisons)
    all_kinds = Counter(kind for well in predictions for kind in well.kinds)
    matched_kinds = Counter()
    errors = []
    collar_correct = water_correct = 0
    for actual, expected, status, pairs in comparisons:
        a = actual.bases if actual else []
        b = expected.bases if expected else []
        number = (actual or expected).number
        profile_id = (actual or expected).profile_id
        if actual and expected:
            collar_correct += _same_value(actual.collar, expected.collar)
            water_correct += _same_value(actual.water_z, expected.water_z)
        _append(overview, [number, status, actual.collar if actual else None, expected.collar if expected else None,
                           actual.water_z if actual else None, expected.water_z if expected else None,
                           len(a), len(b), len(pairs), len(b) - len(pairs), len(a) - len(pairs), profile_id])
        mapped = {j: i for i, j in pairs}
        matched_predictions = set(mapped.values())
        for j, z in enumerate(b):
            if j in mapped:
                i = mapped[j]
                error = a[i] - z
                errors.append(abs(error))
                kind = actual.kinds[i]
                matched_kinds[kind] += 1
                _append(detail, [number, "Совпала", actual.base_numbers[i], expected.base_numbers[j],
                                 a[i], z, error, KIND_LABELS[kind], profile_id])
            else:
                _append(detail, [number, "Пропущена", None, expected.base_numbers[j], None, z, None, None, profile_id])
        for i, z in enumerate(a):
            if i not in matched_predictions:
                _append(detail, [number, "Лишняя", actual.base_numbers[i], None, z, None, None,
                                 KIND_LABELS[actual.kinds[i]], profile_id])
    n_found = sum(len(w.bases) for w in predictions)
    n_ref = sum(len(w.bases) for w in reference)
    n_matched = matches[PRIMARY_TOLERANCE]
    mae = mean(errors) if errors else None
    summary = dict(predicted_wells=len(predictions), reference_wells=len(reference), matched_wells=matched_wells,
                   exact_collars=collar_correct, exact_water=water_correct, predicted_bases=n_found, reference_bases=n_ref,
                   matched=n_matched, missed=n_ref - n_matched, extra=n_found - n_matched, matched_mae_m=mae,
                   matches_by_tolerance={f"{t:.2f}": matches[t] for t in TOLERANCES})
    summary["by_kind"] = {}
    for kind, label in KIND_LABELS.items():
        count, hits = all_kinds[kind], matched_kinds[kind]
        if kind == "unknown" and not count:
            continue
        summary["by_kind"][kind] = {"predicted": count, "matched": hits, "extra": count - hits}
        _append(by_kind, [label, count, hits, count - hits, hits / count if count else None])
        by_kind.cell(by_kind.max_row, 5).number_format = "0.0%"
    for label, value in [
        ("Скважины в результате", len(predictions)), ("Скважины в эталоне", len(reference)),
        ("Совпало уникальных номеров", matched_wells), ("Точных отметок устья", collar_correct),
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
    for sheet in (overview, detail, by_kind):
        sheet.auto_filter.ref = sheet.dimensions
    if previous_path is not None:
        previous = _read(previous_path, predicted=True)
        summary["previous"] = _add_history(book, reference, previous, current_hits, matches, n_found)
    _save(book, report_path)
    return summary


def _same_value(a, b):
    return a is not None and b is not None and abs(a - b) < 1e-8
