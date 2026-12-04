"""Offline geometry experiment. Run with python -m geosurf.geometry.prototype_cli --help."""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .prototype import detect_axes, detect_contacts, labelled_datums
from .prototype_workbook import compare_result, write_result


def extract(image):
    from .prototype_ocr import read_labels

    axes = detect_axes(image)
    datums = labelled_datums(image, axes)
    wells = []
    for top, bottom in axes:
        labels = read_labels(image, top, bottom)
        collar = labels["collar_elevation"]
        span = labels["drilled_depth"]
        layers = []
        for x, y in detect_contacts(image, top, bottom):
            if any(abs(y - datum) <= 2 for datum in datums):
                continue
            depth = span * (y - top[1]) / (bottom[1] - top[1]) if span is not None else None
            elevation = collar - depth if depth is not None and collar is not None else None
            layers.append(dict(x=x, y=y, depth=depth, elevation=elevation))
        wells.append(dict(**labels, top=top, bottom=bottom, layers=layers))
    return wells


def write_overlay(image, wells, path):
    canvas = image.copy()
    for well in wells:
        cv2.line(canvas, well["top"], well["bottom"], (170, 72, 10), 2, cv2.LINE_AA)
        for i, layer in enumerate(well["layers"], 1):
            x, y = layer["x"], layer["y"]
            cv2.circle(canvas, (x, y), 6, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(canvas, (x, y), 5, (134, 30, 165), -1, cv2.LINE_AA)
            cv2.putText(canvas, str(i), (x-29, y+5), cv2.FONT_HERSHEY_SIMPLEX, 0.44,
                        (134, 30, 165), 1, cv2.LINE_AA)
    ok, encoded = cv2.imencode(".png", canvas)
    if not ok:
        raise ValueError("Не удалось создать PNG с разметкой")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded.tobytes())


def main():
    parser = argparse.ArgumentParser(description="Скважины и подошвы на разрезе с линейной шкалой глубины.")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("extract", help="Измерить JPG/PNG и записать XLSX")
    scan.add_argument("image", type=Path)
    scan.add_argument("result", type=Path)
    scan.add_argument("--overlay", type=Path, help="PNG с точками, нумерация сверху вниз по каждой скважине")
    compare = commands.add_parser("compare", help="Сверить сохранённую книгу с отдельным эталоном")
    for key in ("result", "reference", "report"):
        compare.add_argument(key, type=Path)
    for command in (scan, compare):
        command.add_argument("--overwrite", action="store_true", help="Заменить существующие выходные файлы")
    args = parser.parse_args()
    outputs = [args.report] if args.command == "compare" else [args.result, args.overlay]
    for output in outputs:
        if output is not None and output.exists() and not args.overwrite:
            parser.error(f"Выходной файл уже существует: {output}. Выберите другое имя или укажите --overwrite.")
    if args.command == "compare":
        summary = compare_result(args.result, args.reference, args.report)
    else:
        if args.result.suffix.lower() != ".xlsx" or (args.overlay and args.overlay.suffix.lower() != ".png"):
            parser.error("Результат должен иметь расширение .xlsx, разметка — .png")
        files = [args.image, args.result] + ([args.overlay] if args.overlay else [])
        for i, file in enumerate(files):
            for other in files[:i]:
                if file.resolve() == other.resolve() or (file.exists() and other.exists() and file.samefile(other)):
                    parser.error("Исходник, книга и разметка должны иметь разные пути")
        if args.image.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            parser.error("Поддерживаются JPG и PNG")
        image = cv2.imdecode(np.frombuffer(args.image.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            parser.error("Не удалось прочитать изображение")
        wells = extract(image)
        write_result(wells, args.result)
        if args.overlay:
            write_overlay(image, wells, args.overlay)
        summary = {"wells": len(wells), "numbers": [w["number"] for w in wells],
                   "contacts": [len(w["layers"]) for w in wells]}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
