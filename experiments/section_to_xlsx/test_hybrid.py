import unittest

from hybrid import reconcile, water_labels


class ReadingTests(unittest.TestCase):
    def test_water_ocr_joins_split_label_and_ignores_neighboring_well(self):
        words = [
            {'text': '1', 'x': 287.5, 'y': 373, 'width': 7, 'height': 18},
            {'text': '4.0', 'x': 310, 'y': 376, 'width': 32, 'height': 24},
            {'text': '11.0', 'x': 40, 'y': 370, 'width': 47, 'height': 24},
        ]
        self.assertEqual(water_labels(words, lambda _: 250, 780), {14.0})

    def test_conflicts_keep_both_readings_in_review(self):
        ocr = {'number': '8532', 'mouth_elevation_m': 1220.2, 'groundwater_depth_m': 0.0,
               'total_depth_m': 58.4}
        vision = dict(ocr, mouth_elevation_m=1220.9)
        row = reconcile(1, ocr, vision)
        self.assertEqual(row['number'], '8532')
        self.assertIsNone(row['mouth_elevation_m'])
        self.assertIsNone(row['groundwater_elevation_m'])
        self.assertEqual(row['field_evidence']['mouth_elevation_m']['ocr'], 1220.2)
        self.assertEqual(row['field_evidence']['mouth_elevation_m']['vision'], 1220.9)

    def test_water_at_surface_is_a_valid_reading(self):
        both = {'number': '8532', 'mouth_elevation_m': 1220.9, 'groundwater_depth_m': 0.0,
                'total_depth_m': 58.4}
        row = reconcile(1, both, both)
        self.assertEqual(row['groundwater_elevation_m'], 1220.9)

    def test_one_source_and_impossible_water_stay_out_of_main_values(self):
        ocr = {'number': None, 'mouth_elevation_m': 100, 'groundwater_depth_m': 61, 'total_depth_m': 60}
        vision = dict(ocr, number='102')
        row = reconcile(1, ocr, vision)
        self.assertIsNone(row['number'])
        self.assertIsNone(row['groundwater_elevation_m'])
        self.assertEqual(row['field_evidence']['number']['status'], 'Один источник')
        self.assertEqual(row['field_evidence']['groundwater_depth_m']['status'], 'Глубже забоя')

    def test_conflicting_shallow_foot_prevents_export_of_water(self):
        ocr = {'number': '102', 'mouth_elevation_m': 100, 'groundwater_depth_m': 30, 'total_depth_m': 20}
        vision = dict(ocr, total_depth_m=40)
        self.assertIsNone(reconcile(1, ocr, vision)['groundwater_elevation_m'])
