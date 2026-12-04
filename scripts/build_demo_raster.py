"""Rebuild the synthetic PNG from the agreed section-result fixture."""

import json
from pathlib import Path

from PIL import Image, ImageDraw

CONTRACTS = Path(__file__).resolve().parents[1] / "docs" / "contracts"


def points(values):
    return [(value["x"], value["y"]) for value in values]


def build():
    section = json.loads((CONTRACTS / "demo-result.json").read_text(encoding="utf-8"))
    source = section["source"]
    canvas = Image.new("RGB", (source["width_px"], source["height_px"]), "#f8f6ee")
    draw = ImageDraw.Draw(canvas)
    draw.text((22, 646), "GeoSurf - synthetic fixture", fill="#38495a")

    for index, profile in enumerate(section["profiles"], start=1):
        bounds = profile["rect_px"]
        x, y = bounds["x"], bounds["y"]
        draw.rectangle((x, y, x + bounds["width"] - 1, y + bounds["height"] - 1), outline="#c1c6c5")
        draw.text((x + 12, y + 10), f"PROFILE {index}", fill="#38495a")

        for contour in profile["contours"]:
            draw.line(points(contour["points_px"]), fill="#696c51", width=2)

        for well in profile["wells"]:
            axis = points(well["axis_px"])
            collar, bottom = axis[0], axis[-1]
            draw.line(axis, fill="#23394d", width=2)
            draw.text((collar[0] - 25, collar[1] - 39), well["number"]["value"], fill="#23394d")
            collar_text = f'{well["mouth_elevation_m"]["value"]:.1f}'.replace(".", ",")
            draw.text((collar[0] - 18, collar[1] - 16), collar_text, fill="#23394d")
            draw.line((bottom[0] - 5, bottom[1], bottom[0] + 5, bottom[1]), fill="#23394d", width=2)
            for layer in well["layers"]:
                for evidence in layer["bottom_elevation_m"]["evidence"]:
                    for x_point, y_point in points(evidence["points_px"]):
                        draw.line((x_point - 6, y_point, x_point + 6, y_point), fill="#786542", width=2)
            for interval in well["ore_intervals"]:
                top = points(interval["top_depth_m"]["evidence"][0]["points_px"])[0]
                end = points(interval["bottom_depth_m"]["evidence"][0]["points_px"])[0]
                color = "#aa573e" if interval["grade"]["value"] == "gte_0_01" else "#e2a261"
                draw.rectangle((top[0] + 2, top[1], end[0] + 10, end[1]), fill=color)

        water = [
            points(well["groundwater_depth_m"]["evidence"][0]["points_px"])[0]
            for well in profile["wells"]
        ]
        if len(water) > 1:
            draw.line(water, fill="#2c8294", width=2)
        for x_point, y_point in water:
            draw.ellipse((x_point - 3, y_point - 3, x_point + 3, y_point + 3), fill="#2c8294")

    canvas.save(CONTRACTS / source["filename"])


if __name__ == "__main__":
    build()
