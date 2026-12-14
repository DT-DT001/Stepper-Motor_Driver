"""Protocol v1, configuration, and dry-run motion. No serial hardware or sleeps."""
import math
import unittest
from unittest.mock import patch

from desktop.link import Demo, Link
from desktop.model import (
    CPR, DEFAULTS, ERRORS, FIELDS, MOVE, Sample, current_ma, decode, frame,
    validate_config, validate_move,
)


# Fixed wire examples catch a regression shared by both the encoder and decoder.
HELLO = b"@C,1,HELLO,1*CB75\n"
ACK = b"@A,1,OK,HELLO*0CAD\n"
TELEMETRY = (
    b"@T,123456,2,0,1,1600,3200,800000,0,25,1048576,-1048576,-15000,"
    b"1,1,0,0,0,1073741824,0,937,118,1023,398,11*70FB\n"
)


class ProtocolTest(unittest.TestCase):
    def test_command_crc_and_field_order(self):
        self.assertEqual(frame("C", 1, "HELLO", 1), HELLO)
        self.assertEqual(frame("C", 4, "STOP"), b"@C,4,STOP*B25A\n")
        self.assertEqual(tuple(FIELDS), tuple((
            "address swap_uart rsense_mohm run_ma hold_pct hold_delay powerdown "
            "microsteps interpolate spreadcycle pwm_thrs cool_thrs sg_thrs "
            "multistep_filt index_otpw toff tbl hstrt hend pwm_ofs pwm_grad "
            "pwm_freq pwm_autograd pwm_reg pwm_lim freewheel semin semax seup "
            "sedn seimin full_steps reverse_dir need_sensor diag_stop report_hz"
        ).split()))
        self.assertEqual(frame("C", 2, "SET", *DEFAULTS.values()),
                         b"@C,2,SET,0,0,110,400,50,8,20,16,1,1,0,0,0,1,0,3,2,5,0,"
                         b"36,14,1,1,8,12,0,0,0,0,0,0,200,1,1,1,50*E2B6\n")
        self.assertEqual(tuple(MOVE), ("rpm100", "direction", "pulses", "accel", "hold"))
        self.assertEqual(frame("C", 3, "RUN", *MOVE.values()),
                         b"@C,3,RUN,300,1,160,15,0*DBA0\n")

    def test_acks_and_telemetry(self):
        self.assertEqual(decode(b"ROM\xff@partial" + ACK), (1, True, "HELLO"))
        self.assertEqual(decode(b"@A,3,ERR,RANGE*0DEA\r\n"), (3, False, "RANGE"))
        s = decode(TELEMETRY)
        self.assertIsInstance(s, Sample)
        self.assertEqual((s.us, s.state, s.emitted, s.goal, s.rate_mhz),
                         (123456, 2, 1600, 3200, 800000))
        self.assertEqual((s.raw, s.degrees, s.position, s.rpm1000),
                         (CPR // 2, 180, -180, -15000))
        self.assertEqual((s.drv_status, s.sg, s.mscnt, s.actual_ma, s.ifcnt),
                         (1 << 30, 118, 1023, 398, 11))
        self.assertTrue(math.isnan(s._replace(tracking=0).position))
        large = s._replace(us=2**50, counts=-(2**44), emitted=2**35, goal=0, raw=CPR - 1)
        self.assertEqual(decode(frame("T", *large)), large)

    def test_damaged_frames_and_invalid_telemetry(self):
        for line in [b"", HELLO, ACK[1:], ACK[:-3], ACK.replace(b"OK", b"NO"),
                     b"@A,1,OK,HELLO*ZZZZ", frame("A", "bad", "OK", "RUN"),
                     frame("A", 2, "invalid", "SET"), frame("T", 0, 1)]:
            with self.subTest(line=line):
                self.assertIsNone(decode(line))
        s = decode(TELEMETRY)
        for bad in [dict(us=-1), dict(state=4), dict(fault=99), dict(ready=2),
                    dict(valid=-1), dict(tracking=2), dict(diag=3), dict(goal=-1),
                    dict(emitted=-1), dict(rate_mhz=-1), dict(errors=-1),
                    dict(raw=-1), dict(raw=CPR), dict(counts="NaN")]:
            with self.subTest(bad=bad):
                self.assertIsNone(decode(frame("T", *s._replace(**bad))))


class SettingsTest(unittest.TestCase):
    def test_type_range_and_schema(self):
        validate_config(DEFAULTS)
        for key, f in FIELDS.items():
            for value in (f.low - 1, f.high + 1, True, "1"):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    validate_config(DEFAULTS | {key: value})
        for bad in ({}, DEFAULTS | {"extra": 1}, DEFAULTS | {"microsteps": 3}):
            with self.assertRaises(ValueError):
                validate_config(bad)
        for steps in (1, 2, 4, 8, 16, 32, 64, 128, 256):
            validate_config(DEFAULTS | {"microsteps": steps})

    def test_r110_default_and_legacy_r100_current_quantization(self):
        self.assertEqual(DEFAULTS["rsense_mohm"], 110)
        self.assertEqual(current_ma(DEFAULTS), 398)
        self.assertEqual(current_ma(DEFAULTS | dict(run_ma=800)), 795)
        for resistance, low, high in ((110, 276, 1767), (100, 299, 1915)):
            cfg = DEFAULTS | dict(rsense_mohm=resistance, spreadcycle=0)
            for ma in (low - 1, high + 1):
                with self.assertRaises(ValueError):
                    validate_config(cfg | {"run_ma": ma})
            validate_config(cfg | {"run_ma": low - 1, "spreadcycle": 1})
            previous = 0
            for ma in range(low, high + 1):
                quantized = current_ma(cfg | {"run_ma": ma})
                self.assertLessEqual(previous, quantized)
                self.assertLessEqual(quantized, ma)
                previous = quantized

    def test_valid_current_scale_wins_over_unusable_closer_scale(self):
        # The 325 mV range would be closer but violates the mode's IRUN minimum.
        r100 = DEFAULTS | dict(rsense_mohm=100)
        self.assertEqual(current_ma(r100 | dict(run_ma=300, spreadcycle=0)), 298)
        cool = r100 | dict(semin=1, cool_thrs=200, spreadcycle=0)
        self.assertEqual(current_ma(cool | dict(run_ma=600)), 597)
        self.assertEqual(current_ma(cool | dict(seimin=1, run_ma=1080)), 1061)

    def test_related_driver_fields(self):
        for invalid in (dict(toff=1, tbl=1), dict(hend=15, hstrt=4), dict(freewheel=1),
                        dict(freewheel=2, hold_pct=0, spreadcycle=1), dict(semin=1),
                        dict(semin=1, cool_thrs=20, pwm_thrs=20),
                        dict(semin=1, cool_thrs=20, seimin=1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_config(DEFAULTS | {"spreadcycle": 0} | invalid)
        validate_config(DEFAULTS | dict(toff=1, tbl=2, hend=15, hstrt=3))
        validate_config(DEFAULTS | dict(freewheel=1, hold_pct=0, spreadcycle=0))
        validate_config(DEFAULTS | dict(semin=1, cool_thrs=20, seimin=1, run_ma=700, spreadcycle=0))

    def test_motion_bounds_and_frequency_limits(self):
        config = DEFAULTS | dict(full_steps=600, microsteps=1)
        # Exactly 0.1 Hz and 30 kHz, respectively.
        validate_move(config, MOVE | dict(rpm100=1, pulses=0, accel=0))
        validate_move(config, MOVE | dict(rpm100=300000, pulses=2147483647,
                                          direction=-1, accel=6000, hold=1))
        for spr, rpm100 in ((596, 1), (601, 300000)):
            with self.assertRaises(ValueError):
                validate_move(config | dict(full_steps=spr), MOVE | dict(rpm100=rpm100))
        for bad in (dict(pulses=-1), dict(pulses=2**31), dict(direction=0), dict(accel=6001),
                    dict(hold=True), dict(hold=2), dict(rpm100=0), dict(rpm100=300001)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_move(config, MOVE | bad)


class DemoTest(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("desktop.link.monotonic", return_value=0.0))
        self.demo = Demo()
        self.assertFalse(self.demo.sample(0).ready)
        self.demo.command("SET", tuple(DEFAULTS.values()))

    def start(self, **kwargs):
        self.demo.command("RUN", tuple((MOVE | kwargs).values()))

    def at(self, elapsed):
        self.clock.return_value = self.demo.start + elapsed
        return self.demo.sample(self.clock.return_value)

    def test_warmup_trapezoid_and_exact_goal(self):
        self.start(rpm100=1500, pulses=3200, accel=60)
        early = self.at(.1)
        self.assertEqual((early.state, early.emitted, early.rate_mhz), (1, 0, 0))
        cruise = self.at(1.2)
        self.assertEqual((cruise.state, cruise.emitted, cruise.rpm1000), (2, 700, 15000))
        self.assertAlmostEqual(self.at(4.325).rate_mhz, 400000, delta=1)
        done = self.at(5)
        self.assertEqual((done.state, done.emitted, done.rate_mhz), (0, 3200, 0))
        self.assertEqual((done.degrees, done.position, done.counts), (0, 360, CPR))

    def test_short_move_hold_and_relative_zero(self):
        self.start(rpm100=3000, accel=15, pulses=800, direction=-1, hold=1)
        self.assertEqual(self.at(1.2).rpm1000, -15000)
        held = self.at(2.3)
        self.assertEqual((held.state, held.emitted, held.position, held.degrees), (3, 800, -90, 270))
        self.demo.command("STOP", ())
        self.demo.command("ZERO", ())
        zero = self.at(3)
        self.assertEqual((zero.state, zero.position, zero.degrees), (0, 0, 270))

    def test_continuous_reverse_and_stop(self):
        self.demo.command("SET", tuple((DEFAULTS | dict(reverse_dir=0)).values()))
        self.start(accel=0, pulses=0, rpm100=1500)
        moving = self.at(10.2)
        self.assertEqual((moving.state, moving.emitted, moving.position), (2, 8000, -900))
        self.demo.command("STOP", ())
        stopped = self.at(100)
        self.assertEqual((stopped.state, stopped.emitted, stopped.rpm1000), (0, 8000, 0))

    def test_stop_between_samples_counts_up_to_stop_time(self):
        self.start(accel=0, pulses=0, rpm100=1500)
        self.assertEqual(self.at(1.2).emitted, 800)
        self.clock.return_value = 1.325
        self.demo.command("STOP", ())
        self.assertEqual(self.at(2).emitted, 900)


class LinkTest(unittest.TestCase):
    def setUp(self):
        # Replace both Qt objects before constructing Link. All I/O stays in memory.
        self.clock = self.enterContext(patch("desktop.link.monotonic", return_value=0.0))
        self.port = self.enterContext(patch("desktop.link.QSerialPort")).return_value
        self.enterContext(patch("desktop.link.QTimer"))
        self.port.write.side_effect = len
        self.port.bytesToWrite.return_value = 0
        self.link = Link()
        self.results, self.samples = [], []
        self.link.result.connect(lambda *args: self.results.append(args))
        self.link.packet.connect(self.samples.append)
        self.link.connect_to("MOCK")
        self.port.write.assert_called_once_with(HELLO)

    def feed(self, data):
        self.port.readAll.return_value = data
        self.link._read()

    def test_handshake_fragments_telemetry_and_duplicate_ack(self):
        self.feed(b"boot\n" + ACK[:4])
        self.assertFalse(self.link.online)
        self.feed(ACK[4:] + b"corrupt\n" + TELEMETRY[:30])
        self.assertTrue(self.link.online)
        self.assertEqual(self.samples, [])
        self.feed(TELEMETRY[30:])
        self.assertEqual(self.samples, [decode(TELEMETRY)])
        self.assertEqual(self.link.bad_frames, 1)
        self.link.send("RUN", *MOVE.values())
        self.feed(frame("A", 2, "ERR", "NOT_READY") * 2)
        self.assertEqual(self.results, [("HELLO", True, ""), ("RUN", False, ERRORS["NOT_READY"])])

    def test_matching_sequence_with_wrong_verb_does_not_acknowledge(self):
        self.feed(frame("A", 1, "OK", "STOP"))
        self.assertFalse(self.link.online)
        self.assertIn(1, self.link.pending)
        self.feed(ACK)
        self.assertTrue(self.link.online)

    def test_heartbeat_and_telemetry_timeout_request_stop(self):
        self.feed(ACK)
        self.clock.return_value = .3
        self.link._tick()
        self.port.write.assert_called_with(frame("C", 2, "PING"))
        self.assertFalse(self.link.pending)
        self.clock.return_value = 1.0
        self.link._tick()
        self.assertFalse(self.link.online)
        writes = [call.args[0] for call in self.port.write.call_args_list]
        self.assertEqual(writes[-2:], [frame("C", 3, "STOP"), frame("C", 4, "BYE")])
        self.port.close.assert_called_once()

    def test_retry_handshake_but_never_retry_a_motion_command(self):
        self.clock.return_value = .6
        self.link._tick()
        self.port.write.assert_called_with(frame("C", 2, "HELLO", 1))
        self.feed(frame("A", 2, "OK", "HELLO") + ACK)
        self.assertEqual(self.results, [("HELLO", True, "")])
        self.assertFalse(self.link.pending)
        self.link.send("RUN", *MOVE.values())
        self.clock.return_value = 1.6
        self.feed(TELEMETRY)  # Telemetry is fresh, but RUN was never acknowledged.
        self.link._tick()
        self.assertFalse(self.link.online)
        verbs = [call.args[0].split(b"*")[0].split(b",")[2] for call in self.port.write.call_args_list]
        self.assertEqual(verbs, [b"HELLO", b"HELLO", b"RUN", b"STOP", b"BYE"])


if __name__ == "__main__":
    unittest.main()
