import unittest

from review_warnings import build_review_report


class ReviewWarningsTests(unittest.TestCase):
    def test_freeform_notes_preserved_even_without_flags(self):
        result = {'wells': [{'number': '1', 'notes': 'Возможен пропуск слоя.',
                            'layers': [{'description': 'Глины', 'needs_review': False,
                                        'bottom_elevation_m': 10, 'notes': 'Подробность.'}],
                            'ore_intervals': [{'notes': 'Необычный контур.',
                                               'top_depth_m': 1, 'bottom_depth_m': 2, 'category': 'gte_0_01'}]}]}
        observations = build_review_report(result)['observations']
        self.assertEqual([x['message'] for x in observations],
                         ['Возможен пропуск слоя.', 'Подробность.', 'Необычный контур.'])
        self.assertEqual([x['scope'] for x in observations], ['well', 'layer', 'ore_interval'])

    def test_crossed_target_indices_are_unresolved(self):
        result = {'wells': [{'number': '1', 'layers': [{}], 'ore_intervals': []}], 'warnings': [
            {'scope': 'layer', 'well_index': 1, 'well_number': '1', 'layer_index': 1,
             'interval_index': 1, 'message': 'Проверить.'}]}
        self.assertEqual(build_review_report(result)['warnings'][0]['target_status'], 'unresolved')

    def test_extracts_model_warning_and_global_notes(self):
        result = {'notes': 'Контакты приблизительны.', 'wells': [
            {'number': '8501', 'layers': [], 'ore_intervals': []}],
            'warnings': [{'scope': 'well', 'well_index': 1, 'well_number': '8501',
                          'layer_index': None, 'field': 'mouth_elevation_m',
                          'type': 'unreadable', 'message': 'Нечитаемая отметка.'}]}
        report = build_review_report(result)
        self.assertEqual(report['model_summary'], 'Контакты приблизительны.')
        warning = report['warnings'][0]
        self.assertEqual((warning['source'], warning['scope'], warning['well_number']), ('model', 'well', '8501'))
        self.assertEqual(warning['target_status'], 'matched')

    def test_fallback_from_flags_and_null_without_model_warnings(self):
        result = {'notes': 'Возможны пропуски.', 'wells': [{'number': '8501', 'mouth_elevation_m': None,
                   'notes': 'Подпись неясна.', 'layers': [{'description': 'Пески',
                   'bottom_elevation_m': None, 'needs_review': True, 'boundary_needs_review': True,
                   'notes': 'Граница и знак неясны.'}], 'ore_intervals': []}]}
        report = build_review_report(result)
        warnings = report['warnings']
        self.assertTrue(any(w['field'] == 'mouth_elevation_m' and w['well_number'] == '8501' for w in warnings))
        self.assertTrue(any(w['field'] == 'description' and w['layer_index'] == 1 for w in warnings))
        self.assertTrue(any(w['field'] == 'bottom_elevation_m' and w['layer_index'] == 1 for w in warnings))
        self.assertTrue(all(w['source'] == 'python' for w in warnings))
        self.assertTrue(report['notices'])

    def test_invalid_model_target_does_not_attach_to_another_well(self):
        result = {'wells': [{'number': '8501', 'layers': [], 'ore_intervals': []}],
                  'warnings': [{'scope': 'layer', 'well_index': 1, 'well_number': '9999',
                                'layer_index': 1, 'field': 'description', 'type': 'other', 'message': 'Проверить.'}]}
        warning = build_review_report(result)['warnings'][0]
        self.assertEqual(warning['target_status'], 'unresolved')
        self.assertEqual(warning['well_number'], '9999')

    def test_malformed_warning_is_recorded_without_losing_raw_response(self):
        report = build_review_report({'wells': [], 'warnings': ['Проверить легенду']})
        self.assertTrue(report['notices'])
        self.assertEqual(report['warnings'][0]['message'], 'Проверить легенду')
        self.assertEqual(report['warnings'][0]['target_status'], 'unresolved')


if __name__ == '__main__':
    unittest.main()
