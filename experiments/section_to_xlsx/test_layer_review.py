import unittest
from polza_crops import normalize_layer_reviews


class LayerReviewTests(unittest.TestCase):
    def test_literal_model_label_with_uncertain_boundary_is_preserved(self):
        label = 'Базальты: 1-массивные; 2-пористые; 3-крупнопористые'
        rows = [{'layers': [{'description': label, 'needs_review': False,
                             'boundary_needs_review': True}]}]
        normalize_layer_reviews(rows)
        self.assertEqual(rows[0]['layers'][0]['description'], label)
        self.assertIn('границы', rows[0]['layers'][0]['notes'])

    def test_candidate_marked_for_review(self):
        rows = [{'layers': [{'description': 'Диориты', 'needs_review': True}]}]
        normalize_layer_reviews(rows)
        self.assertEqual(rows[0]['layers'][0]['description'], 'Диориты. Необходима ручная проверка')

    def test_confirmed_name_is_not_marked(self):
        rows = [{'layers': [{'description': 'Базальты', 'needs_review': False}]}]
        normalize_layer_reviews(rows)
        self.assertEqual(rows[0]['layers'][0]['description'], 'Базальты')

    def test_absent_name_does_not_invent_a_rock(self):
        rows = [{'layers': [{'description': None, 'needs_review': True}]}]
        normalize_layer_reviews(rows)
        self.assertEqual(rows[0]['layers'][0]['description'], 'Порода не определена. Необходима ручная проверка')

    def test_review_flag_not_provided_is_conservatively_marked(self):
        rows = [{'layers': [{'description': 'Граниты'}]}]
        normalize_layer_reviews(rows)
        self.assertEqual(rows[0]['layers'][0]['description'], 'Граниты. Необходима ручная проверка')

    def test_disputed_layer_retains_explicit_candidate(self):
        rows = [{'layers': [{'description': 'Диориты', 'bottom_elevation_m': 1055, 'needs_review': True, 'disputed': True}]}]
        normalize_layer_reviews(rows)
        self.assertFalse(rows[0]['layers'][0]['disputed'])
        self.assertIn('Необходима ручная проверка', rows[0]['layers'][0]['description'])
        self.assertIsNone(rows[0]['layers'][0]['bottom_elevation_m'])
        self.assertIn('1055', rows[0]['layers'][0]['notes'])

if __name__ == '__main__':
    unittest.main()
