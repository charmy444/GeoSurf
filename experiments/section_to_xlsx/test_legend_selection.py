import unittest
from polza_crops import extract_legend_numbers


class LegendSelectionTests(unittest.TestCase):
    def test_selects_legend_not_section_number(self):
        text = 'Приложение 14\nУсловные обозначения см. прил. 13\nМасштаб 1:1000'
        self.assertEqual(extract_legend_numbers(text), {13})

    def test_reads_actual_english_ocr(self):
        self.assertEqual(extract_legend_numbers('YcnoBHBle O603HaLeHHA CM. pus. 23'), {23})

    def test_rejects_bare_appendix_number(self):
        self.assertEqual(extract_legend_numbers('Приложение 14\nМасштаб 1:1000'), set())

    def test_conflicting_references_remain_ambiguous(self):
        text = 'Условные обозначения см. прил. 13\nУсловные обозначения см. прил. 23'
        self.assertEqual(extract_legend_numbers(text), {13, 23})

    def test_reference_continued_on_next_line(self):
        self.assertEqual(extract_legend_numbers('Условные обозначения см.\nприл. 23'), {23})

    def test_multiple_numbers_in_same_reference_remain_ambiguous(self):
        self.assertEqual(extract_legend_numbers('Условные обозначения см. прил. 13 или 23'), {13, 23})


if __name__ == '__main__':
    unittest.main()
