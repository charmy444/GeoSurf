"""Cross-check well measurements within one panel and reconcile printed ore intervals."""

from statistics import median


def _consensus(values, tolerance):
    """Median of a majority of at least two mutually nearby readings."""
    if len(values) < 2:
        return None
    groups = [[x for x in values if abs(x-v) <= tolerance(v)] for v in values]
    group = max(groups, key=len)
    if len(group) < 2 or 2 * len(group) <= len(values):
        return None
    return median(group)


def consensus_scale(wells):
    slopes = [w["drilled_depth"]/(w["bottom"][1]-w["top"][1]) for w in wells if w["drilled_depth"]]
    return _consensus(slopes, lambda v: .05*v)


def sheet_scale(groups):
    # Two distinct panels must independently support the same scale before it
    # can corroborate an otherwise ambiguous panel on this sheet.
    anchors = [s for group in groups if (s := consensus_scale(group)) is not None]
    return _consensus(anchors, lambda v: .05*v)


def qualify_wells(wells, shared_scale=None):
    """Keep verbatim OCR values, rejecting depths or elevations inconsistent with neighbours."""
    slopes = []
    for w in wells:
        w["issues"] = []
        w["raw_drilled_depth"] = w["drilled_depth"]
        w["raw_collar_elevation"] = w["collar_elevation"]
        if w["drilled_depth"]:
            slopes.append(w["drilled_depth"] / (w["bottom"][1]-w["top"][1]))
    scale = _consensus(slopes, lambda v: .05*v)
    if scale is None and shared_scale is not None and sum(abs(v/shared_scale-1) <= .05 for v in slopes) >= 2:
        scale = shared_scale
    elevations = [w["collar_elevation"] + w["top"][1]*scale for w in wells
                  if w["collar_elevation"] is not None] if scale is not None else []
    datum = _consensus(elevations, lambda _: 5)
    for w in wells:
        height = w["bottom"][1]-w["top"][1]
        depth = w["drilled_depth"]
        if depth is None:
            w["issues"].append("Не прочитана глубина забоя")
        elif scale is not None and abs(depth/height-scale) > .08*scale:
            w["issues"].append("Глубина забоя противоречит вертикальному масштабу соседних скважин")
            w["drilled_depth"] = None
        elif scale is None and len(slopes) >= 2:
            w["issues"].append("Подписи глубин дают несовместимые вертикальные масштабы")
            w["drilled_depth"] = None
        elif scale is None:
            w["issues"].append("Вертикальный масштаб не подтверждён соседними скважинами")
        collar = w["collar_elevation"]
        if collar is None:
            w["issues"].append("Не прочитана отметка устья")
        elif datum is not None and abs(collar + scale*w["top"][1] - datum) > 10:
            w["issues"].append("Отметка устья противоречит отметкам на этом профиле")
            w["collar_elevation"] = None
        if w["number"] is None:
            w["issues"].append("Не прочитан номер скважины")
        for layer in w["layers"]:
            layer["depth"] = depth_at(w, layer["y"])
            layer["elevation"] = (w["collar_elevation"]-layer["depth"]
                                  if w["collar_elevation"] is not None and layer["depth"] is not None else None)


def depth_at(well, y):
    if well["drilled_depth"] is None:
        return None
    return well["drilled_depth"] * (y-well["top"][1]) / (well["bottom"][1]-well["top"][1])


def reconcile(well):
    """Only join mutually unique, nearby geometry/inscription pairs that pass source checks."""
    intervals = well["ore_intervals"]
    labels = well["ore_labels"]
    if well["drilled_depth"] is None:
        return
    tolerance = max(.5, 2 * well["drilled_depth"]/(well["bottom"][1]-well["top"][1]))
    matches = []
    for slot, candidate in enumerate(intervals):
        for index, label in enumerate(labels):
            if (label["thickness_consistent"] and 0 <= label["top_depth_m"] < label["bottom_depth_m"]
                    <= well["drilled_depth"] and 0 <= label["grade_percent"] <= 100
                    and max(abs(candidate[key]-label[key]) for key in ("top_depth_m", "bottom_depth_m")) <= tolerance):
                matches.append((slot, index))
    for slot, candidate in enumerate(intervals):
        hits = [j for i, j in matches if i == slot]
        if len(hits) != 1 or sum(j == hits[0] for _, j in matches) != 1:
            continue
        index = hits[0]
        percent = labels[index]["grade_percent"]
        if candidate["grade"] and ((percent >= .01) != (candidate["grade"] == "gte_0_01")):
            well["issues"].append("Содержание по подписи и категория по цвету расходятся")
            continue
        candidate.update(label_index=index, reported_grade_percent=percent)
