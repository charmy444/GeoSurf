"""Convert workbook rows and image observations to GeoSurf's SectionResult."""

from collections import Counter, defaultdict, deque
from hashlib import blake2s
from io import BytesIO
from math import isfinite
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException


MAX_WELLS = 200
MAX_WORKSHEET_ROWS = 5_000
STANDARD_LAYERS = 18
ORE_HEADER = "Урановые оруденения с бортовым содержанием 0.01% и более"


def _number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip().replace(",", "."))
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _label(value):
    if isinstance(value, float) and isfinite(value) and value.is_integer():
        return str(int(value))
    if isinstance(value, str):
        return value.strip() or None
    return str(value) if type(value) is int else None


def _key(value):
    return unicodedata.normalize("NFC", " ".join((value or "").split())).casefold()


def _cell_number(value, row_number, description):
    if value is None or value == "":
        return None
    number = _number(value)
    if number is None:
        raise ValueError(f"XLSX, строка {row_number}: {description} должно быть числом.")
    return number


def _workbook_rows(sheet, max_col):
    if sheet.max_row is not None and sheet.max_row > MAX_WORKSHEET_ROWS:
        raise ValueError(f"Лист XLSX превышает {MAX_WORKSHEET_ROWS} строк.")
    rows = sheet.iter_rows(max_row=MAX_WORKSHEET_ROWS + 1, max_col=max_col, values_only=True)
    for row_number, row in enumerate(rows, 1):
        if row_number > MAX_WORKSHEET_ROWS and any(cell is not None for cell in row):
            raise ValueError(f"Лист XLSX превышает {MAX_WORKSHEET_ROWS} строк.")
        yield row


def _read_plan(book):
    plan = defaultdict(deque)
    if "План" in book:
        rows = _workbook_rows(book["План"], 5)
        next(rows, None)
        for number, station, cross, profile, bottom in rows:
            if _label(number):
                plan[_key(_label(number))].append({
                    "station": _number(station), "cross": _number(cross),
                    "bottom": _number(bottom), "profile": _label(profile), "well_id": None,
                })
        return plan
    if "Скважины" not in book:
        return plan

    rows = _workbook_rows(book["Скважины"], 24)
    headers = [_key(_label(value)) for value in next(rows, ())]

    def column(pattern):
        return next((index for index, name in enumerate(headers) if re.search(pattern, name)), None)

    columns = {
        "number": column(r"номер"),
        "station": column(r"станц|вдоль"),
        "cross": column(r"попереч|смещ"),
        "profile": column(r"имя профил|названи.*профил|^профиль$"),
        "profile_id": column(r"id профил"),
        "well_id": column(r"id скважин"),
        "bottom": column(r"отметк.*забо"),
    }

    for row in rows:
        values = {name: row[index] if index is not None else None for name, index in columns.items()}
        number = _label(values["number"])
        if number is None:
            continue
        plan[_key(number)].append({
            "station": _number(values["station"]), "cross": _number(values["cross"]),
            "bottom": _number(values["bottom"]), "well_id": _label(values["well_id"]),
            "profile": _label(values["profile"]) or _label(values["profile_id"]),
        })
    return plan


def _read_extra_layers(book):
    by_id = defaultdict(list)
    if "Слои сверх 18" not in book:
        return by_id
    rows = _workbook_rows(book["Слои сверх 18"], 7)
    next(rows, None)
    for row_number, (_, well_id, _, order, bottom, _, name) in enumerate(rows, 2):
        if _label(well_id) and type(order) is int and order > STANDARD_LAYERS:
            layer = {
                "name": _label(name),
                "bottom": _cell_number(bottom, row_number, "отметка подошвы"),
            }
            by_id[_label(well_id)].append((order, layer))
    return by_id


def _read_rows(book):
    main = book["Sheet1"] if "Sheet1" in book else book.worksheets[0]
    rows = _workbook_rows(main, 41)
    header = [_key(_label(value)) for value in next(rows, ())]
    if (len(header) < 3 or "скважин" not in header[0] or "усть" not in header[1]
            or not any(token in header[2] for token in ("вод", "угв"))):
        raise ValueError("В столбцах A–C нужны номер скважины, отметка устья и отметка подземных вод.")

    plan, extra_layers = _read_plan(book), _read_extra_layers(book)
    ore_headers = {_key(ORE_HEADER), _key(ORE_HEADER.replace("оруденения", "оруднения"))}
    uses_ore_columns = len(header) >= 41 and header[39] in ore_headers
    # The source log leaves both ore cells blank when no interval is listed.
    # GeoSurf exports use an explicit absence marker so unknown data can round-trip.
    blank_ore_is_absent = uses_ore_columns and "Оруденение" not in book.sheetnames
    wells = []
    for row_number, row in enumerate(rows, 2):
        if all(value is None for value in row):
            continue
        if len(wells) >= MAX_WELLS:
            raise ValueError(f"В одной таблице поддерживается до {MAX_WELLS} скважин.")
        number = _label(row[0])
        if number is None and not any(value is not None for value in row[1:]):
            continue
        mouth = _cell_number(row[1], row_number, "отметка устья")
        water = _cell_number(row[2], row_number, "отметка подземных вод")
        plan_rows = plan.get(_key(number))
        layout = plan_rows.popleft() if plan_rows else {}
        layers = []
        for column in range(3, 39, 2):
            bottom, description = row[column:column + 2]
            if bottom is not None or _label(description):
                layers.append({
                    "name": _label(description),
                    "bottom": _cell_number(bottom, row_number, "отметка подошвы"),
                })
        layers.extend(layer for _, layer in sorted(extra_layers.get(layout.get("well_id"), []),
                                                    key=lambda item: item[0]))
        bounds = [layer["bottom"] for layer in layers if layer["bottom"] is not None]
        elevations = ([mouth] if mouth is not None else []) + bounds
        if any(upper <= lower for upper, lower in zip(elevations, elevations[1:])):
            raise ValueError(f"XLSX, строка {row_number}: отметки подошв должны убывать сверху вниз.")
        measured_bottom = layout.get("bottom")
        if measured_bottom is not None and elevations and measured_bottom > elevations[-1]:
            raise ValueError(f"XLSX, строка {row_number}: забой выше последней известной отметки.")
        no_ore = uses_ore_columns and _key(_label(row[39])) == "нет" and row[40] in (None, "")
        ore_top = None if no_ore else _cell_number(row[39], row_number, "глубина кровли рудного интервала")
        ore_bottom = _cell_number(row[40], row_number, "глубина подошвы рудного интервала")
        if ore_top is not None and ore_bottom is not None and not 0 <= ore_top < ore_bottom:
            raise ValueError(f"XLSX, строка {row_number}: отметки рудного интервала должны идти сверху вниз.")
        wells.append({
            "number": number, "mouth": mouth, "water": water,
            "bottom": measured_bottom if measured_bottom is not None else (bounds[-1] if bounds else None),
            "bottom_measured": measured_bottom is not None,
            "station": layout.get("station"), "cross": layout.get("cross"), "profile": layout.get("profile"),
            "layers": layers,
            "ore_top": ore_top if ore_top is not None and ore_top >= 0 else None,
            "ore_bottom": ore_bottom if ore_bottom is not None and ore_bottom >= 0 else None,
            "ore_absent": no_ore or (blank_ore_is_absent and all(value in (None, "") for value in row[39:41])),
        })
    if not wells:
        raise ValueError("В XLSX нет строк скважин.")
    numbers = [(row["profile"], _key(row["number"])) for row in wells if row["number"] is not None]
    if len(set(numbers)) != len(numbers):
        raise ValueError("В одном профиле XLSX повторяется номер скважины.")
    return wells


def read_workbook(payload: bytes) -> list[dict]:
    """Read the team's Sheet1 layout with optional distance and bottom data."""
    data = BytesIO(payload)
    try:
        with ZipFile(data) as archive:
            if sum(item.file_size for item in archive.infolist()) > 64 * 1024 * 1024:
                raise ValueError("Распакованный XLSX превышает 64 МБ.")
        book = load_workbook(data, read_only=True, data_only=True, keep_links=False)
    except (BadZipFile, InvalidFileException, KeyError, OSError) as exc:
        raise ValueError("Не удалось открыть XLSX. Сохраните таблицу в формате .xlsx и повторите загрузку.") from exc
    try:
        if not book.worksheets:
            raise ValueError("В XLSX нет доступных листов.")
        return _read_rows(book)
    finally:
        book.close()


def _point(item, width, height):
    if not isinstance(item, dict):
        return None
    x, y = _number(item.get("x")), _number(item.get("y"))
    if x is None or y is None or not (0 <= x < width and 0 <= y < height):
        return None
    return {"x": x, "y": y}


def _points(items, width, height):
    return [point for item in items or [] if (point := _point(item, width, height)) is not None]


def _collar(observation, width, height):
    direct = _point(observation, width, height)
    if direct is not None:
        return direct
    axis = _points(observation.get("axis"), width, height)
    return axis[0] if axis else None


def _evidence(source, points, note):
    return {"source": source, "points_px": points, "note": note}


def _field(value, evidence=None, status="candidate"):
    if value is None:
        return {"value": None, "status": "unknown", "evidence": []}
    return {"value": value, "status": status, "evidence": [evidence]}


def _calibration(items, coordinate, width, height):
    anchors = []
    coordinates = set()
    for item in items or []:
        point = _point(item, width, height)
        value = _number(item.get("value_m")) if point is not None else None
        if point is None or value is None or point[coordinate] in coordinates:
            continue
        coordinates.add(point[coordinate])
        anchors.append({
            "point_px": point, "value_m": value,
            "evidence": _evidence("geometry", [point], "Отметка шкалы на изображении."),
        })
    anchors.sort(key=lambda anchor: anchor["point_px"][coordinate])
    recognized = len(anchors) >= 2 and len({anchor["value_m"] for anchor in anchors}) >= 2
    return {"status": "recognized" if recognized else "candidate" if anchors else "unknown", "anchors": anchors}


def _match_wells(workbook, observations, width, height):
    by_number = defaultdict(list)
    locations = []
    image_numbers = [_key(_label(observation.get("number"))) for observation in observations]
    table_numbers = [_key(_label(row["number"])) for row in workbook]
    for index, observation in enumerate(observations):
        point = _collar(observation, width, height)
        if point is None:
            continue
        locations.append((point["x"], index))
        if image_numbers[index]:
            by_number[image_numbers[index]].append(index)
    counts = Counter(table_numbers)
    matches = {}
    for row_index, number in enumerate(table_numbers):
        hits = by_number[number]
        if number and counts[number] == 1 and len(hits) == 1:
            matches[row_index] = (hits[0], True)

    warnings = []
    unexpected_numbers = set(image_numbers) - set(table_numbers) - {""}
    if unexpected_numbers:
        warnings.append("На изображении прочитаны номера скважин, которых нет в XLSX. Проверьте комплект файлов.")

    one_profile = len({row.get("profile") for row in workbook}) == 1
    distinct_locations = len({x for x, _ in locations}) == len(locations)
    equal_count = len(workbook) == len(observations) == len(locations)
    if one_profile and distinct_locations and equal_count and not unexpected_numbers:
        ordered = [index for _, index in sorted(locations)]
        numbers_agree = all(not image_numbers[hit] or image_numbers[hit] == table_numbers[row]
                            for row, hit in enumerate(ordered))
        elevation_pairs = [(_number(workbook[row].get("mouth")), _number(observations[hit].get("mouth")))
                           for row, hit in enumerate(ordered) if not image_numbers[hit]]
        measured_pairs = [(table, image) for table, image in elevation_pairs if table is not None and image is not None]
        marks_agree = all(abs(table - image) <= 0.5 for table, image in measured_pairs)
        if numbers_agree and marks_agree and (matches or measured_pairs):
            fallback = {row: (hit, False) for row, hit in enumerate(ordered) if not image_numbers[hit]}
            matches.update(fallback)
            if fallback:
                warnings.append(f"Строки без читаемого номера сопоставлены по порядку устьев: {len(fallback)}. "
                                "Проверьте совмещение на исходном разрезе.")

    unlinked = len(workbook) - len(matches)
    if unlinked:
        warnings.append(f"Для {unlinked} из {len(workbook)} строк XLSX координаты на изображении остаются неизвестными.")
    return matches, warnings


def _class_field(name, source, status, evidence, classes):
    if name is None:
        return _field(None)
    key = _key(name)
    if key not in classes:
        code = blake2s(key.encode("utf-8"), digest_size=8).hexdigest()
        classes[key] = {"lithology_class_id": f"lc_{code}", "label": name, "legend_ref": f"{source}:{code}"}
    return _field(classes[key]["lithology_class_id"], evidence, status)


def _layers(items, token, mouth, source, status, evidence, classes):
    last = mouth
    layers = []
    for number, item in enumerate(items or [], 1):
        if not isinstance(item, dict):
            continue
        lower = _number(item.get("bottom"))
        name = _label(item.get("name"))
        bottom_evidence = evidence
        depth = _number(item.get("bottom_depth")) if source == "image" else None
        if depth is not None:
            lower = round(mouth - depth, 6) if mouth is not None and depth > 0 else None
            bottom_evidence = _evidence(
                "derived", evidence["points_px"],
                "Отметка устья минус глубина подошвы, предложенная локальной LLM и сверенная через OCR.",
            )
        if lower is not None and last is not None and lower >= last:
            lower = None
        if lower is None and not name:
            continue
        layers.append({
            "layer_id": f"ly_{token}_{number}",
            "bottom_elevation_m": _field(lower, bottom_evidence, status),
            "lithology_class_id": _class_field(name, source, status, evidence, classes),
        })
        if lower is not None:
            last = lower
    return layers, last


def _well(token, row, observation, axis, context, classes, matched_by_number):
    from_table = row is not None
    bore_point = axis[:1]
    vision_evidence = _evidence("ocr", bore_point or context, "Предварительное чтение изображения.")
    table_note = "Импорт значения из XLSX."
    if not bore_point or not matched_by_number:
        table_note += " Привязка строки к точке изображения по номеру не подтверждена."
    table_evidence = _evidence("manual", (bore_point if matched_by_number else []) or context, table_note)
    measured_evidence = table_evidence if from_table else vision_evidence
    measured_status = "confirmed" if from_table else "candidate"
    values = row if from_table else observation
    number = _label(values.get("number"))
    mouth = _number(values.get("mouth"))
    station, offset = _number(values.get("station")), _number(values.get("cross"))
    layer_evidence = table_evidence if from_table else _evidence(
        "ocr", axis or context,
        "Локальная LLM предложила название породы и глубину подошвы. Обе напечатанные подписи сверены через OCR.",
    )
    layers, last = _layers(values.get("layers"), token, mouth, "xlsx" if from_table else "image",
                           measured_status, layer_evidence, classes)
    water_depth = _number(observation.get("water_depth"))
    if water_depth is not None and water_depth < 0:
        water_depth = None
    if from_table and (water := _number(values.get("water"))) is not None:
        water_elevation = _field(water, table_evidence, "confirmed")
        depth = round(mouth - water, 6) if mouth is not None and mouth >= water else None
        water_depth_field = _field(
            depth, _evidence("derived", table_evidence["points_px"], "Отметка устья минус отметка УГВ из XLSX."),
            "confirmed",
        )
    elif water_depth is not None and (not from_table or matched_by_number):
        derived = _evidence("derived", vision_evidence["points_px"], "Отметка устья минус глубина УГВ на изображении.")
        water_elevation = _field(round(mouth - water_depth, 6) if mouth is not None else None, derived)
        water_depth_field = _field(water_depth, vision_evidence)
    else:
        water_elevation, water_depth_field = _field(None), _field(None)

    bottom = _number(values.get("bottom")) if from_table and values.get("bottom_measured", True) else None
    reported_depth = _number(observation.get("total_depth"))
    if reported_depth is not None and reported_depth < 0:
        reported_depth = None
    if bottom is not None:
        bottom_field = _field(bottom, table_evidence, "confirmed")
        depth = round(mouth - bottom, 6) if mouth is not None and mouth >= bottom else None
        total_depth = _field(
            depth, _evidence("derived", table_evidence["points_px"], "Отметка устья минус отметка забоя из XLSX."),
            "confirmed",
        )
    elif reported_depth is not None and (not from_table or matched_by_number):
        candidate = round(mouth - reported_depth, 6) if mouth is not None else None
        if candidate is not None and last is not None and candidate > last:
            candidate, reported_depth = None, None
        bottom_field = _field(candidate, _evidence("derived", vision_evidence["points_px"],
                                                   "Отметка устья минус напечатанная глубина."))
        total_depth = _field(reported_depth, vision_evidence)
    else:
        bottom_field, total_depth = _field(None), _field(None)

    ore_top, ore_bottom = values.get("ore_top"), values.get("ore_bottom")
    ore = []
    if ore_top is not None or ore_bottom is not None:
        thickness = round(ore_bottom - ore_top, 6) if ore_top is not None and ore_bottom is not None else None
        ore.append({
            "interval_id": f"in_{token}_1",
            "grade": _field("gte_0_01", table_evidence, "confirmed"),
            "top_depth_m": _field(ore_top, table_evidence, "confirmed"),
            "bottom_depth_m": _field(ore_bottom, table_evidence, "confirmed"),
            "thickness_m": _field(thickness, _evidence("derived", table_evidence["points_px"],
                                                       "Разность глубин подошвы и кровли."), "confirmed"),
            "reported_grade_percent": _field(None),
        })
    ore_presence = "present" if ore else "none" if values.get("ore_absent") else None
    return {
        "well_id": f"wl_{token}", "number": _field(number, measured_evidence, measured_status),
        "mouth_elevation_m": _field(mouth, measured_evidence, measured_status),
        "groundwater_depth_m": water_depth_field, "groundwater_elevation_m": water_elevation,
        "total_depth_m": total_depth, "bottom_elevation_m": bottom_field,
        "station_m": _field(station, measured_evidence, measured_status),
        "plan_offset_m": _field(offset, measured_evidence, measured_status),
        "axis_px": axis, "layers": layers,
        "ore_presence": _field(ore_presence, table_evidence, "confirmed"),
        "ore_intervals": ore,
    }


def build_section(filename: str, width: int, height: int, vision: dict,
                  workbook: list[dict] | None = None) -> dict:
    """Assemble a canonical result from an image and optional authoritative table."""
    observations = [item for item in vision.get("wells", []) if isinstance(item, dict)]
    rect = {"x": 0, "y": 0, "width": width, "height": height}
    context = [{"x": 0, "y": 0}, {"x": width - 1, "y": height - 1}]
    horizontal = _calibration(vision.get("horizontal_anchors"), "x", width, height)
    vertical = _calibration(vision.get("vertical_anchors"), "y", width, height)
    grouped = defaultdict(list)
    matches = {}
    if workbook is not None:
        matches, alignment_warnings = _match_wells(workbook, observations, width, height)
        vision["alignment_warnings"] = alignment_warnings
    classes = {}
    for index in range(len(workbook) if workbook is not None else len(observations)):
        row = workbook[index] if workbook is not None else None
        if row is None:
            observation, matched_by_number = observations[index], False
        elif index in matches:
            observation_index, matched_by_number = matches[index]
            observation = observations[observation_index]
        else:
            observation, matched_by_number = {}, False
        axis = _points(observation.get("axis"), width, height)
        collar = _point(observation, width, height)
        if collar is not None and (not axis or collar != axis[0]):
            axis.insert(0, collar)
        profile = row.get("profile") if row is not None else None
        grouped[profile].append(_well(str(index + 1), row, observation, axis, context, classes, matched_by_number))

    if not grouped:
        grouped[None] = []
    profiles = []
    for index, (name, wells) in enumerate(grouped.items(), 1):
        named = _field(name, _evidence("manual", context, "Имя профиля из XLSX."), "confirmed") if name else _field(None)
        profiles.append({
            "profile_id": f"pr_{index}", "name": named, "rect_px": rect,
            "horizontal_calibration": horizontal, "vertical_calibration": vertical,
            "wells": wells, "contours": [],
        })
    return {
        "schema_version": "1.0", "source": {"filename": filename, "width_px": width, "height_px": height},
        "profiles": profiles, "classes": list(classes.values()),
    }


def _append(sheet, values):
    sheet.append(values)
    for column, value in enumerate(values, 1):
        if isinstance(value, str):
            sheet.cell(sheet.max_row, column).data_type = "s"


def _value(record, name):
    return record[name]["value"]


def _excel_number(number):
    if number and re.fullmatch(r"(?:0|-?[1-9][0-9]{0,14})", number):
        return int(number)
    return number


def export_workbook(section: dict) -> bytes:
    """Write Sheet1 and supplementary sheets from exactly this SectionResult."""
    book = Workbook()
    main = book.active
    main.title = "Sheet1"
    survey = book.create_sheet("Скважины")
    ore_sheet = book.create_sheet("Оруденение")
    overflow = None
    labels = {item["lithology_class_id"]: item["label"] for item in section["classes"]}
    headers = ["Номер скважины", "Абсолютная отметка устья", "Абсолютная отметка уровня подземных вод"]
    for number in range(1, STANDARD_LAYERS + 1):
        headers.extend([f"Абсолютная отметка подошвы слоя {number}", f"Описание слоя {number}"])
    _append(main, headers + [ORE_HEADER, None])
    main.merge_cells("AN1:AO1")
    _append(survey, [
        "ID профиля", "Имя профиля", "ID скважины", "Номер скважины", "Отметка устья, м",
        "Глубина забоя, м", "Отметка забоя, м", "Глубина УГВ, м", "Отметка УГВ, м", "Станция, м", "Смещение, м",
    ])
    _append(ore_sheet, [
        "ID профиля", "ID скважины", "ID интервала", "Категория", "Глубина кровли, м", "Глубина подошвы, м",
        "Отметка кровли, м", "Отметка подошвы, м", "Мощность, м", "Напечатанное содержание, %",
    ])
    for profile in section["profiles"]:
        profile_id = profile["profile_id"]
        for well in profile["wells"]:
            number, mouth = _value(well, "number"), _value(well, "mouth_elevation_m")
            water = _value(well, "groundwater_elevation_m")
            well_id, layers = well["well_id"], well["layers"]
            values = [_excel_number(number), mouth, water]
            for layer in layers[:STANDARD_LAYERS]:
                values.extend([_value(layer, "bottom_elevation_m"), labels.get(_value(layer, "lithology_class_id"))])
            values.extend([None] * (39 - len(values)))
            _append(survey, [
                profile_id, _value(profile, "name"), well_id, number, mouth, _value(well, "total_depth_m"),
                _value(well, "bottom_elevation_m"), _value(well, "groundwater_depth_m"), water,
                _value(well, "station_m"), _value(well, "plan_offset_m"),
            ])
            intervals = well["ore_intervals"]
            high_grade = [
                interval for interval in intervals
                if _value(interval, "grade") == "gte_0_01"
                and interval["grade"]["status"] in {"confirmed", "recognized"}
            ]
            first = min(high_grade, key=lambda item: (_value(item, "top_depth_m") is None,
                                                       _value(item, "top_depth_m") or 0), default=None)
            if first is not None:
                values.extend([_value(first, "top_depth_m"), _value(first, "bottom_depth_m")])
            elif _value(well, "ore_presence") == "none":
                values.append("нет")
            _append(main, values)
            for interval in intervals:
                top, bottom = _value(interval, "top_depth_m"), _value(interval, "bottom_depth_m")
                _append(ore_sheet, [
                    profile_id, well_id, interval["interval_id"], _value(interval, "grade"), top, bottom,
                    round(mouth - top, 6) if mouth is not None and top is not None else None,
                    round(mouth - bottom, 6) if mouth is not None and bottom is not None else None,
                    _value(interval, "thickness_m"), _value(interval, "reported_grade_percent"),
                ])
            for index, layer in enumerate(layers[STANDARD_LAYERS:], STANDARD_LAYERS + 1):
                if overflow is None:
                    overflow = book.create_sheet("Слои сверх 18")
                    _append(overflow, ["ID профиля", "ID скважины", "ID слоя", "Номер слоя",
                                       "Отметка подошвы, м", "ID класса", "Описание слоя"])
                class_id = _value(layer, "lithology_class_id")
                _append(overflow, [profile_id, well_id, layer["layer_id"], index,
                                   _value(layer, "bottom_elevation_m"), class_id, labels.get(class_id)])
    for sheet in book.worksheets:
        sheet.freeze_panes = "B2"
    data = BytesIO()
    book.save(data)
    return data.getvalue()
