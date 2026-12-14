"""Headless plot checks. Run with python -m unittest discover -s tests."""

import os
import unittest

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from desktop.waveform import Waveform


class WaveformTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if QApplication.instance() is None:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.plot = Waveform()
        self.plot.resize(420, 180)
        self.addCleanup(self.plot.close)

    def test_pause_resume_and_reboot(self):
        w = self.plot
        w.append_sample(5, 90, 450, 1, 524288)
        w.set_paused(True)
        before = w.grab().toImage()
        for i in range(6200):
            w.append_sample(5 + i / 100, 270, 630, 2, 1572864)
        self.assertEqual(before, w.grab().toImage())
        self.assertLessEqual(len(w._samples), 6002)
        w.set_paused(False)
        self.assertNotEqual(before, w.grab().toImage())
        w.append_sample(0, 1, 1, 0, 123)
        self.assertEqual(len(w._samples), 1)
        w.clear()
        self.assertFalse(w._samples)

    def test_channels_and_windows(self):
        w = self.plot
        for i in range(6001):
            w.append_sample(i / 100, i % 360, -i, -16.67, i * 100, i % 17 != 0)
        w._cursor = QPointF(210, 80)
        for channel in ("angle", "position", "raw", "rpm"):
            w.set_channel(channel)
            for seconds in (2, 5, 10, 30, 60):
                w.set_window(seconds)
                self.assertFalse(w.grab().isNull())

    def test_do_not_draw_a_ramp_across_discontinuities(self):
        w = self.plot
        w.set_window(2)
        for delay, bad, start, end, expect_ramp in [
            (0.10, False, 110, 250, True),
            (0.10, False, 359, 1, False),
            (0.10, True, 110, 250, False),
            (0.20, False, 110, 250, True),
            (0.40, False, 110, 250, False),
        ]:
            w.clear()
            w.append_sample(0, start, start, 0, 0)
            if bad:
                w.append_sample(0.05, 180, 180, 0, 0, False)
            w.append_sample(delay, end, end, 0, 0)
            image = w.grab().toImage()
            # Only a connecting ramp would cross the middle of the angle axis.
            colors = [image.pixelColor(x, image.height() * 4 // 9)
                      for x in range(image.width() // 2, image.width())]
            self.assertEqual(any(c.green() - c.red() > 75 for c in colors), expect_ramp)

    def test_uncertain_turns_hide_only_position(self):
        w = self.plot
        for channel in ("position", "angle", "raw", "rpm"):
            w.clear()
            w.set_channel(channel)
            w.append_sample(0.2, 90, float("nan"), 33, 524288, False)
            invalid = w.grab().toImage()
            w.append_sample(0.2, 90, float("nan"), 33, 524288, True)
            self.assertEqual(invalid == w.grab().toImage(), channel == "position")
