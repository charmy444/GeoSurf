"""Offline batch measurements for report-scoped PNGs and reviewed legend references."""

import argparse
import hashlib
from collections import Counter
import json
from pathlib import Path
import sys

import cv2 as cv
import numpy as np

from .prototype_ore import detect_ore_intervals
from .prototype_ore_labels import read_ore_labels
from .prototype_report_cache import detector_version, digest, geometry_signature, save_json, sheet_geometry
from .prototype_report_values import depth_at, qualify_wells, reconcile, sheet_scale
from .prototype_station import StationCalibration, station_m


def catalogue_by_file(data):
    if not isinstance(data.get("report_id"), str) or not data["report_id"].strip():
        raise ValueError("Укажите report_id для одной серии документов")
    entries = {}
    for entry in data["sheets"]:
        name = entry["file"]
        if Path(name).name != name or Path(name).suffix.lower() != ".png" or name in entries:
            raise ValueError(f"Недопустимое или повторное имя листа {name}")
        if entry["kind"] not in {"section", "legend", "other", "unverified"}:
            raise ValueError(f"Неизвестный тип листа {name}")
        entries[name] = entry
    return entries


def inventory(folder, data):
    if not folder.is_dir():
        raise ValueError(f"Каталог изображений не найден: {folder}")
    entries = catalogue_by_file(data)
    paths = {p.name: p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".png"}
    rows = []
    for name in sorted(entries.keys() | paths.keys()):
        entry = entries.get(name)
        sha = digest(paths[name]) if name in paths else None
        if entry is not None and sha == entry.get("sha256") and sha is not None:
            reviewed = dict(entry, status="verified" if entry["kind"] != "unverified" else "unverified")
            reviewed.pop("measurement", None)
            rows.append(reviewed)
        else:
            status = "missing" if sha is None else "changed" if entry else "new"
            rows.append(dict(file=name, sha256=sha, kind="unverified", status=status))
    return dict(report_id=data["report_id"], sheets=rows)


def linked_legend(section, rows):
    reference = section.get("legend")
    candidates = [s for s in rows if s["status"] == "verified" and s["kind"] == "legend"
                  and reference and s.get("appendix") == reference]
    return candidates[0] if len(candidates) == 1 else None


def calibrations(section, profiles, shape):
    result = {}
    counts = Counter(p["line"] for p in profiles)
    for row in section.get("stations", []):
        title = "Поисковая линия " + str(row["line"])
        if counts[title] != 1:
            continue
        p = next(p for p in profiles if p["line"] == title)
        rect = p["rect"]
        anchors = {key: row.get(key) for key in ("origin_px", "axis_end_px", "tick_a_px",
                                                 "tick_b_px", "tick_a_m", "tick_b_m", "ruler_kind")}
        cal = StationCalibration.from_anchors(**anchors)
        if cal is None:
            raise ValueError("Неполные опоры горизонтального масштаба")
        for key in ("origin_px", "axis_end_px", "tick_a_px", "tick_b_px"):
            x, y = anchors[key]
            if not (0 <= x < shape[1] and 0 <= y < shape[0]):
                raise ValueError("Опора за пределами исходного PNG")
        ox, oy = cal.origin_px
        if not (rect[0] <= ox < rect[2] and rect[1] <= oy < rect[3]) or p["id"] in result:
            raise ValueError("Опоры противоречат области профиля")
        result[p["id"]] = cal, row["origin_description"]
    return result


def enrich(image, data, section, legend):
    profiles, wells = data["profiles"], data["wells"]
    calibrations_by_id = calibrations(section, profiles, image.shape)
    grades = legend.get("grade_by_color", {}) if legend else {}
    supports_labels = legend and legend.get("inscription_format") == "depths_thickness_grade_product"
    groups = {p["id"]: [w for w in wells if w["profile_id"] == p["id"]] for p in profiles}
    shared_scale = sheet_scale(groups.values())
    for profile in profiles:
        key = profile["id"]
        group = groups[key]
        qualify_wells(group, shared_scale)
        cal, origin = calibrations_by_id.get(key, (None, None))
        left, top, right, bottom = profile["rect"]
        panel = image[top:bottom, left:right]
        for w in group:
            w["station_m"] = station_m(w["top"], cal)
            w["station_origin"] = origin
            a = (w["top"][0]-left, w["top"][1]-top)
            b = (w["bottom"][0]-left, w["bottom"][1]-top)
            w["ore_intervals"] = detect_ore_intervals(panel, a, b, grade_by_color=grades)
            for interval in w["ore_intervals"]:
                for which in ("top", "bottom"):
                    ykey = which + "_y_px"
                    interval[ykey] += top
                    interval[which + "_depth_m"] = depth_at(w, interval[ykey])
            w["ore_labels"] = read_ore_labels(image, profile["rect"], w) if supports_labels else []
            reconcile(w)
    return data


def attach_lithology(data, path, legend):
    if not path.exists() or not legend:
        return
    other = json.loads(path.read_text("utf-8"))
    if (other["file"] != data["file"] or other["image_sha256"] != data["image_sha256"]
            or other["legend_file"] != legend["file"] or other["legend_sha256"] != legend["sha256"]
            or other["geometry_sha256"] != data["geometry_sha256"]):
        raise ValueError("Данные литологии относятся к другому рисунку, геометрии или легенде")
    rows = {(r["profile_id"], tuple(r["top"]), r["roof_y"], r["y"]): r for r in other["layers"]}
    count = 0
    for w in data["wells"]:
        roof = w["top"][1]
        for layer in w["layers"]:
            row = rows[w["profile_id"], tuple(w["top"]), roof, layer["y"]]
            layer.update(lithology_candidate=row["lithology_candidate"], lithology_evidence=row["details"])
            roof = layer["y"]
            count += 1
    if len(other["layers"]) != count or len(rows) != count:
        raise ValueError("Список интервалов литологии не совпал с геометрией")
    data["lithology_matcher_sha256"] = other["matcher_sha256"]


def measure(folder, data, destination, cache=None, lithology=None, names=()):
    dirs = [Path(p).resolve() for p in (destination, cache, lithology) if p is not None]
    if len(set(dirs)) != len(dirs):
        raise ValueError("Разные каталоги нужны для результата, кеша и литологии")
    manifest = inventory(folder, data)
    sheets = manifest["sheets"]
    selected = set(names)
    missing = selected - {s["file"] for s in sheets if s["kind"] == "section" and s["status"] == "verified"}
    if missing:
        raise ValueError("Нет проверенного разреза для " + ", ".join(sorted(missing)))
    destination.mkdir(parents=True, exist_ok=False)
    version = detector_version()
    errors = 0
    for row in sheets:
        if row["kind"] != "section" or row["status"] != "verified" or (selected and row["file"] not in selected):
            continue
        source = folder / row["file"]
        target = destination / (source.name + ".json")
        legend = linked_legend(row, sheets)
        header = dict(report_id=manifest["report_id"], file=source.name, image_sha256=row["sha256"],
                      appendix=row.get("appendix"), legend=row.get("legend"),
                      legend_file=legend["file"] if legend else None, legend_sha256=legend["sha256"] if legend else None,
                      commodity=legend.get("commodity") if legend else None)
        try:
            raw = source.read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError("Исходный PNG изменился после проверки каталога")
            image = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
            if image is None:
                raise ValueError("Не удалось декодировать PNG")
            record = sheet_geometry(image, source, row["sha256"], cache, version)
            record["geometry_sha256"] = geometry_signature(record)
            enrich(image, record, row, legend)
            if lithology:
                attach_lithology(record, lithology / target.name, legend)
            output = {**record, **header, "status": "ok"}
            row["measurement"] = "ok"
        except (ValueError, KeyError, OSError, RuntimeError, cv.error) as error:
            output = dict(header, status="error", error=str(error), wells=[], profiles=[])
            row["measurement"] = "error"
            errors += 1
        save_json(target, output)
        print(f"{source.name} {output['status']} {len(output['wells'])}", flush=True, file=sys.stderr)
    save_json(destination / "inventory.json", manifest)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    index = sub.add_parser("inventory", help="Список PNG, SHA-256 и состояние проверки для одного отчёта")
    index.add_argument("folder", type=Path)
    index.add_argument("--catalog", type=Path)
    index.add_argument("--report-id")
    scan = sub.add_parser("measure", help="Измерить проверенные разрезы в новой выходной папке")
    scan.add_argument("folder", type=Path)
    scan.add_argument("catalog", type=Path)
    scan.add_argument("destination", type=Path)
    scan.add_argument("--cache", type=Path)
    scan.add_argument("--lithology", type=Path)
    scan.add_argument("--sheet", action="append", default=[])
    args = parser.parse_args()
    cv.setNumThreads(2)
    try:
        if args.catalog:
            data = json.loads(args.catalog.read_text("utf-8"))
        else:
            data = {"report_id":args.report_id,"sheets":[]}
        if args.command == "inventory":
            print(json.dumps(inventory(args.folder, data), ensure_ascii=False, indent=2))
        elif measure(args.folder, data, args.destination, args.cache, args.lithology, args.sheet):
            raise SystemExit(1)
    except (OSError, KeyError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
