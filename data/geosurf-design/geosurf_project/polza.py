"""Adapt the experimental role/0 workbook flow to the standalone GeoSurf site."""

import os
from pathlib import Path

from ._section_to_xlsx.polza_crops import RecognitionError, run
from .section import _class_field, _field, _label, _number, build_section
from .vision import _tesseract


WORKBOOKS = {"main": "result.xlsx", "review": "result_проверка.xlsx"}
MODEL_EVIDENCE = {
    "source": "model", "points_px": [],
    "note": "Предварительное значение распознавания. Координаты наблюдения не переданы.",
}


def configured():
    return os.environ.get("GEOSURF_POLZA_ENABLED") == "1" and bool(os.environ.get("POLZA_API_KEY", "").strip())


def output_dir(job_dir, attempt):
    return job_dir / f"polza-{attempt}"


def _depth(value):
    number = _number(value)
    return number if number is not None and number >= 0 else None


def _model(value):
    return _field(value, MODEL_EVIDENCE)


def _rock(description):
    if not isinstance(description, str):
        return None
    name = description.split(". Необходима ручная проверка", 1)[0].strip()
    return name if name and name != "Порода не определена" else None


def _well(row, index, classes):
    mouth = _number(row.get("mouth_elevation_m"))
    water_depth = _depth(row.get("groundwater_depth_m"))
    depth = _depth(row.get("total_depth_m"))
    bottom = round(mouth - depth, 6) if mouth is not None and depth is not None else None
    layers = []
    last = mouth
    for li, layer in enumerate(row["layers"], 1):
        elevation = _number(layer.get("bottom_elevation_m"))
        if elevation is not None and ((last is not None and elevation >= last) or (bottom is not None and elevation < bottom)):
            elevation = None
        layers.append({
            "layer_id": f"ly_{index}_{li}", "bottom_elevation_m": _model(elevation),
            "lithology_class_id": _class_field(_rock(layer.get("description")), "polza", "candidate", MODEL_EVIDENCE, classes),
        })
        if elevation is not None:
            last = elevation
    intervals = []
    for oi, interval in enumerate(row["ore_intervals"], 1):
        top, base = _depth(interval.get("top_depth_m")), _depth(interval.get("bottom_depth_m"))
        if base is not None and ((top is not None and base <= top) or (depth is not None and base > depth)):
            base = None
        category, percent = interval.get("category"), _depth(interval.get("percent"))
        intervals.append({
            "interval_id": f"in_{index}_{oi}",
            "grade": _model(category if category in ("below_0_01", "gte_0_01") else None),
            "top_depth_m": _model(top), "bottom_depth_m": _model(base),
            "thickness_m": _model(round(base - top, 6) if top is not None and base is not None else None),
            "reported_grade_percent": _model(percent if percent is not None and percent <= 100 else None),
        })
    return {
        "well_id": f"wl_{index}", "number": _model(_label(row.get("number"))),
        "mouth_elevation_m": _model(mouth), "groundwater_depth_m": _model(water_depth),
        "groundwater_elevation_m": _model(round(mouth - water_depth, 3) if mouth is not None and water_depth is not None else None),
        "total_depth_m": _model(depth), "bottom_elevation_m": _model(bottom),
        "station_m": _field(None), "plan_offset_m": _field(None), "axis_px": [], "layers": layers,
        "ore_presence": _model("present" if intervals else None), "ore_intervals": intervals,
    }


def adapt(filename, size, rows, report):
    draft = build_section(filename, *size, {})
    classes = {}
    wells = [_well(row, index, classes) for index, row in enumerate(rows, 1)]
    draft["profiles"][0]["wells"] = wells
    draft["classes"] = list(classes.values())
    if report is None:
        return draft, None
    review = {key: report[key] for key in ("schema_version", "notices")}
    review["model_summary"] = _label(report["model_summary"])
    review["unparsed_count"] = len(report["unparsed_warnings"])
    for group in ("warnings", "observations"):
        entries = []
        for index, entry in enumerate(report[group], 1):
            target = {}
            if entry.get("target_status") != "unresolved" and (well_index := entry["well_index"]):
                well = wells[well_index - 1]
                target = {"well_id": well["well_id"], "well_number": well["number"]["value"], "well_index": well_index}
                if layer_index := entry["layer_index"]:
                    target.update(layer_index=layer_index, layer_id=well["layers"][layer_index - 1]["layer_id"])
                if interval_index := entry["interval_index"]:
                    target.update(interval_index=interval_index, interval_id=well["ore_intervals"][interval_index - 1]["interval_id"])
            entries.append({
                "id": f"{group}-{index}", "source": entry["source"], "message": entry["message"],
                "target": target, "target_status": entry.get("target_status", "matched"),
                "type": entry.get("type") if isinstance(entry.get("type"), str) else None,
                "field": entry.get("field") if isinstance(entry.get("field"), str) else None,
            })
        review[group] = entries
    return draft, review


def recognize(directory, card, size, before_request):
    if not configured():
        raise RecognitionError("polza_unavailable", "Распознавание не настроено на сервере.")
    default_legends = Path(__file__).resolve().parents[3] / "outputs" / "legend_catalog"
    legend_dir = Path(os.environ.get("GEOSURF_POLZA_LEGEND_DIR") or default_legends)
    tesseract, ocr_env = _tesseract()
    legend = directory / "legend.png"
    rows, report = run(
        directory / "scan.png", output_dir(directory, card["attempt"]),
        legend=legend if legend.is_file() else None, legend_dir=legend_dir,
        key=os.environ["POLZA_API_KEY"].strip(), tesseract=tesseract or "tesseract",
        ocr_env=ocr_env, before_request=before_request,
    )
    return adapt(card["name"], size, rows, report)
