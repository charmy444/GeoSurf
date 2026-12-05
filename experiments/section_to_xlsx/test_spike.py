import unittest
from spike import find_label, build_rows

class PipelineTests(unittest.TestCase):
    def test_selects_only_upper_label(self):
        words = [{'text':'7322','left':500,'top':1200,'width':50,'height':20}, {'text':'7322','left':300,'top':200,'width':50,'height':20}]
        self.assertEqual(find_label('7322', words, 2000)['left'], 300)
        self.assertIsNone(find_label('7323', words, 2000))

    def test_one_character_ocr_fallback_excludes_other_known_wells(self):
        words = [{'text':'1322','left':500,'top':200,'width':50,'height':20}, {'text':'7321','left':300,'top':200,'width':50,'height':20}]
        self.assertEqual(find_label('7322', words, 2000, {'7321','7322'})['left'],500)
        self.assertIsNone(find_label('7322', words, 2000, {'7321','7322','1322'}))

    def test_conflicts_do_not_silently_change_values(self):
        global_well={'number':'1','mouth_elevation_m':100.0,'groundwater_depth_m':10.0,'total_depth_m':50.0}
        local_well={'number':'1','mouth_elevation_m':100.0,'groundwater_depth_m':12.0,'total_depth_m':50.0}
        row=build_rows([global_well], {'1':local_well}, {'1':'1 100.0 12.0 50.0'})[0]
        self.assertIsNone(row['groundwater_elevation_m'])
        self.assertIn('groundwater_depth_m',row['conflicts'])
        self.assertEqual(row['mouth_elevation_m'], 100.0)

    def test_unverified_no_calculated_elevation(self):
        well={'number':'1','mouth_elevation_m':100.0,'groundwater_depth_m':10.0,'total_depth_m':50.0}
        row=build_rows([well], {}, {})[0]
        self.assertIsNone(row['groundwater_elevation_m'])
        self.assertTrue(row['review'])


class ExportFormatTests(unittest.TestCase):
    def test_missing_legend_label_keeps_valid_interval_with_review_heading(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '1', 'ore_intervals': [
            {'category': None, 'legend_label': None, 'top_depth_m': 5, 'bottom_depth_m': 7}]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export([row], out, Path('section.jpg'), mark_unknown=True)
            sheet = load_workbook(out).active
            self.assertEqual(sheet['F1'].value, 'Урановый интервал — необходима ручная проверка')
            self.assertEqual((sheet['F2'].value, sheet['G2'].value), (5, 7))

    def test_selected_ore_interval_is_not_repeated_in_legend_columns(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        label = 'Рудное тело по легенде'
        rows = [{'number': '8500', 'ore_intervals': [
            {'category': 'gte_0_01', 'percent': .01, 'legend_label': label, 'top_depth_m': 19.65, 'bottom_depth_m': 42.55},
            {'category': 'gte_0_01', 'percent': .02, 'legend_label': label, 'top_depth_m': 50, 'bottom_depth_m': 51},
            {'category': 'below_0_01', 'percent': .008, 'legend_label': 'Другая категория', 'top_depth_m': 55, 'bottom_depth_m': 56},
        ]}]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export(rows, out, Path('section.jpg'), include_unconfirmed_ore=True, include_all_ore_sheet=True, require_ore_percent=True)
            book = load_workbook(out)
            sheet = book.active
            self.assertEqual([sheet.cell(2, c).value for c in range(4, 10)], [19.65, 42.55, 50, 51, 55, 56])
            self.assertEqual(sheet.max_column, 9)
            self.assertEqual(book['Все интервалы'].max_row, 4)

    def test_unknown_values_marked_but_unused_layer_cells_are_blank(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        rows = [{'number': '1', 'mouth_elevation_m': None, 'groundwater_elevation_m': None,
                 'layers': [{'bottom_elevation_m': None, 'description': None}]},
                {'number': '2', 'mouth_elevation_m': 100, 'groundwater_elevation_m': 90,
                 'layers': [{'bottom_elevation_m': 80, 'description': 'Глины'},
                            {'bottom_elevation_m': 70, 'description': 'Пески'}]}]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export(rows, out, Path('section.jpg'), mark_unknown=True)
            sheet = load_workbook(out).active
            marker = 'Необходима ручная проверка'
            self.assertEqual([sheet.cell(2, c).value for c in range(2, 6)], [marker] * 4)
            self.assertIsNone(sheet.cell(2, 6).value)
            self.assertIsNone(sheet.cell(2, 7).value)

    def test_invalid_or_out_of_well_intervals_do_not_create_legend_columns(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '1', 'total_depth_m': 10, 'ore_intervals': [
            {'legend_label': 'Перепутанные границы', 'top_depth_m': 9, 'bottom_depth_m': 4},
            {'legend_label': 'За забоем', 'top_depth_m': 9, 'bottom_depth_m': 11},
            {'legend_label': 'Неизвестная подошва', 'top_depth_m': 5, 'bottom_depth_m': None},
        ]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export([row], out, Path('section.jpg'), include_all_ore_sheet=True)
            book = load_workbook(out)
            self.assertEqual(book.active.max_column, 5)
            self.assertEqual(book['Все интервалы'].max_row, 4)

    def test_legend_groups_create_dynamic_pairs_and_keep_multiple_intervals(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        label = 'Рудное тело: метропроцент менее 0,075 м%'
        rows = [
            {'number': '1', 'ore_intervals': [
                {'legend_label': label, 'top_depth_m': 1, 'bottom_depth_m': 2},
                {'legend_label': label, 'top_depth_m': 4, 'bottom_depth_m': 5},
                {'legend_label': 'Ореол менее 0,01%', 'top_depth_m': 6, 'bottom_depth_m': 7},
            ]},
            {'number': '2', 'ore_intervals': [
                {'legend_label': label, 'top_depth_m': 8, 'bottom_depth_m': 9},
            ]},
        ]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export(rows, out, Path('section.jpg'), include_unconfirmed_ore=True)
            sheet = load_workbook(out).active
            self.assertEqual([sheet.cell(1, c).value for c in (6, 8, 10)],
                             [label, label + ' — интервал 2', 'Ореол менее 0,01%'])
            self.assertEqual([sheet.cell(2, c).value for c in range(6, 12)], [1, 2, 4, 5, 6, 7])
            self.assertEqual([sheet.cell(3, c).value for c in range(6, 12)], [8, 9, None, None, None, None])

    def test_require_percent_prevents_red_contour_from_proving_threshold(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '7996', 'ore_intervals': [
            {'category': 'gte_0_01', 'top_depth_m': 52.35, 'bottom_depth_m': 57.05,
             'percent': None, 'notes': 'красный контур, порог 0.005%'}]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export([row], out, Path('section.jpg'), include_unconfirmed_ore=True,
                   include_all_ore_sheet=True, require_ore_percent=True)
            book = load_workbook(out, data_only=True)
            self.assertIsNone(book['Sheet1']['D2'].value)
            self.assertEqual(book['Все интервалы']['C2'].value, 52.35)

    def test_all_intervals_and_unknowns_are_saved_in_result(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '7577', 'mouth_elevation_m': 100, 'layers': [], 'ore_intervals': [
            {'category': 'gte_0_01', 'top_depth_m': 8.55, 'bottom_depth_m': 8.75, 'percent': .01},
            {'category': 'gte_0_01', 'top_depth_m': 11.85, 'bottom_depth_m': 11.95, 'percent': .013},
            {'category': None, 'top_depth_m': 20, 'bottom_depth_m': None, 'notes': 'неясная граница'},
        ]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'result.xlsx'
            export([row], out, Path('section.jpg'), include_unconfirmed_ore=True, include_all_ore_sheet=True)
            book = load_workbook(out, data_only=True)
            intervals = list(book['Все интервалы'].values)
            self.assertEqual(len(intervals), 4)
            self.assertEqual(intervals[1][2:4], (8.55, 8.75))
            self.assertEqual(intervals[2][2:4], (11.85, 11.95))
            self.assertEqual(intervals[3][2:4], (20, None))
            self.assertIn('неясная граница', str(intervals[3]))

    def test_columns_and_rows_follow_actual_layer_counts(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        rows = [
            {'number': '1', 'layers': [{'bottom_elevation_m': 99-i, 'description': 'Порода'} for i in range(20)],
             'ore_intervals': [{'category': 'gte_0_01', 'top_depth_m': 4, 'bottom_depth_m': 6, 'confirmed': True}]},
            {'number': '2', 'layers': [{'bottom_elevation_m': 92, 'description': 'Глина'}],
             'ore_intervals': [{'category': None, 'top_depth_m': None, 'bottom_depth_m': 6}]},
            {'number': '3', 'layers': None},
        ]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'result.xlsx'
            export(rows, path, Path('section.jpg'))
            sheet = load_workbook(path).active
            self.assertEqual((sheet.max_row, sheet.max_column), (4, 45))
            self.assertEqual(sheet.cell(1, 42).value, 'Абсолютная отметка подошвы слоя 20')
            self.assertEqual(sheet.cell(1, 43).value, 'Описание слоя 20')
            self.assertEqual((sheet['AR2'].value, sheet['AS2'].value), (4, 6))
            self.assertIsNone(sheet['AR3'].value)
            review = load_workbook(path.with_name('result_проверка.xlsx')).active
            self.assertTrue(any(row[1] == 'Оруденение' and row[3] == 'Неизвестная категория или границы: проверить'
                                for row in review.iter_rows(values_only=True)))

    def test_ore_depth_pair_matches_template_and_keeps_both_categories(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '12', 'mouth_elevation_m': 100, 'total_depth_m': 50,
               'ore_intervals': [
                   {'category': 'gte_0_01', 'top_depth_m': 34, 'bottom_depth_m': 36, 'confirmed': True},
                   {'category': 'below_0_01', 'top_depth_m': 4, 'bottom_depth_m': 5},
                   {'category': 'gte_0_01', 'top_depth_m': 14, 'bottom_depth_m': 16, 'confirmed': True},
                   {'category': 'gte_0_01', 'top_depth_m': 9, 'bottom_depth_m': 11, 'disputed': True},
               ]}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'result.xlsx'
            export([row], output, Path('section.jpg'))
            sheet = load_workbook(output, data_only=True).active
            self.assertIn('D1:E1', sheet.merged_cells)
            self.assertEqual((sheet['D2'].value, sheet['E2'].value), (14, 16))
            audit = load_workbook(output.with_name('result_проверка.xlsx'), data_only=True)
            self.assertEqual(list(audit['Оруденение'].values)[1][1:5], ('below_0_01', 4, 5, 96))
            self.assertEqual(len(list(audit['Оруденение'].values)), 5)

    def test_exact_template_columns_and_layer_values(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export, output_headers
        row={'number':'12','mouth_elevation_m':100.0,'groundwater_elevation_m':90.0,
             'groundwater_depth_m':10.0,'total_depth_m':40.0,'conflicts':[],'ocr':'', 'local':None,
             'layers':[{'bottom_elevation_m':82.5,'description':'Пески'}, {'bottom_elevation_m':None,'description':None}]}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'result.xlsx'
            export([row],out,Path('section.jpg'))
            book=load_workbook(out,data_only=True)
            self.assertEqual(book.sheetnames,['Sheet1'])
            cells=list(book.active.values)
            self.assertEqual(list(cells[0]), output_headers(2))
            self.assertEqual(cells[1][:7],(12,100,90,82.5,'Пески',None,None))
            self.assertTrue((Path(d)/'result_проверка.xlsx').exists())

    def test_model_ore_candidate_can_be_exported_as_draft(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row = {'number': '12', 'mouth_elevation_m': 100, 'layers': [],
               'ore_intervals': [{'category': 'gte_0_01', 'top_depth_m': 10,
                                  'bottom_depth_m': 12, 'confirmed': False}]}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'result.xlsx'
            export([row], path, Path('section.jpg'), include_unconfirmed_ore=True)
            sheet = load_workbook(path, data_only=True).active
            self.assertEqual((sheet.cell(2, 4).value, sheet.cell(2, 5).value), (10, 12))
            audit = load_workbook(Path(d) / 'result_проверка.xlsx', data_only=True)
            self.assertEqual(audit['Оруденение'].cell(2, 8).value, 'Проверить')

    def test_geometry_candidates_only_go_to_review(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row={'number':'12','mouth_elevation_m':100,'groundwater_elevation_m':90,'conflicts':[], 'ocr':'', 'local':None,
             'geometry_candidates':[{'y_pixel':55,'elevation_m':85.1,'strength':0.8,'horizon_like':True}]}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'result.xlsx'; export([row],out,Path('section.jpg'))
            self.assertIsNone(load_workbook(out,data_only=True).active.cell(2,4).value)
            values=list(load_workbook(Path(d)/'result_проверка.xlsx',data_only=True).active.values)
            self.assertTrue(any(r[1]=='Кандидат границы' and '85.1' in str(r[2]) for r in values))

    def test_disputed_layer_values_stay_out_of_result(self):
        import tempfile
        from pathlib import Path
        from openpyxl import load_workbook
        from spike import export
        row={'number':'12','mouth_elevation_m':100,'groundwater_elevation_m':90,'conflicts':[], 'ocr':'', 'local':None,
             'layers':[{'bottom_elevation_m':85,'description':'Пески','disputed':True}]}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'result.xlsx'; export([row],out,Path('section.jpg'))
            self.assertIsNone(load_workbook(out,data_only=True).active.cell(2,4).value)
            self.assertIsNone(load_workbook(out,data_only=True).active.cell(2,5).value)
            audit=load_workbook(Path(d)/'result_проверка.xlsx',data_only=True)
            self.assertIn('Пески', str(list(audit.active.values)))

if __name__ == '__main__': unittest.main()
