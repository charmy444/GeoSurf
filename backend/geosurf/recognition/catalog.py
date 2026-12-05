"""Starter 30-class geological lithology and ore legend catalog for GeoSurf."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from PIL import Image, ImageDraw

from ..contracts import OreGrade
from .legend import LegendCatalog

PatternMode = Literal[
    "solid",
    "horiz_single",
    "vert_single",
    "diag_pos",
    "diag_neg",
    "cross",
    "dots",
    "horiz_double",
]


@dataclass(frozen=True)
class LithologyCatalogSpec:
    """Definition of one starter lithology class and its deterministic swatch pattern."""

    lithology_class_id: str
    label: str
    legend_ref: str
    bg_rgb: tuple[int, int, int]
    fg_rgb: tuple[int, int, int]
    pattern_mode: PatternMode
    step: int = 10


@dataclass(frozen=True)
class OreCatalogSpec:
    """Definition of one ore symbol in the starter legend catalog."""

    grade: OreGrade
    legend_ref: str
    bg_rgb: tuple[int, int, int]
    fg_rgb: tuple[int, int, int]
    pattern_mode: PatternMode
    step: int = 10


# Six well-separated palette families paired across distinct hatch geometries yield 30 unambiguous classes.
_PALETTES: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((245, 220, 150), (140, 85, 25)),   # 0: warm sand / ochre
    ((180, 225, 210), (30, 95, 75)),    # 1: teal silt / marl
    ((175, 195, 235), (35, 55, 120)),   # 2: slate blue / basalt
    ((235, 185, 195), (125, 35, 60)),   # 3: rose / granite
    ((215, 200, 235), (85, 45, 130)),   # 4: violet / tuff
    ((220, 220, 215), (55, 55, 55)),    # 5: neutral ash / limestone
)

_LITHOLOGY_ITEMS: tuple[tuple[str, str, int, PatternMode, int], ...] = (
    # 10 core classes from Разрез_1 taxonomy
    ("lc_basalt", "Базальты крупнопористые, пузыристые, шлаковидные", 2, "cross", 12),
    ("lc_sand_varied", "Пески разнозернистые слабосвязанные", 0, "dots", 10),
    ("lc_sand_silty", "Пески разнозернистые, с прослоями алевритистых", 0, "horiz_single", 10),
    ("lc_silt", "Алевриты", 1, "horiz_single", 10),
    ("lc_silt_organic", "Алевриты с фрагментами растительной органики", 1, "dots", 10),
    ("lc_granite_weathering", "Кора выветривания гранитов", 3, "diag_pos", 10),
    ("lc_diorite_weathering", "Кора выветривания диоритов", 4, "diag_neg", 10),
    ("lc_granite", "Граниты", 3, "cross", 12),
    ("lc_granite_biotite", "Граниты средне-, реже мелкозернистые роговообманково-биотитовые", 3, "dots", 10),
    ("lc_granodiorite", "Гранодиориты", 4, "cross", 12),
    # 20 additional standard Russian cross-section classes
    ("lc_soil", "Почвенно-растительный слой", 5, "dots", 10),
    ("lc_loam", "Суглинки покровные", 0, "diag_pos", 10),
    ("lc_sandy_loam", "Супеси лессовидные", 0, "diag_neg", 10),
    ("lc_clay", "Глины плотные пластичные", 2, "horiz_single", 10),
    ("lc_clay_silty", "Глины алевритистые", 2, "dots", 10),
    ("lc_gravel", "Гравийно-галечные отложения", 5, "cross", 12),
    ("lc_pebble", "Галечники с песчаным заполнителем", 0, "cross", 12),
    ("lc_sandstone", "Песчаники разнозернистые", 0, "vert_single", 10),
    ("lc_siltstone", "Алевролиты слоистые", 1, "vert_single", 10),
    ("lc_mudstone", "Аргиллиты", 5, "horiz_single", 10),
    ("lc_marl", "Мергели", 1, "diag_pos", 10),
    ("lc_limestone", "Известняки", 5, "vert_single", 10),
    ("lc_dolomite", "Доломиты", 5, "diag_pos", 10),
    ("lc_tuff", "Туфы и туффиты", 4, "dots", 10),
    ("lc_andesite", "Андезиты", 2, "diag_neg", 10),
    ("lc_rhyolite", "Риолиты", 3, "diag_neg", 10),
    ("lc_diorite", "Диориты", 4, "vert_single", 10),
    ("lc_gneiss", "Гнейсы", 4, "horiz_double", 9),
    ("lc_schist", "Кристаллические сланцы", 1, "diag_neg", 10),
    ("lc_quartzite", "Кварциты", 5, "diag_neg", 10),
)

STARTER_LITHOLOGY_SPECS: tuple[LithologyCatalogSpec, ...] = tuple(
    LithologyCatalogSpec(
        lithology_class_id=cid,
        label=label,
        legend_ref=f"catalog:{cid}",
        bg_rgb=_PALETTES[pal_idx][0],
        fg_rgb=_PALETTES[pal_idx][1],
        pattern_mode=mode,
        step=step,
    )
    for cid, label, pal_idx, mode, step in _LITHOLOGY_ITEMS
)

STARTER_ORE_SPECS: tuple[OreCatalogSpec, ...] = (
    OreCatalogSpec(
        grade="gte_0_01",
        legend_ref="catalog:ore_gte_0_01",
        bg_rgb=(248, 145, 145),
        fg_rgb=(180, 15, 30),
        pattern_mode="diag_pos",
        step=9,
    ),
    OreCatalogSpec(
        grade="below_0_01",
        legend_ref="catalog:ore_below_0_01",
        bg_rgb=(252, 215, 165),
        fg_rgb=(195, 105, 20),
        pattern_mode="diag_neg",
        step=9,
    ),
)


def render_pattern_swatch(
    bg: tuple[int, int, int],
    fg: tuple[int, int, int],
    *,
    mode: PatternMode,
    step: int = 10,
    size: tuple[int, int] = (72, 72),
    offset: tuple[int, int] = (0, 0),
) -> Image.Image:
    """Render a deterministic geological pattern swatch with optional pixel phase offset."""
    w, h = size
    ox, oy = offset
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)

    if mode == "solid":
        return img
    if mode == "horiz_single":
        for y in range((oy % step), h, step):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
    elif mode == "vert_single":
        for x in range((ox % step), w, step):
            draw.line([(x, 0), (x, h)], fill=fg, width=2)
    elif mode == "horiz_double":
        period = step * 2
        for y in range((oy % period), h, period):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
            if y + 3 < h:
                draw.line([(0, y + 3), (w, y + 3)], fill=fg, width=2)
    elif mode == "diag_pos":
        shift = (ox - oy) % step
        for x in range(-h + shift, w + h, step):
            draw.line([(x, 0), (x + h, h)], fill=fg, width=2)
    elif mode == "diag_neg":
        shift = (ox + oy) % step
        for x in range(-h + shift, w + h, step):
            draw.line([(x, h), (x + h, 0)], fill=fg, width=2)
    elif mode == "cross":
        for y in range((oy % step), h, step):
            draw.line([(0, y), (w, y)], fill=fg, width=2)
        for x in range((ox % step), w, step):
            draw.line([(x, 0), (x, h)], fill=fg, width=2)
    elif mode == "dots":
        for y in range((oy % step), h, step):
            for x in range((ox % step), w, step):
                draw.ellipse([(x - 2, y - 2), (x + 2, y + 2)], fill=fg)
    return img


def build_starter_catalog() -> tuple[LegendCatalog, dict[str, Any], dict[str, Image.Image]]:
    """Build the 30-class baseline LegendCatalog, its manifest, and phase-shifted positive test crops."""
    manifest: dict[str, Any] = {
        "version": 1,
        "entries": [
            {
                "lithology_class_id": spec.lithology_class_id,
                "label": spec.label,
                "legend_ref": spec.legend_ref,
            }
            for spec in STARTER_LITHOLOGY_SPECS
        ],
        "ore_symbols": [
            {
                "legend_ref": spec.legend_ref,
                "grade": spec.grade,
            }
            for spec in STARTER_ORE_SPECS
        ],
    }

    legend_samples: dict[str, Image.Image] = {}
    positive_samples: dict[str, Image.Image] = {}
    for spec in STARTER_LITHOLOGY_SPECS:
        legend_samples[spec.legend_ref] = render_pattern_swatch(
            spec.bg_rgb,
            spec.fg_rgb,
            mode=spec.pattern_mode,
            step=spec.step,
            offset=(0, 0),
        )
        positive_samples[spec.lithology_class_id] = render_pattern_swatch(
            spec.bg_rgb,
            spec.fg_rgb,
            mode=spec.pattern_mode,
            step=spec.step,
            offset=(3, 2),
        )

    for spec in STARTER_ORE_SPECS:
        legend_samples[spec.legend_ref] = render_pattern_swatch(
            spec.bg_rgb,
            spec.fg_rgb,
            mode=spec.pattern_mode,
            step=spec.step,
            offset=(0, 0),
        )

    catalog = LegendCatalog.from_manifest(manifest, legend_samples)
    return catalog, manifest, positive_samples
