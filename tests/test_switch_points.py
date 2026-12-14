"""Check TMC2209 register conversion against fixed examples at 12 MHz."""
import unittest

from desktop.hybrid import TSTEP_MAX, peak_rpm, switch_points, threshold_for


class TransitionTest(unittest.TestCase):
    def test_reference_points_include_hysteresis(self):
        for request, raw, up, down in (
            (150, 101, 150.10, 139.23),
            (200, 76, 200.18, 185.03),
            (32.06, 469, 32.06, 29.98),
        ):
            with self.subTest(rpm=request):
                self.assertEqual(threshold_for(200, request), raw)
                points = switch_points(200, raw)
                self.assertAlmostEqual(points.up, up, places=2)
                self.assertAlmostEqual(points.down, down, places=2)
                self.assertEqual(threshold_for(400, request / 2), raw)

    def test_invalid_inputs_and_register_limits(self):
        for rpm in (None, True, '150', float("nan"), float("inf"), -1, 0, .01, 3001):
            with self.subTest(rpm=rpm), self.assertRaises(ValueError):
                threshold_for(200, rpm)
        for raw in (-1, 0, 1, 2, TSTEP_MAX + 1):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                switch_points(200, raw)

    def test_short_move_is_limited_by_ramp(self):
        move = dict(rpm100=24000, pulses=160, accel=15)
        self.assertAlmostEqual(peak_rpm(3200, move), 6.69375)
        for changes in (dict(pulses=0), dict(accel=0), dict(pulses=51200, accel=120)):
            with self.subTest(changes=changes):
                self.assertEqual(peak_rpm(3200, move | changes), 240)
