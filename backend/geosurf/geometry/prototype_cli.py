"""Offline geometry experiment. Run with python -m geosurf.geometry.prototype_cli --help."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .prototype import detect_contacts, detect_profile_axes, labelled_datums
from .prototype_profiles import detect_profile_rects, hinted_regions
from .prototype_ticks import shaft_features
from .prototype_titles import read_line_title
from .prototype_workbook import compare_result, write_result


def _layer_points(image, top, bottom, datums, include_local_marks):
    contacts = detect_contacts(image, top, bottom)
    returns, marks, stroke = shaft_features(image, top, bottom)
    points = [(x, y, "contact") for x, y in contacts]
    for x, y in sorted(set(returns)):
        if all(abs(y - found_y) > max(1, stroke // 2) for _, found_y, _ in points):
            points.append((x, y, "contact"))
    if include_local_marks:
        boundaries = [y for _, y, _ in points]
        for x, y in marks:
            if all(abs(y - boundary) > stroke + 1 for boundary in boundaries):
                points.append((x, y, "local_mark"))
    return sorted((p for p in points if all(abs(p[1] - datum) > 2 for datum in datums)),
                  key=lambda p: p[1])


def _extract_panel(image, axes, profile_id, offset, include_local_marks):
    from .prototype_ocr import read_labels

    dx, dy = offset
    datums = labelled_datums(image, axes)
    wells = []
    for top, bottom in axes:
        labels = read_labels(image, top, bottom)
        collar = labels["collar_elevation"]
        span = labels["drilled_depth"]
        layers = []
        for x, y, kind in _layer_points(image, top, bottom, datums, include_local_marks):
            depth = span * (y - top[1]) / (bottom[1] - top[1]) if span is not None else None
            elevation = collar - depth if depth is not None and collar is not None else None
            layers.append(dict(x=x+dx, y=y+dy, depth=depth, elevation=elevation, kind=kind))
        wells.append(dict(**labels, top=(top[0]+dx, top[1]+dy), bottom=(bottom[0]+dx, bottom[1]+dy),
                          layers=layers, profile_id=profile_id))
    return wells


def extract_sheet(image, *, include_local_marks=False, profile_hints=None):
    """Measure wells within each panel, keeping all published coordinates on the original sheet."""
    regions = ([(rect, None) for rect in detect_profile_rects(image)] if profile_hints is None
               else hinted_regions(image.shape, profile_hints))
    wells, profiles = [], []
    for index, (rect, name) in enumerate(regions, 1):
        x0, y0, x1, y1 = rect
        crop = image[y0:y1, x0:x1]
        axes = detect_profile_axes(crop)
        key = f"P{index}"
        profiles.append(dict(id=key, rect=rect, line=read_line_title(crop, axes), name=name,
                             method="auto" if profile_hints is None else "manual"))
        wells.extend(_extract_panel(crop, axes, key, (x0, y0), include_local_marks))
    return wells, profiles


def extract(image, *, include_local_marks=False):
    return extract_sheet(image, include_local_marks=include_local_marks)[0]


def _save_png(canvas, path):
    ok, encoded = cv2.imencode(".png", canvas)
    if not ok:
        raise ValueError(f"Не удалось создать PNG {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded.tobytes())


def write_overlay(image, wells, path, profiles=None):
    canvas = image.copy()
    colors = [(161, 98, 12), (130, 48, 151), (77, 117, 16)]
    for i, profile in enumerate(profiles or []):
        x0, y0, x1, y1 = profile["rect"]
        color = colors[i % len(colors)]
        stroke = max(1, round(min(x1-x0, y1-y0) / 400))
        cv2.rectangle(canvas, (x0+stroke, y0+stroke), (x1-1-stroke, y1-1-stroke), color, stroke)
        label = profile["id"] + (" / " + profile["line"].split()[-1] if profile["line"] else " / ?")
        scale = max(.5, min(2.4, stroke * .36))
        (w, h), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, max(1, stroke//2))
        x, y = x0+3*stroke, y0+3*stroke
        cv2.rectangle(canvas, (x, y), (x+w+2*stroke, y+h+base+2*stroke), color, -1)
        cv2.putText(canvas, label, (x+stroke, y+h+stroke), cv2.FONT_HERSHEY_SIMPLEX, scale,
                    (255, 255, 255), max(1, stroke//2), cv2.LINE_AA)
    for well in wells:
        cv2.line(canvas, well["top"], well["bottom"], (170, 72, 10), 2, cv2.LINE_AA)
        for i, layer in enumerate(well["layers"], 1):
            x, y = layer["x"], layer["y"]
            cv2.circle(canvas, (x, y), 6, (255, 255, 255), -1, cv2.LINE_AA)
            color = (134, 30, 165)
            if layer["kind"] == "local_mark":
                color = (0, 112, 203)
                cv2.drawMarker(canvas, (x, y), color, cv2.MARKER_DIAMOND, 12, 2, cv2.LINE_AA)
            else:
                cv2.circle(canvas, (x, y), 5, color, -1, cv2.LINE_AA)
            cv2.putText(canvas, str(i), (x-29, y+5), cv2.FONT_HERSHEY_SIMPLEX, 0.44,
                        color, 1, cv2.LINE_AA)
    _save_png(canvas, path)


def main():
    parser = argparse.ArgumentParser(description="Скважины и подошвы на разрезе с линейной шкалой глубины.")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("extract", help="Измерить JPG/PNG и записать XLSX")
    scan.add_argument("image", type=Path)
    scan.add_argument("result", type=Path)
    scan.add_argument("--include-local-marks", action="store_true",
                      help="Добавить в XLSX неоднозначные штрихи около ствола с отдельной пометкой")
    scan.add_argument("--overlay", type=Path, help="PNG с точками, нумерация сверху вниз по каждой скважине")
    scan.add_argument("--profiles-dir", type=Path, help="Каталог для отдельных изображений P1.png, P2.png и т. д.")
    scan.add_argument("--profile-hints", type=Path, help="JSON-массив областей с rect_px (x, y, width, height) и необязательным name")
    compare = commands.add_parser("compare", help="Сверить сохранённую книгу с отдельным эталоном")
    for key in ("result", "reference", "report"):
        compare.add_argument(key, type=Path)
    compare.add_argument("--previous", type=Path, help="Старая выгрузка для разбора пропущенных ранее отметок")
    for command in (scan, compare):
        command.add_argument("--overwrite", action="store_true", help="Заменить существующие выходные файлы")
    args = parser.parse_args()
    outputs = [args.report] if args.command == "compare" else [args.result, args.overlay]
    for output in outputs:
        if output is not None and output.exists() and not args.overwrite:
            parser.error(f"Выходной файл уже существует: {output}. Выберите другое имя или укажите --overwrite.")
    if args.command == "compare":
        summary = compare_result(args.result, args.reference, args.report, previous_path=args.previous)
    else:
        if args.result.suffix.lower() != ".xlsx" or (args.overlay and args.overlay.suffix.lower() != ".png"):
            parser.error("Результат должен иметь расширение .xlsx, разметка — .png")
        if args.image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            parser.error("Поддерживаются JPG и PNG")
        image = cv2.imdecode(np.frombuffer(args.image.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            parser.error("Не удалось прочитать изображение")
        try:
            hints = json.loads(args.profile_hints.read_text("utf-8")) if args.profile_hints else None
            if args.profile_hints and hints is None:
                raise ValueError("Ожидается список областей")
            wells, profiles = extract_sheet(image, include_local_marks=args.include_local_marks, profile_hints=hints)
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        crops = [(args.profiles_dir / (p["id"] + ".png"), p["rect"]) for p in profiles] if args.profiles_dir else []
        seen = [args.image] + ([args.profile_hints] if args.profile_hints else [])
        for path in [args.result] + ([args.overlay] if args.overlay else []) + [path for path, _ in crops]:
            if any(path.resolve() == old.resolve() or (path.exists() and old.exists() and path.samefile(old)) for old in seen):
                parser.error(f"Один путь указан несколько раз: {path}")
            if path.exists() and (not args.overwrite or path.is_dir()):
                parser.error(f"Выберите новое имя выходного файла: {path}")
            if any(parent.exists() and not parent.is_dir() for parent in path.parents):
                parser.error(f"Не удалось создать каталог для {path}")
            seen.append(path)
        if any(path in other.parents for path in seen for other in seen):
            parser.error("Выходной файл не может одновременно быть каталогом")
        write_result(wells, args.result, profiles=profiles)
        if args.overlay:
            write_overlay(image, wells, args.overlay, profiles)
        for path, (x0, y0, x1, y1) in crops:
            _save_png(image[y0:y1, x0:x1], path)
        summary = {"profiles": profiles, "wells": len(wells), "numbers": [w["number"] for w in wells],
                   "contacts": [len(w["layers"]) for w in wells]}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
