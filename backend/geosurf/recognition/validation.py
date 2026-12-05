"""Domain validation over schema-valid SectionResult payloads."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

_ACCEPTED = {"recognized", "confirmed"}
_VALID_GRADES = {"below_0_01", "gte_0_01"}
_RANGE_TEXT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[-–—]\s*(\d+(?:[.,]\d+)?)")


@dataclass(frozen=True)
class Finding:
    """Addressable validation finding linking back to profile, entity, field, and raster evidence."""

    code: str
    severity: Literal["blocking", "info"]
    message: str
    profile_id: str
    entity_id: str
    field: str
    evidence: tuple[dict[str, Any], ...]


def _is_accepted(obs: dict[str, Any]) -> bool:
    return obs.get("status") in _ACCEPTED and obs.get("value") is not None


def _as_decimal(obs: dict[str, Any]) -> Decimal | None:
    if not _is_accepted(obs):
        return None
    try:
        dec = Decimal(str(obs["value"]))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return dec if dec.is_finite() else None


def _collect_evidence(axis_px: list[dict[str, Any]], *observations: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    items = tuple(ev for obs in observations for ev in obs.get("evidence", []))
    if not any(ev.get("points_px") for ev in items):
        items += ({"source": "geometry", "points_px": axis_px},)
    return items


def validate_result(result: dict[str, Any], tolerance_m: float = 0.35) -> list[Finding]:
    """Validate completeness, depth consistency, legend refs, and ore conflicts without mutating result."""
    tolerance = Decimal(str(tolerance_m))
    if not tolerance.is_finite() or tolerance < 0:
        raise ValueError("tolerance_m must be finite and nonnegative")

    classes = {item["lithology_class_id"]: item.get("legend_ref") for item in result.get("classes", [])}
    findings: list[Finding] = []
    for profile in result.get("profiles", []):
        profile_id = profile["profile_id"]
        for well in profile.get("wells", []):
            findings.extend(_validate_well(profile_id, well, classes, tolerance))
    return findings


def _validate_well(
    profile_id: str,
    well: dict[str, Any],
    classes: dict[str, str | None],
    tolerance: Decimal,
) -> list[Finding]:
    findings: list[Finding] = []
    well_id = well["well_id"]
    axis_px = well.get("axis_px", [])

    def flag(
        code: str,
        severity: Literal["blocking", "info"],
        message: str,
        entity_id: str,
        field: str,
        *observations: dict[str, Any],
    ) -> None:
        findings.append(
            Finding(
                code=code,
                severity=severity,
                message=message,
                profile_id=profile_id,
                entity_id=entity_id,
                field=field,
                evidence=_collect_evidence(axis_px, *observations),
            )
        )

    required_fields = {
        "number": "номер скважины",
        "mouth_elevation_m": "отметку устья",
        "total_depth_m": "глубину забоя",
        "bottom_elevation_m": "отметку забоя",
        "ore_presence": "наличие оруденения",
    }
    for field, label in required_fields.items():
        if not _is_accepted(well[field]):
            flag("value_needs_review", "blocking", f"Проверьте {label} скважины", well_id, field, well[field])

    for opt_field, label in (("station_m", "станцию"), ("plan_offset_m", "плановое смещение")):
        if not _is_accepted(well[opt_field]):
            flag("coordinate_missing", "info", f"Уточните {label} скважины", well_id, opt_field, well[opt_field])

    mouth = _as_decimal(well["mouth_elevation_m"])
    total_depth = _as_decimal(well["total_depth_m"])
    bottom = _as_decimal(well["bottom_elevation_m"])

    if total_depth is not None and total_depth <= 0:
        flag("depth_non_positive", "blocking", "Глубина скважины должна быть положительной", well_id, "total_depth_m", well["total_depth_m"])

    if mouth is not None and total_depth is not None and bottom is not None:
        if abs((mouth - total_depth) - bottom) > tolerance:
            flag(
                "depth_inconsistent",
                "blocking",
                "Устье, глубина забоя и отметка забоя не согласованы",
                well_id,
                "bottom_elevation_m",
                well["mouth_elevation_m"],
                well["total_depth_m"],
                well["bottom_elevation_m"],
            )

    gw_depth_obs = well["groundwater_depth_m"]
    gw_elev_obs = well["groundwater_elevation_m"]
    both_na = gw_depth_obs.get("status") == "not_applicable" and gw_elev_obs.get("status") == "not_applicable"
    if both_na:
        if not (gw_depth_obs.get("evidence") or gw_elev_obs.get("evidence")):
            flag(
                "groundwater_needs_review",
                "blocking",
                "Для отсутствующего УГВ требуется подтверждение на источнике",
                well_id,
                "groundwater_depth_m",
                gw_depth_obs,
                gw_elev_obs,
            )
    else:
        gw_depth = _as_decimal(gw_depth_obs)
        gw_elev = _as_decimal(gw_elev_obs)
        if gw_depth is None:
            flag("groundwater_needs_review", "blocking", "Проверьте глубину УГВ", well_id, "groundwater_depth_m", gw_depth_obs)
        if gw_elev is None:
            flag("groundwater_needs_review", "blocking", "Проверьте отметку УГВ", well_id, "groundwater_elevation_m", gw_elev_obs)
        if gw_depth is not None:
            if gw_depth < 0 or (total_depth is not None and gw_depth > total_depth + tolerance):
                flag(
                    "groundwater_out_of_range",
                    "blocking",
                    "Глубина УГВ выходит за пределы ствола скважины",
                    well_id,
                    "groundwater_depth_m",
                    gw_depth_obs,
                    well["total_depth_m"],
                )
            if mouth is not None and gw_elev is not None and abs((mouth - gw_depth) - gw_elev) > tolerance:
                flag(
                    "groundwater_inconsistent",
                    "blocking",
                    "Устье, глубина УГВ и отметка УГВ не согласованы",
                    well_id,
                    "groundwater_elevation_m",
                    well["mouth_elevation_m"],
                    gw_depth_obs,
                    gw_elev_obs,
                )

    layers = well.get("layers", [])
    if not layers:
        flag("layers_missing", "blocking", "У скважины отсутствуют слои литологии", well_id, "layers")
    else:
        prev_bottom: Decimal | None = None
        for layer in layers:
            layer_id = layer["layer_id"]
            l_bot = _as_decimal(layer["bottom_elevation_m"])
            if l_bot is None:
                flag(
                    "value_needs_review",
                    "blocking",
                    "Проверьте отметку подошвы слоя",
                    layer_id,
                    "bottom_elevation_m",
                    layer["bottom_elevation_m"],
                )
            else:
                if mouth is not None and l_bot > mouth + tolerance:
                    flag(
                        "layer_out_of_range",
                        "blocking",
                        "Подошва слоя выше устья скважины",
                        layer_id,
                        "bottom_elevation_m",
                        layer["bottom_elevation_m"],
                        well["mouth_elevation_m"],
                    )
                if bottom is not None and l_bot < bottom - tolerance:
                    flag(
                        "layer_out_of_range",
                        "blocking",
                        "Подошва слоя ниже забоя скважины",
                        layer_id,
                        "bottom_elevation_m",
                        layer["bottom_elevation_m"],
                        well["bottom_elevation_m"],
                    )
                if prev_bottom is not None and l_bot > prev_bottom + tolerance:
                    flag(
                        "layer_order_invalid",
                        "blocking",
                        "Нарушен порядок глубин слоёв (отметки должны убывать сверху вниз)",
                        layer_id,
                        "bottom_elevation_m",
                        layer["bottom_elevation_m"],
                    )
                prev_bottom = l_bot

            cls_obs = layer["lithology_class_id"]
            if not _is_accepted(cls_obs):
                flag("legend_unmatched", "blocking", "Литологический класс не подтверждён", layer_id, "lithology_class_id", cls_obs)
            else:
                cls_id = str(cls_obs["value"])
                if cls_id not in classes or not classes[cls_id]:
                    flag(
                        "legend_unmatched",
                        "blocking",
                        f"Класс {cls_id} не привязан к каталогу легенды",
                        layer_id,
                        "lithology_class_id",
                        cls_obs,
                    )

    ore_presence_obs = well["ore_presence"]
    ore_intervals = well.get("ore_intervals", [])
    if _is_accepted(ore_presence_obs):
        presence_val = ore_presence_obs["value"]
        if presence_val == "none" and ore_intervals:
            flag(
                "ore_presence_conflict",
                "blocking",
                "Указано отсутствие руды при наличии интервалов оруднения",
                well_id,
                "ore_presence",
                ore_presence_obs,
            )
        elif presence_val == "present" and not ore_intervals:
            flag(
                "ore_presence_conflict",
                "blocking",
                "Указано наличие руды, но интервалы отсутствуют",
                well_id,
                "ore_presence",
                ore_presence_obs,
            )

    for interval in ore_intervals:
        interval_id = interval["interval_id"]
        grade_obs = interval["grade"]
        grade_val = grade_obs.get("value") if _is_accepted(grade_obs) else None
        if grade_val not in _VALID_GRADES:
            flag("ore_grade_needs_review", "blocking", "Проверьте категорию оруднения", interval_id, "grade", grade_obs)
        elif grade_obs.get("status") == "recognized":
            has_legend_ref = any(ev.get("legend_ref") for ev in grade_obs.get("evidence", []))
            if not has_legend_ref:
                flag(
                    "ore_grade_missing_legend",
                    "blocking",
                    "Категория оруднения не подтверждена ссылкой на легенду",
                    interval_id,
                    "grade",
                    grade_obs,
                )

        top_obs = interval["top_depth_m"]
        bot_obs = interval["bottom_depth_m"]
        top_d = _as_decimal(top_obs)
        bot_d = _as_decimal(bot_obs)

        if top_d is None:
            flag("value_needs_review", "blocking", "Проверьте верхнюю границу рудного интервала", interval_id, "top_depth_m", top_obs)
        if bot_d is None:
            flag("value_needs_review", "blocking", "Проверьте нижнюю границу рудного интервала", interval_id, "bottom_depth_m", bot_obs)

        if top_d is not None and bot_d is not None:
            if top_d < 0 or bot_d <= top_d or (total_depth is not None and bot_d > total_depth + tolerance):
                flag(
                    "ore_interval_out_of_range",
                    "blocking",
                    "Границы рудного интервала некорректны относительно глубины скважины",
                    interval_id,
                    "bottom_depth_m",
                    top_obs,
                    bot_obs,
                    well["total_depth_m"],
                )

            thick_obs = interval["thickness_m"]
            thick_d = _as_decimal(thick_obs)
            if thick_d is None:
                flag("thickness_missing", "info", "Уточните мощность рудного интервала", interval_id, "thickness_m", thick_obs)
            elif abs((bot_d - top_d) - thick_d) > tolerance:
                flag(
                    "ore_thickness_inconsistent",
                    "blocking",
                    "Мощность интервала не соответствует разности глубин",
                    interval_id,
                    "thickness_m",
                    top_obs,
                    bot_obs,
                    thick_obs,
                )

        # Check conflict between ore grade class and printed reported_grade_percent (e.g. 7350: 0.008 vs gte_0_01)
        rep_obs = interval["reported_grade_percent"]
        rep_pct = _as_decimal(rep_obs)
        if grade_val in _VALID_GRADES and rep_pct is not None:
            cutoff = Decimal("0.01")
            conflict = (grade_val == "gte_0_01" and rep_pct < cutoff) or (grade_val == "below_0_01" and rep_pct >= cutoff)
            if conflict:
                flag(
                    "ore_grade_label_conflict",
                    "blocking",
                    f"Категория {grade_val} противоречит подписанному содержанию {rep_pct}%",
                    interval_id,
                    "grade",
                    grade_obs,
                    rep_obs,
                )

        # Check conflict between OCR label range and geometric depth endpoints (e.g. 7321)
        if top_d is not None and bot_d is not None:
            for obs, field_name in ((top_obs, "top_depth_m"), (bot_obs, "bottom_depth_m")):
                for ev in obs.get("evidence", []):
                    raw_txt = ev.get("raw_text") or ""
                    match = _RANGE_TEXT_RE.search(raw_txt)
                    if match is None:
                        continue
                    try:
                        lbl_top = Decimal(match.group(1).replace(",", "."))
                        lbl_bot = Decimal(match.group(2).replace(",", "."))
                    except InvalidOperation:
                        continue
                    if abs(lbl_top - top_d) > tolerance or abs(lbl_bot - bot_d) > tolerance:
                        flag(
                            "ore_label_geometry_conflict",
                            "blocking",
                            f"Подпись интервала ({lbl_top}–{lbl_bot} м) расходится с геометрией ({top_d}–{bot_d} м)",
                            interval_id,
                            field_name,
                            top_obs,
                            bot_obs,
                        )
                        break

    return findings
