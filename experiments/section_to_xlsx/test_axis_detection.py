import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from axis_detection import detect_axes
from geometry import WellAxis


class AxisDetectionTests(unittest.TestCase):
    def test_scans_lower_profile_and_reports_blank_side(self):
        image = Image.new('RGB', (400, 400), 'white')
        draw = ImageDraw.Draw(image)
        for top in (45, 205):
            for y in range(top, top + 90, 4):
                draw.line((30, y, 250, y), fill=(120, 120, 120), width=1)
            draw.line((100, top, 100, top + 70), fill='black', width=2)
            draw.line((105, top, 105, top + 70), fill='#0098bc', width=2)
        draw.line((330, 45, 330, 280), fill='black', width=2)

        scan = detect_axes(image)

        self.assertTrue(any(abs(a.x_start - 100) < 4 and a.y_start < 130 for a in scan.candidates))
        self.assertTrue(any(abs(a.x_start - 100) < 4 and a.y_start > 180 for a in scan.candidates))
        self.assertTrue(all(abs(a.x_start - 330) >= 4 for a in scan.candidates))
        self.assertTrue(any(abs(a.x_start - 330) < 4 for a in scan.review))

    def test_recovers_one_axis_from_overlapping_proposals(self):
        image = Image.new('RGB', (400, 400), (200, 200, 200))
        ImageDraw.Draw(image).line((103, 45, 103, 130), fill='#0098bc', width=4)
        with (
            patch('axis_detection._profile_bands', return_value=[(20, 180)]),
            patch('axis_detection.well_axis_candidates', side_effect=[
                [WellAxis(100, 50, 100, 135, 0.9)],
                [WellAxis(102, 30, 102, 115, 0.85)],
            ]),
        ):
            scan = detect_axes(image)
        self.assertEqual(len(scan.candidates), 1)
        self.assertEqual(scan.candidates[0].origin, 'whole_page')

    def test_empty_image_returns_no_axes(self):
        image = Image.new('RGB', (200, 180), 'white')
        scan = detect_axes(image)
        self.assertEqual(scan.candidates, [])
        self.assertEqual(scan.review, [])
