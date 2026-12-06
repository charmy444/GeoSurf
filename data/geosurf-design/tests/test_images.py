import io
import unittest

from PIL import Image

from geosurf_project.jobs import PROCESSING_PIXELS, decode_image


class LargeScanTests(unittest.TestCase):
    def test_large_png_and_rotated_jpeg_are_prepared_for_recognition(self):
        source_size = (7000, 5000)
        with Image.new("RGB", source_size, "#8593a1") as source:
            for image_format in ("PNG", "JPEG"):
                with self.subTest(format=image_format):
                    payload = io.BytesIO()
                    options = {}
                    aspect = source.width / source.height
                    if image_format == "JPEG":
                        exif = Image.Exif()
                        exif[274] = 6
                        options["exif"] = exif
                        aspect = 1 / aspect
                    source.save(payload, format=image_format, **options)
                    with decode_image(payload.getvalue()) as prepared:
                        self.assertLessEqual(prepared.width * prepared.height, PROCESSING_PIXELS)
                        self.assertAlmostEqual(prepared.width / prepared.height, aspect, places=3)
                        self.assertEqual(prepared.mode, "RGB")
