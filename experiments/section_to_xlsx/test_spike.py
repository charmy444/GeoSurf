import unittest
from spike import find_label, build_rows

class PipelineTests(unittest.TestCase):
    def test_selects_only_upper_label(self):
        words = [{'text':'7322','left':500,'top':1200,'width':50,'height':20}, {'text':'7322','left':300,'top':200,'width':50,'height':20}]
        self.assertEqual(find_label('7322', words, 2000)['left'], 300)
        self.assertIsNone(find_label('7323', words, 2000))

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

if __name__ == '__main__': unittest.main()
