"""WPDU · ESP32-S3 pump control console."""
import csv
import json
import sys
from collections import deque
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtSerialPort import QSerialPortInfo
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QGridLayout, QHBoxLayout,
    QMainWindow, QProgressBar, QSizePolicy, QVBoxLayout, QWidget,
)
from . import __version__
from .link import Link
from .hybrid import HYBRID, STEALTH_BIT, chopper_name, threshold_for
from .model import CPR, DEFAULTS, FAULTS, STATES, Sample, validate_config, validate_move
from .panel import Panel, selector
from .waveform import Waveform
from .widgets import STYLE, Combo, Dial, button, card, label, line, logo, pill, row


class Console(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"WPDU V{__version__}   ·   蠕动泵控制台")
        self.setWindowIcon(logo())
        self.setMinimumSize(1000, 680)
        self.resize(1200, 806)
        self.link = Link(self)
        self.link.result.connect(self._result)
        self.link.packet.connect(self._packet)
        self.link.closed.connect(self._closed)
        self.link.diagnostics.connect(self._diagnostics)
        self.samples = deque(maxlen=60000)
        self.last = self.applied = self.staged = None
        self.pending = ""
        self.last_refresh = 0.
        self.last_state = None
        self.source = ""
        self.bus_info = ""
        self.origin = None
        self.move_sign = 1
        base = QWidget()
        base.setObjectName("base")
        self.setCentralWidget(base)
        vertical = QVBoxLayout(base)
        vertical.setContentsMargins(0, 0, 0, 0)
        vertical.setSpacing(0)
        vertical.addWidget(self._header())
        body = QHBoxLayout()
        body.setContentsMargins(20, 16, 20, 12)
        body.setSpacing(16)
        body.addWidget(self._controls())
        right = QVBoxLayout()
        right.setSpacing(13)
        right.addLayout(self._metrics())
        right.addWidget(self._plot(), 1)
        right.addWidget(self._status())
        body.addLayout(right, 1)
        vertical.addLayout(body, 1)
        self.message = label("", "dim")
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.frames = label("", "dim")
        self.frames.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        footer = row(self.message, self.frames)
        footer.setContentsMargins(23, 0, 23, 12)
        vertical.addLayout(footer)
        QShortcut(QKeySequence("Esc"), self, activated=self.stop)
        self.panel.changed.connect(self._changed)
        self._scan()
        self._closed("请选择串口连接设备，或选择模拟模式预览波形")

    def _header(self):
        box, layout = card(0, 0, "header")
        layout.setContentsMargins(21, 11, 21, 11)
        icon = label()
        icon.setPixmap(self.windowIcon().pixmap(QSize(38, 38)))
        self.connection = label("", "pill")
        self.port = Combo()
        self.port.setMinimumWidth(120)
        self.refresh = button("刷新", self._scan)
        self.connect_btn = button("连接设备", self._connect, "primary")
        layout.addLayout(row(icon, label("WPDU  蠕动泵控制台", "brand"), None,
                             self.connection, self.port, self.refresh, self.connect_btn, gap=11))
        return box

    def _controls(self):
        box, layout = card(16, 11)
        box.setFixedWidth(330)
        self.load_btn = button("导入", self._load, "compact")
        self.save_btn = button("保存", self._save, "compact")
        layout.addLayout(row(label("运行设置", "title"), None, self.load_btn, self.save_btn))
        self.panel = Panel()
        layout.addWidget(self.panel, 1)
        layout.addWidget(line())
        self.confirm = QCheckBox("已核对电机额定电流及采样电阻")
        self.confirm.toggled.connect(self._buttons)
        layout.addWidget(self.confirm)
        self.apply_btn = button("应用驱动参数", self.apply)
        layout.addWidget(self.apply_btn)
        self.start_btn = button("启动", self.run, "start")
        self.stop_btn = button("停止   Esc", self.stop, "stop")
        layout.addLayout(row(self.start_btn, self.stop_btn))
        return box

    def _metrics(self):
        layout = QHBoxLayout()
        layout.setSpacing(12)
        self.dial = Dial()
        self.values, self.notes = [], []
        for i, title in enumerate(("单圈角度  /  °", "累计位置  /  圈", "实测转速  /  rpm")):
            box, outer = card(13, 0)
            text = QVBoxLayout()
            text.setSpacing(2)
            text.addWidget(label(title, "dim"))
            value, note = label("—", "number"), label("—", "dim")
            for w in (value, note):
                w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                text.addWidget(w)
            self.values.append(value)
            self.notes.append(note)
            if not i:
                h = row(text, self.dial, gap=0)
                h.setStretch(0, 1)
                outer.addLayout(h)
            else:
                outer.addLayout(text)
            layout.addWidget(box, 13 if i == 0 else 10)
        return layout

    def _plot(self):
        box, layout = card(16, 9)
        self.graph = Waveform()
        self.channel = selector([("单圈角度", "angle"), ("累计角度", "position"),
                                 ("实测转速", "rpm"), ("原始计数", "raw")])
        self.timescale = selector([(f"{n} 秒", n) for n in (2, 5, 10, 30, 60)])
        self.channel.currentIndexChanged.connect(lambda: self.graph.set_channel(self.channel.currentData()))
        self.timescale.currentIndexChanged.connect(lambda: self.graph.set_window(self.timescale.currentData()))
        self.channel.setCurrentIndex(1)
        self.timescale.setCurrentIndex(1)
        self.pause = button("暂停", self._pause, "compact")
        self.pause.setCheckable(True)
        self.export_btn = button("导出 CSV", self._export, "compact")
        self.export_btn.setToolTip("导出本次连接最近 60,000 个样本，包括暂停期间的数据")
        layout.addLayout(row(label("编码器波形", "title"), None, self.channel,
                             self.timescale, self.pause, self.export_btn))
        layout.addWidget(self.graph, 1)
        self.encoder = label("", "pill")
        self.quality = label("", "dim")
        self.zero_btn = button("相对置零", self.zero, "compact")
        layout.addLayout(row(self.encoder, self.quality, None, self.zero_btn))
        return box

    def _status(self):
        box, layout = card(16, 10)
        self.motor = label("", "pill")
        self.driver = label("", "pill")
        self.steps = label("", "dim")
        layout.addLayout(row(label("电机状态", "title"), self.motor, self.driver, None, self.steps))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        layout.addWidget(self.progress)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(3)
        self.readouts = []
        for j, name in enumerate(("STEP / Hz", "设定 / mA", "DIAG", "INDEX ↑", "SG_RESULT", "MSCNT")):
            grid.addWidget(label(name, "dim"), 0, j)
            data = label("—")
            self.readouts.append(data)
            grid.addWidget(data, 1, j)
            grid.setColumnStretch(j, 1)
        layout.addLayout(grid)
        self.registers = label("", "dim")
        self.chopper = label("", "pill")
        self.chopper.setToolTip("TMC2209 的 DRV_STATUS 第 30 位，约每 150 ms 读取一次。模拟模式使用估算值。")
        layout.addLayout(row(self.registers, None, self.chopper))
        return box

    def _scan(self):
        selected = self.port.currentData()
        self.port.clear()
        ports = sorted(QSerialPortInfo.availablePorts(),
                       key=lambda p: (p.vendorIdentifier() != 0x303a, p.portName()))
        for info in ports:
            self.port.addItem(info.portName(), info.portName())
            self.port.setItemData(self.port.count() - 1, info.description(), Qt.ItemDataRole.ToolTipRole)
        self.port.addItem("模拟模式", "DEMO")
        if selected and selected != "DEMO" and self.port.findData(selected) >= 0:
            self.port.setCurrentIndex(self.port.findData(selected))

    def _connect(self):
        if self.link.timer.isActive():
            self.link.close()
            return
        self.samples.clear()
        self.source = "demo" if self.port.currentData() == "DEMO" else self.port.currentData()
        self.bus_info = ""
        self.graph.clear()
        self.pause.setChecked(False)
        self._pause(False)
        self.port.setEnabled(False)
        self.refresh.setEnabled(False)
        self.connect_btn.setText("取消")
        pill(self.connection, "正在握手", "warn")
        self.note("正在等待 ESP32-S3 应答…")
        self.link.connect_to(self.port.currentData())

    def _closed(self, message):
        self.last = self.last_state = self.applied = self.staged = None
        self.pending = ""
        self.origin = None
        self.panel.travel.clear()
        self.confirm.setChecked(False)
        self._previous = self.panel.config()
        self.port.setEnabled(True)
        self.refresh.setEnabled(True)
        self.connect_btn.setText("连接设备")
        pill(self.connection, "未连接")
        pill(self.motor, "离线")
        pill(self.driver, "未配置")
        pill(self.chopper, "斩波模式  —")
        pill(self.encoder, "MT6835 离线")
        self.quality.setText("等待采样")
        self.steps.setText("已发脉冲    —")
        self.progress.setValue(0)
        self.registers.setText("DRV_STATUS  —       GSTAT  —       TSTEP  —       IFCNT  —")
        self.frames.setText("ESP32-S3    /    460800 bps")
        for w in self.values + self.notes + self.readouts:
            w.setText("—")
        self.dial.angle = None
        self.dial.update()
        self.note(message, "失败" in message or "超时" in message)
        self._buttons()

    def note(self, text, bad=False):
        self.message.setText(text)
        self.message.setToolTip(text)
        self.message.setStyleSheet("color:#BA3831;" if bad else "")

    def _changed(self):
        cfg = self.panel.config()
        if getattr(self, "_previous", None) != cfg:
            self.confirm.setChecked(False)
            self._previous = cfg
        self._buttons()

    def _buttons(self):
        s = self.last
        online = self.link.online
        idle = not s or s.state == 0
        free = not self.pending
        valid_mode = not self.panel.hybrid_error
        settled = bool(valid_mode and s and s.ready and self.applied == self.panel.config())
        editable = idle or s.state == 3
        self.panel.setEnabled(editable and free)
        for page in (1, 2):
            self.panel.stack.widget(page).setEnabled(idle)
        self.load_btn.setEnabled(idle and free)
        self.save_btn.setEnabled(idle and free)
        self.confirm.setVisible(not self.link.demo)
        self.confirm.setEnabled(idle and free and not settled)
        allowed = self.confirm.isChecked() or self.link.demo is not None
        self.apply_btn.setEnabled(online and bool(s) and idle and free and allowed and valid_mode and not settled)
        self.apply_btn.setText("驱动参数已应用" if settled else "应用驱动参数")
        self.apply_btn.setToolTip(self.panel.hybrid_error)
        can_run = settled and (not self.applied["need_sensor"] or (s.valid and s.tracking))
        self.start_btn.setEnabled(bool(online and editable and free and can_run))
        self.stop_btn.setEnabled(online)
        self.zero_btn.setEnabled(bool(online and idle and free and s and s.valid))
        self.export_btn.setEnabled(bool(self.samples and idle and free))

    def _command(self, name, *values):
        self.pending = name
        self._buttons()
        self.link.send(name, *values)

    def apply(self):
        if not self.apply_btn.isEnabled():
            return
        self.staged = self.panel.config()
        try:
            validate_config(self.staged)
        except ValueError as exc:
            self.note(str(exc), True)
            return
        self.applied = None
        self._command("SET", *self.staged.values())

    def run(self):
        if not self.start_btn.isEnabled():
            return
        move = self.panel.motion()
        try:
            validate_move(self.applied, move)
        except ValueError as exc:
            self.note(str(exc), True)
            return
        self.move_sign = move["direction"]
        self.origin = None
        self.panel.travel.clear()
        self._command("RUN", *move.values())

    def stop(self):
        if self.link.online:
            self._command("STOP")

    def zero(self):
        if self.zero_btn.isEnabled():
            self._command("ZERO")

    def _result(self, name, ok, reason):
        # After RUN, wait for a fresh state before re-enabling the motion fields.
        if self.pending == name and (not ok or name != "RUN"):
            self.pending = ""
        elif name == "RUN" and ok and self.pending == "RUN":
            self.pending = "REPORT"
        if not ok:
            self.note(reason, True)
            if name == "SET" and not self.link.demo:
                self.link.send("DIAG")
            self._buttons()
            return
        if name == "HELLO":
            self.connect_btn.setText("断开连接")
            demo = self.link.demo is not None
            pill(self.connection, "模拟模式" if demo else "已连接", "warn" if demo else "good")
            self.note("模拟数据 · 不会向串口发送指令" if demo else "已连接。请核对电流、采样电阻和细分后应用驱动参数")
        elif name == "SET":
            self.bus_info = ""
            self.applied = self.staged
            self.note("驱动参数已应用。点击启动开始运动")
        elif name == "RUN":
            self.note("已接受运行指令。按 Esc 可立即停止并释放电机")
        elif name == "STOP":
            self.note("已停止并释放电机")
        elif name == "ZERO":
            self.graph.clear()
            self.origin = None
            self.panel.travel.clear()
            self.note("累计位置已置零，单圈绝对角度不变")
        self._buttons()

    def _diagnostics(self, data):
        size = data["size"]
        tip = "仅回显" if size == 4 else f"{size} 字节"
        self.bus_info = f"SPI  0x{data['spi']}       UART  {tip}    {data['bus']}"
        self.registers.setText(self.bus_info)

    def _packet(self, s):
        prev = self.last
        self.last = s
        if self.pending == "REPORT":
            self.pending = ""
            self.last_state = None
        self.samples.append(s)
        mode = chopper_name(s)
        hybrid = self.applied and not self.applied["spreadcycle"] and self.applied["pwm_thrs"]
        self.graph.append_sample(s.us / 1e6, s.degrees, s.position, s.rpm1000 / 1000, s.raw,
                                 bool(s.valid), mode if hybrid and s.state else "")
        if not s.tracking:
            self.origin = None
            self.panel.travel.clear()
        elif s.state == 1 and s.valid and self.applied:
            self.origin = s.counts
        state = (s.state, s.ready, s.fault, s.valid, s.tracking, s.status, s.drv_status & STEALTH_BIT)
        if state != self.last_state:
            self.last_state = state
            if s.fault and (not prev or prev.fault != s.fault):
                self.note(f"{FAULTS[s.fault]}，请排除故障并重新应用参数", True)
            elif prev and prev.state == 2 and s.goal and s.emitted == s.goal and s.state in (0, 3):
                self.note(f"本次已输出 {s.emitted:,} 个脉冲" + ("，保持励磁中" if s.state == 3 else "，电机已释放"))
            self._buttons()
        elif monotonic() - self.last_refresh < .048:
            return
        self.last_refresh = monotonic()
        self.dial.angle = s.degrees if s.valid else None
        self.dial.update()
        position_ok = s.valid and s.tracking
        if self.origin is not None and self.applied and position_ok and s.state != 1:
            spr = self.applied["full_steps"] * self.applied["microsteps"]
            expected = self.move_sign * s.emitted * 360 / spr
            measured = (s.counts - self.origin) * 360 / CPR
            self.panel.travel.setText(f"脉冲折算 {expected:+.2f}°    ·    实测 {measured:+.2f}°")
            if not s.state:
                self.origin = None
        self.values[0].setText(f"{s.degrees:.3f}" if s.valid else "—")
        self.values[1].setText(f"{s.counts / CPR:,.4f}" if position_ok else "—")
        self.values[2].setText(f"{s.rpm1000 / 1000:.2f}" if s.valid else "—")
        self.notes[0].setText(f"RAW  {s.raw}" if s.valid else "原始计数无效")
        self.notes[1].setText(f"{s.position:,.2f} °" if position_ok else ("需重新置零" if s.valid else "—"))
        self.notes[2].setText(f"目标  {self.panel.speed.value():.2f} rpm")
        if not s.valid:
            issue = " / ".join(x for bit, x in enumerate(("超速", "弱磁", "欠压")) if s.status & (1 << bit))
            pill(self.encoder, issue or "编码器无效", "bad")
        elif not s.tracking:
            pill(self.encoder, "需置零", "warn")
        else:
            pill(self.encoder, "MT6835 正常", "good")
        self.quality.setText(f"CRC 错误 {s.crc_errors:,}    ·    无效 {s.errors:,}")
        pill(self.motor, STATES[s.state], "good" if s.state else "idle")
        if s.fault:
            pill(self.driver, FAULTS[s.fault], "bad")
        else:
            pill(self.driver, "TMC2209 就绪" if s.ready else "未配置", "good" if s.ready else "idle")
        if mode:
            prefix = "混动 · " if hybrid else ""
            pill(self.chopper, prefix + mode, "good" if s.state else "idle")
        else:
            pill(self.chopper, "斩波模式  —")
        self.steps.setText(f"已发脉冲   {s.emitted:,}" + (f" / {s.goal:,}" if s.goal else ""))
        self.progress.setValue(round(1000 * s.emitted / s.goal) if s.goal else 0)
        for w, text in zip(self.readouts, [
            f"{s.rate_mhz / 1000:,.1f}", s.actual_ma if s.ready else "—", s.diag,
            s.index, s.sg if s.ready else "—", s.mscnt if s.ready else "—"
        ]):
            w.setText(str(text))
        self.registers.setText(f"DRV_STATUS 0x{s.drv_status:08X}   GSTAT 0x{s.gstat:02X}"
                               f"   TSTEP {s.tstep}   IFCNT {s.ifcnt}" if s.ready or s.gstat or s.drv_status
                               else self.bus_info or "DRV_STATUS  —       GSTAT  —       TSTEP  —       IFCNT  —")
        source = "模拟" if self.link.demo else self.port.currentData()
        self.frames.setText(f"{source}    /    设备 {s.us / 1e6:,.1f} s    /    串口坏帧 {self.link.bad_frames}")

    def _pause(self, paused):
        self.pause.setText("继续" if paused else "暂停")
        self.graph.set_paused(paused)

    def _save(self):
        cfg, move = self.panel.config(), self.panel.motion()
        try:
            if self.panel.hybrid_error:
                raise ValueError(self.panel.hybrid_error)
            validate_config(cfg)
            validate_move(cfg, move)
            data = {"version": 1, "config": cfg, "move": move}
            if self.panel.hybrid:
                rpm = self.panel.switch_rpm.value()
                # A legacy raw code can be more precise than the two-decimal UI.
                try:
                    from_display = threshold_for(cfg["full_steps"], rpm)
                except ValueError:
                    from_display = None
                if from_display == cfg["pwm_thrs"]:
                    data["hybrid_rpm"] = rpm
            filename = QFileDialog.getSaveFileName(self, "保存参数", "wpdu.json", "JSON (*.json)")[0]
            if filename:
                Path(filename).write_text(json.dumps(data, indent=2), encoding="utf-8")
                self.note("参数已保存")
        except (ValueError, OSError) as exc:
            self.note(str(exc), True)

    def _load(self):
        filename = QFileDialog.getOpenFileName(self, "导入参数", "", "JSON (*.json)")[0]
        if not filename:
            return
        try:
            data = json.loads(Path(filename).read_text(encoding="utf-8-sig"))
            if data["version"] != 1:
                raise ValueError("不支持该文件版本")
            cfg, move = data["config"], data["move"]
            validate_config(cfg)
            validate_move(cfg, move)
            self.panel.restore(cfg, move, data.get("hybrid_rpm"))
            self.confirm.setChecked(False)
            self.applied = None
            self._buttons()
            if cfg["rsense_mohm"] != DEFAULTS["rsense_mohm"]:
                self.note(f"文件中的采样电阻为 {cfg['rsense_mohm']} mΩ，本项目板卡为 {DEFAULTS['rsense_mohm']} mΩ，请核对实物后再应用", True)
            else:
                self.note("已导入参数，请核对后重新应用")
        except (KeyError, AttributeError, TypeError, ValueError, OSError) as exc:
            self.note(f"导入失败，{exc}", True)

    def _export(self):
        samples = tuple(self.samples)
        source = self.source
        filename = QFileDialog.getSaveFileName(self, "导出最近样本", f"wpdu-{source}.csv", "CSV (*.csv)")[0]
        if filename:
            try:
                with open(filename, "w", newline="", encoding="utf-8-sig") as stream:
                    out = csv.writer(stream)
                    out.writerow(["source", *Sample._fields, "angle_deg", "position_deg", "rpm", "chopper"])
                    for s in samples:
                        out.writerow([source, *s, s.degrees if s.valid else "",
                                      s.position if s.valid and s.tracking else "",
                                      s.rpm1000 / 1000 if s.valid else "", chopper_name(s)])
                self.note(f"已导出 {len(samples):,} 个样本")
            except OSError as exc:
                self.note(str(exc), True)

    def closeEvent(self, event):
        self.link.close()
        super().closeEvent(event)


def main():
    QLocale.setDefault(QLocale.c())
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    console = Console()
    if "--self-test" in sys.argv:
        # Exercise the bundled Qt widgets and simulated pump without opening a port.
        console.port.setCurrentIndex(console.port.findData("DEMO"))
        if console.port.currentData() != "DEMO":
            return 2
        console.connect_btn.click()
        console.panel.controls["spreadcycle"].setCurrentIndex(HYBRID)
        console.panel.speed.setValue(240)
        console.panel.accel.setValue(120)
        console.panel.pulses.setValue(51200)
        console.apply_btn.click()
        console.start_btn.click()
        modes = []
        for elapsed in (.7, 3.2, 5.7, 6.4):
            console._packet(console.link.demo.sample(console.link.demo.start + elapsed))
            modes.append(console.chopper.text().split()[-1])
        ok = (console.last.emitted == 51200 and abs(console.last.position - 16 * 360) < .01
              and console.applied["pwm_thrs"] == 101
              and modes[:3] == ["StealthChop", "SpreadCycle", "StealthChop"]
              and not console.grab().isNull())
        console.close()
        return 0 if ok else 3
    console.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
