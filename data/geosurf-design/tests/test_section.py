import unittest
from pathlib import Path

from geosurf_project.section import build_section, export_workbook, read_workbook


class OrePresenceTests(unittest.TestCase):
    def test_source_rows_and_export_distinguish_absent_ore_from_unknown_data(self):
        source = Path(__file__).resolve().parents[1] / "example-assets" / "razrez-1.xlsx"
        rows = read_workbook(source.read_bytes())
        draft = build_section(source.name, 100, 100, {}, rows)
        wells = {
            well["number"]["value"]: well
            for profile in draft["profiles"]
            for well in profile["wells"]
        }
        self.assertEqual(wells["7320"]["ore_presence"]["value"], "none")
        self.assertEqual(wells["7321"]["ore_presence"]["value"], "present")
        wells["7320"]["ore_presence"] = {"value": None, "status": "unknown", "evidence": []}

        exported = {row["number"]: row for row in read_workbook(export_workbook(draft))}
        self.assertFalse(exported["7320"]["ore_absent"])
        self.assertTrue(exported["7351"]["ore_absent"])
        input_top = next(row["ore_top"] for row in rows if row["number"] == "7321")
        self.assertEqual(exported["7321"]["ore_top"], input_top)
