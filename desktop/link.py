"""Non-blocking USB/UART transport and a hardware-free motion preview."""
from math import sqrt
from time import monotonic

from PySide6.QtCore import QObject, QIODevice, QTimer, Signal
from PySide6.QtSerialPort import QSerialPort

from .model import CPR, DEFAULTS, ERRORS, FIELDS, MOVE, Sample, current_ma, decode, frame
from .hybrid import STANDSTILL_BIT, STEALTH_BIT, TSTEP_MAX, switch_points, tstep_scale


class Demo:
    """Ideal shaft, exact target step count. No driver fault emulation."""
    def __init__(self):
        self.epoch = monotonic()
        self.cfg, self.move = DEFAULTS.copy(), MOVE.copy()
        self.ready = self.state = self.count = self.goal = 0
        self.origin = self.zero = self.position = 0
        self.start = 0

    def command(self, verb, args):
        if verb == "SET":
            self.cfg = dict(zip(FIELDS, args, strict=True))
            self.ready = 1
        elif verb == "RUN":
            self.move = dict(zip(MOVE, args, strict=True))
            self.start = monotonic()
            self.origin = self.position
            self.count = 0
            self.goal = self.move["pulses"]
            self.state = 1
        elif verb == "STOP":
            self.sample(monotonic())
            self.state = 0
        elif verb == "ZERO":
            self.zero = self.position

    def sample(self, now):
        spr = self.cfg["full_steps"] * self.cfg["microsteps"]
        # The installed encoder counts down with DIR high.
        sign = self.move["direction"] * (1 if self.cfg["reverse_dir"] else -1)
        t = now - self.start - .2
        speed = 0
        peak_seen = 0
        if self.state in (1, 2) and t >= 0:
            self.state = 2
            v = self.move["rpm100"] * spr / 6000
            a = self.move["accel"] * spr / 60
            end = self.goal or float("inf")
            peak = min(v, sqrt(a * end)) if a else v
            ramp = peak / a if a else 0
            total = end / peak + ramp
            if t >= total:
                dist = end
                self.state = 3 if self.move["hold"] else 0
            elif t < ramp:
                dist, speed = a * t * t / 2, a * t
            elif t > total - ramp:
                dist, speed = end - a * (total - t) ** 2 / 2, a * (total - t)
            else:
                dist, speed = peak * (t - ramp / 2), peak
            self.count = int(dist)
            self.position = self.origin + round(CPR * self.count / spr) * sign
            peak_seen = peak if t >= ramp else speed
        rpm = speed * 60 / spr
        steps = self.cfg["full_steps"]
        tstep = min(TSTEP_MAX, round(tstep_scale(steps) / rpm)) if rpm else TSTEP_MAX
        spread = self.cfg["spreadcycle"]
        if not spread and self.cfg["pwm_thrs"]:
            up, down = switch_points(steps, self.cfg["pwm_thrs"])
            # Account for a short peak between two GUI refreshes.
            spread = peak_seen * 60 / spr >= up and rpm > down
        status = (0 if spread else STEALTH_BIT) | (0 if speed else STANDSTILL_BIT)
        return Sample(round((now - self.epoch) * 1e6), self.state, 0, self.ready,
                      self.count, self.goal, round(speed * 1000), 0,
                      self.count // (4 * self.cfg["microsteps"]), self.position % CPR,
                      self.position - self.zero, round(speed * sign * 60000 / spr),
                      1, 1, 0, 0, 0, status if self.ready else 0, 0, tstep if self.ready else 0,
                      0, (self.count * 256 // self.cfg["microsteps"]) % 1024,
                      current_ma(self.cfg) if self.ready else 0, 11 if self.ready else 0)


class Link(QObject):
    result = Signal(str, bool, str)
    packet = Signal(object)
    closed = Signal(str)
    diagnostics = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.port = QSerialPort(self)
        self.port.setBaudRate(460800)
        self.port.readyRead.connect(self._read)
        self.port.errorOccurred.connect(self._error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.demo = None
        self.online = False
        self.seq = 0
        self.pending = {}
        self.buffer = b""
        self.closing = False
        self.bad_frames = 0

    def connect_to(self, name):
        self.bad_frames = 0
        self.buffer = b""
        self.pending.clear()
        self.started = self.last_rx = self.last_tx = self.last_ping = monotonic()
        if name == "DEMO":
            self.demo = Demo()
            self.online = True
            self.timer.start(20)
            self.result.emit("HELLO", True, "")
            self._tick()
            return
        self.port.setPortName(name)
        if not self.port.open(QIODevice.OpenModeFlag.ReadWrite):
            self.closed.emit(self.port.errorString())
            return
        self.timer.start(50)
        self.send("HELLO", 1)

    def close(self, message="已断开连接"):
        if self.closing:
            return
        self.closing = True
        self.timer.stop()
        if self.port.isOpen():
            if self.online:
                self.send("STOP")
                self.send("BYE")
                if self.port.bytesToWrite():
                    self.port.waitForBytesWritten(100)
            self.port.close()
        self.demo = None
        self.online = False
        self.pending.clear()
        self.closing = False
        self.closed.emit(message)

    def send(self, verb, *args):
        if self.demo:
            self.demo.command(verb, args)
            self.timer.setInterval(round(1000 / self.demo.cfg["report_hz"]))
            self.result.emit(verb, True, "")
            self._tick()
        elif self.port.isOpen():
            self.seq += 1
            self.last_tx = monotonic()
            if verb not in ("PING", "BYE"):
                self.pending[self.seq] = (verb, self.last_tx)
            data = frame("C", self.seq, verb, *args)
            if self.port.write(data) != len(data) and not self.closing:
                self.close("写入串口失败，连接已关闭")

    def _error(self, code):
        if self.timer.isActive() and code in (
            QSerialPort.SerialPortError.ResourceError, QSerialPort.SerialPortError.ReadError,
            QSerialPort.SerialPortError.WriteError, QSerialPort.SerialPortError.DeviceNotFoundError
        ):
            self.close(self.port.errorString())

    def _tick(self):
        now = monotonic()
        if self.demo:
            self.packet.emit(self.demo.sample(now))
        elif not self.online:
            if now - self.started > 5:
                self.close("握手超时，请检查所选串口和固件")
            elif now - self.last_tx > .55:
                self.send("HELLO", 1)
        elif now - self.last_rx > .95:
            self.close("遥测超时，已请求停机并断开")
        elif any(now - sent > .9 for op, sent in self.pending.values() if op != "HELLO"):
            self.close("指令应答超时，已请求停机并断开")
        elif now - self.last_ping > .22:
            self.last_ping = now
            self.send("PING")

    def _read(self):
        self.buffer += bytes(self.port.readAll())
        while b"\n" in self.buffer and not self.closing:
            line, self.buffer = self.buffer.split(b"\n", 1)
            self._handle(line)
        if len(self.buffer) > 2048:
            self.buffer = self.buffer[-512:]

    def _handle(self, line):
        data = decode(line)
        if data is None:
            if self.online:
                self.bad_frames += 1
        elif isinstance(data, Sample):
            if self.online:
                self.last_rx = monotonic()
                self.packet.emit(data)
        elif isinstance(data, dict):
            self.diagnostics.emit(data)
        else:
            seq, ok, reply = data
            if seq not in self.pending:
                if not ok and reply == "SESSION" and self.online:
                    self.close(ERRORS[reply])
                return
            op, _ = self.pending[seq]
            if ok and reply != op:
                return
            del self.pending[seq]
            if op == "HELLO":
                if not ok:
                    self.close(ERRORS.get(reply, reply))
                    return
                self.online = True
                self.last_rx = monotonic()
                self.pending = {i: v for i, v in self.pending.items() if v[0] != "HELLO"}
            self.result.emit(op, ok, "" if ok else ERRORS.get(reply, reply))
