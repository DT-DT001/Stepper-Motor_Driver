"""Exercise the console's chopper modes offscreen, with no serial hardware."""
import csv
from itertools import product
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from desktop.app import Console
from desktop.hybrid import chopper_name, switch_points
from desktop.model import DEFAULTS, FIELDS, MOVE


class HybridTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # Isolate enumeration as well as the port. Advance both UI and demo
        # clocks together to exercise repaint throttling without any sleeps.
        self.enterContext(patch("desktop.app.QSerialPortInfo")).availablePorts.return_value = []
        port = self.enterContext(patch("desktop.link.QSerialPort")).return_value
        port.isOpen.return_value = False
        self.addCleanup(port.open.assert_not_called)
        self.addCleanup(port.write.assert_not_called)
        self.clock = self.enterContext(patch("desktop.link.monotonic", return_value=100.0))
        self.enterContext(patch("desktop.app.monotonic", self.clock))
        self.ui = Console()
        self.addCleanup(self.ui.close)
        self.assertEqual(self.ui.port.currentData(), "DEMO")
        self.ui.connect_btn.click()
        self.panel = self.ui.panel
        self.mode = self.panel.controls["spreadcycle"]
        self.raw = self.panel.controls["pwm_thrs"]
        self.rpm = self.panel.switch_rpm
        self.preset = Path(self.enterContext(TemporaryDirectory())) / "preset.json"

    def choose(self, combo, data):
        index = combo.findData(data)
        self.assertGreaterEqual(index, 0)
        combo.setCurrentIndex(index)
        self.assertEqual(combo.currentData(), data)

    def save(self):
        with patch("desktop.app.QFileDialog.getSaveFileName", return_value=(str(self.preset), "")) as dialog:
            self.ui.save_btn.click()
            self.assertEqual(dialog.call_count, 1, self.ui.message.text())
        return json.loads(self.preset.read_text(encoding="utf-8-sig"))

    def load(self, data):
        self.preset.write_text(json.dumps(data), encoding="utf-8-sig")
        with patch("desktop.app.QFileDialog.getOpenFileName", return_value=(str(self.preset), "")):
            self.ui.load_btn.click()

    def test_bundled_presets_require_apply_and_reach_spreadcycle(self):
        root = Path(__file__).resolve().parents[1] / "presets"
        for rpm, case in product((150, 180), "ABC"):
            path = root / f"{rpm}rpm" / f"{case}.json"
            with self.subTest(preset=path):
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                with patch("desktop.app.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                    self.ui.load_btn.click()
                self.assertFalse(self.ui.start_btn.isEnabled())
                self.assertIsNone(self.ui.applied)
                self.assertTrue(self.panel.hybrid)
                cfg, move = self.panel.config(), self.panel.motion()
                self.assertEqual((cfg, move), (data["config"], data["move"]))
                self.assertEqual((cfg["rsense_mohm"], cfg["need_sensor"], cfg["diag_stop"]), (110, 1, 1))
                self.assertEqual(move["pulses"], 64000 if rpm == 150 else 86400)
                self.assertEqual(move["hold"], 0)
                self.ui.apply_btn.click()
                self.assertTrue(self.ui.start_btn.isEnabled(), self.ui.message.text())
                self.assertEqual(self.ui.link.demo.cfg, cfg)
                self.assertEqual(self.ui.link.demo.state, 0)
                self.ui.start_btn.click()
                self.assertEqual(chopper_name(self.sample_at(1)), "StealthChop")
                # At 7 s both presets are on the constant-speed plateau.
                sample = self.sample_at(7)
                self.assertEqual((chopper_name(sample), sample.rpm1000), ("SpreadCycle", rpm * 1000))
                end = self.sample_at(16)
                self.assertEqual((end.state, end.emitted), (0, move["pulses"]))

    def test_mode_selection_keeps_wire_schema_and_requires_reapply(self):
        self.assertEqual(self.panel.config(), DEFAULTS)
        self.assertEqual((self.rpm.minimum(), self.rpm.maximum(), self.rpm.decimals()), (.01, 3000, 2))
        self.assertEqual(self.rpm.value(), 150)
        for mode in (2, 0, 2, 1):
            with self.subTest(mode=mode):
                self.choose(self.mode, mode)
                cfg = self.panel.config()
                self.assertEqual(tuple(cfg), tuple(FIELDS))
                self.assertEqual(len(cfg), 36)
                self.assertEqual(cfg["spreadcycle"], int(mode == 1))
                self.assertEqual(cfg["pwm_thrs"] > 0, mode == 2)
                self.assertEqual(self.rpm.isEnabled(), mode == 2)
                self.assertEqual(self.raw.isEnabled(), mode == 2)
                self.assertFalse(self.ui.start_btn.isEnabled())
                self.ui.apply_btn.click()
                self.assertTrue(self.ui.start_btn.isEnabled(), self.ui.message.text())
                self.assertEqual(self.ui.link.demo.cfg, cfg)

    def test_two_way_edit_full_steps_and_microsteps(self):
        self.choose(self.mode, 2)
        self.assertTrue(self.rpm.isEnabled())
        self.assertTrue(self.raw.isEnabled())
        self.rpm.setValue(123.45)
        old = self.raw.value()
        self.assertEqual(old, self.panel.config()["pwm_thrs"])
        self.ui.apply_btn.click()
        self.assertTrue(self.ui.start_btn.isEnabled())
        self.rpm.setValue(60)
        self.assertGreater(self.raw.value(), old)
        self.assertFalse(self.ui.start_btn.isEnabled())
        self.raw.setValue(old)
        self.assertGreater(self.rpm.value(), 60)
        self.assertEqual(self.panel.config()["pwm_thrs"], old)
        self.rpm.setValue(123.45)
        self.panel.controls["full_steps"].setValue(400)
        changed = self.raw.value()
        self.assertLess(changed, old)
        self.assertEqual(self.rpm.value(), 123.45)
        for microsteps in (1, 256, 16):
            self.choose(self.panel.controls["microsteps"], microsteps)
            self.assertEqual(self.panel.config()["pwm_thrs"], changed)
            self.assertEqual(self.rpm.value(), 123.45)
        self.panel.controls["full_steps"].setValue(200)
        self.assertEqual(self.raw.value(), old)
        self.raw.setValue(0)
        self.assertEqual(self.mode.currentData(), 0)
        self.assertEqual(self.panel.config()["pwm_thrs"], 0)
        self.assertFalse(self.rpm.isEnabled())
        self.assertFalse(self.raw.isEnabled())

    def test_round_trip_preserves_requested_speed_before_quantization(self):
        self.choose(self.mode, 2)
        self.panel.controls["full_steps"].setValue(400)
        self.rpm.setValue(123.45)
        cfg = self.panel.config()
        data = self.save()
        self.assertEqual(data["config"], cfg)
        self.assertEqual(data["hybrid_rpm"], 123.45)
        self.rpm.setValue(250)
        self.choose(self.mode, 1)
        self.panel.controls["full_steps"].setValue(200)
        self.ui.apply_btn.click()
        self.assertTrue(self.ui.start_btn.isEnabled())
        self.load(data)
        self.assertFalse(self.ui.start_btn.isEnabled())
        self.assertEqual(self.mode.currentData(), 2)
        self.assertEqual(self.panel.config(), cfg)
        self.assertEqual(self.rpm.value(), 123.45)

    def test_unrepresentable_threshold_never_reaches_demo(self):
        self.choose(self.mode, 2)
        self.panel.controls["full_steps"].setValue(1)
        self.rpm.setValue(.01)
        self.ui.apply_btn.click()
        self.assertFalse(self.ui.link.demo.ready)
        self.assertFalse(self.ui.start_btn.isEnabled())
        self.panel.controls["full_steps"].setValue(200)
        self.rpm.setValue(150)
        self.ui.apply_btn.click()
        self.assertTrue(self.ui.start_btn.isEnabled(), self.ui.message.text())

    def test_invalid_hybrid_cannot_reuse_applied_stealth_settings(self):
        self.choose(self.mode, 0)
        self.ui.apply_btn.click()
        self.assertTrue(self.ui.start_btn.isEnabled())
        self.choose(self.mode, 2)
        self.rpm.setValue(.01)
        self.assertFalse(self.ui.start_btn.isEnabled())
        self.assertTrue(self.panel.hybrid_error)
        with patch("desktop.app.QFileDialog.getSaveFileName") as save_as:
            self.ui.save_btn.click()
            save_as.assert_not_called()

    def test_low_speed_raw_edits_survive_round_trip_despite_rpm_rounding(self):
        self.choose(self.mode, 2)
        self.rpm.setValue(.50)
        # At the slowest valid code even the rounded display speed may no
        # longer be representable. The original raw value still takes priority.
        for code in (self.raw.value() + 1, self.raw.maximum()):
            with self.subTest(code=code):
                self.raw.setValue(code)
                self.assertFalse(self.panel.hybrid_error)
                data = self.save()
                self.assertEqual(data["config"]["pwm_thrs"], code, self.ui.message.text())
                self.choose(self.mode, 1)
                self.load(data)
                self.assertEqual(self.mode.currentData(), 2, self.ui.message.text())
                self.assertEqual(self.raw.value(), code)

    def test_invalid_hybrid_metadata_cannot_override_wire_config(self):
        self.choose(self.mode, 2)
        self.rpm.setValue(123.45)
        data = self.save()
        self.choose(self.mode, 1)
        before = self.panel.config()
        for bad in (True, "123.45", -10, 3001, 10.0):
            with self.subTest(bad=bad):
                self.load(data | {"hybrid_rpm": bad})
                self.assertIn("失败", self.ui.message.text())
                self.assertEqual(self.panel.config(), before)

    def test_legacy_preset_infers_mode_without_new_metadata(self):
        self.choose(self.mode, 2)
        self.rpm.setValue(78.91)
        old = self.raw.value()
        self.rpm.setValue(250)
        for spread, threshold, mode in ((0, old, 2), (0, 0, 0), (1, 0, 1), (1, old, 1)):
            with self.subTest(mode=mode, threshold=threshold):
                cfg = DEFAULTS | dict(spreadcycle=spread, pwm_thrs=threshold)
                self.load({"version": 1, "config": cfg, "move": MOVE})
                self.assertNotIn("失败", self.ui.message.text())
                self.assertEqual(self.mode.currentData(), mode)
                # A legacy forced-SpreadCycle preset could contain an ignored threshold.
                self.assertEqual(self.panel.config(), cfg if mode == 2 else cfg | dict(pwm_thrs=0))
                if mode == 2:
                    self.assertLess(self.rpm.value(), 100)

    def test_legacy_resistance_requires_review_without_changing_the_file(self):
        self.assertEqual(self.panel.config()["rsense_mohm"], 110)
        self.ui.apply_btn.click()
        self.load({"version": 1, "config": DEFAULTS | dict(rsense_mohm=100), "move": MOVE})
        self.assertEqual(self.panel.config()["rsense_mohm"], 100)
        self.assertIn("100 mΩ", self.ui.message.text())
        self.assertIn("110 mΩ", self.ui.message.text())
        self.assertFalse(self.ui.start_btn.isEnabled())
        self.assertFalse(self.ui.confirm.isChecked())

    def test_invalid_legacy_input_does_not_partially_restore(self):
        self.choose(self.mode, 2)
        self.rpm.setValue(123.45)
        before = self.panel.config()
        for bad in (dict(spreadcycle=2), dict(pwm_thrs=-1), dict(pwm_thrs=1.5),
                    dict(spreadcycle=0, pwm_thrs=1), dict(spreadcycle=0, pwm_thrs=2),
                    dict(pwm_thrs=True), dict(pwm_thrs="150"), dict(full_steps=0)):
            with self.subTest(bad=bad):
                self.load({"version": 1, "config": DEFAULTS | bad, "move": MOVE})
                self.assertIn("失败", self.ui.message.text())
                self.assertEqual(self.panel.config(), before)
                self.assertEqual(self.rpm.value(), 123.45)
                self.assertEqual(self.mode.currentData(), 2)

    def sample_at(self, elapsed):
        self.clock.return_value = self.ui.link.demo.start + elapsed
        self.ui.link._tick()
        return self.ui.last

    def test_fixed_modes_ignore_ramps_and_clear_on_disconnect(self):
        self.panel.speed.setValue(240)
        self.panel.accel.setValue(120)
        self.choose(self.panel.mode, 0)
        for mode, name in ((0, "StealthChop"), (1, "SpreadCycle")):
            self.choose(self.mode, mode)
            self.ui.apply_btn.click()
            self.ui.start_btn.click()
            for elapsed in (.7, 3.2):
                self.assertEqual(self.sample_at(elapsed).state, 2)
                self.assertIn(name, self.ui.chopper.text())
            self.ui.stop_btn.click()
        self.ui.connect_btn.click()
        self.assertNotIn("SpreadCycle", self.ui.chopper.text())
        self.assertNotIn("StealthChop", self.ui.chopper.text())

    def test_demo_switches_on_both_ramps_in_both_directions(self):
        self.choose(self.mode, 2)
        self.rpm.setValue(150)
        self.panel.speed.setValue(240)
        self.panel.accel.setValue(120)
        # 16 turns at 4 rps with 2 s ramps, plus 0.2 s warmup.
        cfg = self.panel.config()
        self.panel.pulses.setValue(16 * cfg["full_steps"] * cfg["microsteps"])
        # A speed inside the hysteresis band should show different modes
        # on the two ramps even though the measured speeds are identical.
        up, down = switch_points(cfg["full_steps"], cfg["pwm_thrs"])
        mid_time = ((up + down) / 2) / self.panel.accel.value()
        self.ui.apply_btn.click()
        for direction in (1, -1):
            with self.subTest(direction=direction):
                self.choose(self.panel.direction, direction)
                self.ui.start_btn.click()
                early = self.sample_at(.7)
                self.assertEqual(early.rpm1000, direction * 60000)
                self.assertIn("StealthChop", self.ui.chopper.text())
                rising = self.sample_at(.2 + mid_time)
                self.assertIn("StealthChop", self.ui.chopper.text())
                peak = self.sample_at(3.2)
                self.assertEqual(peak.rpm1000, direction * 240000)
                self.assertIn("SpreadCycle", self.ui.chopper.text())
                # DRV_STATUS should win over a mode guessed from the speed.
                self.clock.return_value += .1
                self.ui._packet(peak._replace(us=peak.us + 100000, drv_status=early.drv_status))
                self.assertIn("StealthChop", self.ui.chopper.text())
                falling = self.sample_at(6.2 - mid_time)
                self.assertEqual(falling.rpm1000, rising.rpm1000)
                self.assertIn("SpreadCycle", self.ui.chopper.text())
                late = self.sample_at(5.7)
                self.assertEqual(late.rpm1000, direction * 60000)
                self.assertIn("StealthChop", self.ui.chopper.text())
                self.assertEqual(self.sample_at(6.4).state, 0)
        dest = self.preset.with_suffix(".csv")
        with patch("desktop.app.QFileDialog.getSaveFileName", return_value=(str(dest), "")):
            self.ui.export_btn.click()
        with dest.open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual({r["chopper"] for r in rows if r["ready"] == "1"},
                         {"StealthChop", "SpreadCycle"})
