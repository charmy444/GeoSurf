import unittest
from PIL import Image, ImageDraw
from geometry import layer_boundary_candidates, well_axis_candidates

class GeometryCandidatesTests(unittest.TestCase):
    def test_find_tilted_and_vertical_axes_without_text(self):
        image=Image.new('RGB',(480,320),'white')
        draw=ImageDraw.Draw(image)
        draw.line((0,0,479,0,479,319,0,319,0,0),fill='black',width=3)
        draw.line((100,55,100,218),fill='black',width=2)
        draw.line((250,72,244,234),fill='black',width=2)
        draw.line((60,180,405,180),fill='black')
        result=well_axis_candidates(image)
        self.assertEqual(len(result),2)
        for axis,x in zip(result,[100,250]):
            self.assertLessEqual(abs(axis.x_start-x),3)

    def test_detects_lines_and_flags_page_spanning_horizon(self):
        image=Image.new('RGB',(300,200),'white')
        draw=ImageDraw.Draw(image)
        draw.line((55,60,145,60),fill='black')
        draw.line((0,100,299,100),fill='black')
        result=layer_boundary_candidates(image,x=150,y_collar=20,y_bottom=180,collar_elevation_m=200,total_depth_m=80)
        by_y={c.y_pixel:c for c in result}
        self.assertIn(60,by_y)
        self.assertEqual(by_y[60].elevation_m,180)
        self.assertFalse(by_y[60].horizon_like)
        self.assertTrue(by_y[100].horizon_like)

    def test_rejects_bad_calibration(self):
        image=Image.new('RGB',(300,200),'white')
        with self.assertRaises(ValueError):
            layer_boundary_candidates(image,x=150,y_collar=150,y_bottom=40,collar_elevation_m=200,total_depth_m=80)

if __name__=='__main__': unittest.main()
