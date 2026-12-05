import unittest

from PIL import Image, ImageDraw

from contacts import contact_candidates


class ContactCandidatesTest(unittest.TestCase):
    def test_sloping_contact_near_inclined_well(self):
        image = Image.new("RGB", (480, 320), "white")
        draw = ImageDraw.Draw(image)
        draw.line((220, 40, 200, 300), fill="black", width=2)
        # A continuous pale contact crosses the shaft near y=120.
        draw.line((162, 102, 248, 132), fill=(185, 185, 185), width=2)
        # A short hatch stroke does not span the scan window.
        draw.line((188, 180, 193, 180), fill="black")
        contacts = contact_candidates(
            image, x=220, x_bottom=200, y_collar=40, y_bottom=300,
            collar_elevation_m=1200, total_depth_m=130,
        )
        self.assertTrue(any(
            abs(candidate.elevation_m - 1160) <= 1 and not candidate.horizon_like
            for candidate in contacts
        ))
        self.assertFalse(any(abs(candidate.y_pixel - 180) <= 3 for candidate in contacts))

    def test_page_spanning_guide_is_labelled_for_review(self):
        image = Image.new("RGB", (480, 320), "white")
        ImageDraw.Draw(image).line((14, 150, 450, 150), fill=(155, 155, 155), width=2)
        contacts = contact_candidates(
            image, x=220, y_collar=40, y_bottom=300,
            collar_elevation_m=1200, total_depth_m=130,
        )
        self.assertTrue(any(
            abs(candidate.y_pixel - 150) <= 2 and candidate.horizon_like
            for candidate in contacts
        ))
