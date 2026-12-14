import csv
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from desktop.app import Console, STYLE
from desktop.model import DEFAULTS, decode, frame


class ConsoleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        self.ui = w = Console()
        self.addCleanup(w.close)
        w.port.setCurrentIndex(w.port.findData("DEMO"))
        self.assertEqual(w.port.currentData(), "DEMO")
        w.connect_btn.click()
        self.assertFalse(w.start_btn.isEnabled())
        self.assertEqual(w.panel.config(), DEFAULTS)
        w.apply_btn.click()
        self.assertTrue(w.start_btn.isEnabled())

    def test_motion_and_safety(self):
        w = self.ui
        w.panel.pulses.setValue(160)
        w.panel.speed.setValue(6)
        w.start_btn.click()
        self.assertFalse(w.panel.isEnabled())
        self.assertTrue(w.stop_btn.isEnabled())
        w._packet(w.link.demo.sample(w.link.demo.start + 2))
        self.assertEqual(w.last.emitted, 160)
        self.assertAlmostEqual(w.last.position, 18, places=3)
        self.assertIn("+18.00°", w.panel.travel.text())
        self.assertTrue(w.panel.isEnabled())
        w._packet(w.last._replace(valid=0))
        self.assertFalse(w.start_btn.isEnabled())
        w._packet(w.last._replace(valid=1, tracking=0))
        self.assertFalse(w.start_btn.isEnabled())
        w.zero_btn.click()
        self.assertTrue(w.start_btn.isEnabled())
        w.panel.controls["run_ma"].setValue(450)
        self.assertFalse(w.start_btn.isEnabled())
        w.apply_btn.click()
        w.panel.mode.setCurrentIndex(1)
        w.start_btn.click()
        self.assertEqual(w.last.goal, 0)
        w.stop_btn.click()
        self.assertEqual(w.last.state, 0)
        w.connect_btn.click()
        self.assertFalse(w.start_btn.isEnabled())
        self.assertFalse(w.link.timer.isActive())

    def test_move_again_from_hold(self):
        w = self.ui
        w.panel.hold.setCurrentIndex(1)
        w.start_btn.click()
        w._packet(w.link.demo.sample(w.link.demo.start + 3))
        self.assertEqual(w.last.state, 3)
        self.assertTrue(w.start_btn.isEnabled())
        self.assertFalse(w.panel.controls["run_ma"].isEnabled())
        w.panel.direction.setCurrentIndex(1)
        w.start_btn.click()
        w._packet(w.link.demo.sample(w.link.demo.start + 3))
        self.assertEqual(w.last.position, 0)
        w.stop_btn.click()
        self.assertTrue(w.panel.controls["run_ma"].isEnabled())

    def test_parameter_round_trip_and_csv(self):
        w = self.ui
        with TemporaryDirectory() as tmp:
            cfg = str(Path(tmp) / "settings.json")
            samples = Path(tmp) / "data.csv"
            with patch("desktop.app.QFileDialog.getSaveFileName", return_value=(cfg, "")):
                w.save_btn.click()
            w.panel.speed.setValue(10.)
            with patch("desktop.app.QFileDialog.getOpenFileName", return_value=(cfg, "")):
                w.load_btn.click()
            self.assertEqual(w.panel.speed.value(), 3.)
            self.assertFalse(w.start_btn.isEnabled())
            w.pause.click()
            w.link._tick()
            with patch("desktop.app.QFileDialog.getSaveFileName", return_value=(str(samples), "")):
                w.export_btn.click()
            with samples.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), len(w.samples))
            self.assertEqual(rows[0]["source"], "demo")

    def test_diagnostics(self):
        w = self.ui
        d = decode(frame("D", "FFFFFFFF", "06", 4, "0500066F"))
        w._diagnostics(d)
        self.assertIn("仅回显", w.registers.text())
        self.assertIn("FFFFFFFF", w.registers.text())
