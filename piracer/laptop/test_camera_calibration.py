"""Run: python piracer/laptop/test_camera_calibration.py"""
import math
import unittest

from camera_calibration import CENTRE_ROW, LENS_HEIGHT, LENS_TO_BUMPER, distance, fit


class CalibrationTest(unittest.TestCase):
    def test_known_camera_is_recovered(self):
        tilt, scale = math.radians(5), 600.0
        marks = [(m, CENTRE_ROW + scale * (math.atan2(LENS_HEIGHT, m + LENS_TO_BUMPER) - tilt))
                 for m in (50, 100, 200, 400)]
        found_tilt, found_scale = fit(marks)
        self.assertAlmostEqual(found_tilt, tilt)
        self.assertAlmostEqual(found_scale, scale)
        for mark, row in marks:
            self.assertAlmostEqual(distance(row, found_tilt, found_scale), mark)

    def test_horizon_has_no_distance(self):
        self.assertEqual(distance(0, math.radians(5), 600.0), math.inf)

    def test_floor_picture_2026_12_27(self):
        # Tape measure reading 1000 at the bumper, so mark = 1000 - reading.
        marks = [(50, 944), (100, 828), (150, 749), (200, 695), (300, 627), (400, 585)]
        tilt, scale = fit(marks)
        for mark, row in marks:
            self.assertLess(abs(distance(row, tilt, scale) - mark), 10)


if __name__ == "__main__":
    unittest.main()
