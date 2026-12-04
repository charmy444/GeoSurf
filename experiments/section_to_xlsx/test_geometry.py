import unittest
from PIL import Image, ImageDraw
from geometry import layer_boundary_candidates

class GeometryCandidatesTests(unittest.TestCase):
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
