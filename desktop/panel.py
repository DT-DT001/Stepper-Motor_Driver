"""Motion fields and driver configuration. Values are staged until applied."""
from contextlib import ExitStack
from PySide6.QtCore import Qt, QSignalBlocker, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFormLayout, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)
from .model import FIELDS, MOVE, current_ma
from .hybrid import DEFAULT_SWITCH_RPM, HYBRID, peak_rpm, switch_points, threshold_for
from .widgets import Combo, button, label, row, spin


def form():
    layout = QFormLayout()
    layout.setVerticalSpacing(9)
    layout.setHorizontalSpacing(10)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    layout.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return layout


def selector(items):
    combo = Combo()
    for text, value in items:
        combo.addItem(str(text), value)
    return combo


class Panel(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.controls = {}
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        tabs = row(gap=4)
        for i, name in enumerate(("运动", "驱动", "高级")):
            b = button(name, lambda checked, page=i: self.stack.setCurrentIndex(page), "segment")
            b.setCheckable(True)
            self.group.addButton(b, i)
            b.setChecked(i == 0)
            tabs.addWidget(b, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(tabs)
        layout.addWidget(self.stack)
        self._motion()
        self._driver([
            ("斩波控制", "spreadcycle"),
            ("电机与电流", "run_ma rsense_mohm hold_pct microsteps full_steps"),
            ("接线与保护", "address swap_uart reverse_dir diag_stop need_sensor report_hz")
        ])
        self._driver([
            ("时序与输出", "hold_delay powerdown freewheel interpolate multistep_filt index_otpw"),
            ("模式切换与堵转", "pwm_thrs cool_thrs sg_thrs"),
            ("斩波参数", "toff tbl hstrt hend"),
            ("StealthChop", "pwm_ofs pwm_grad pwm_freq pwm_autograd pwm_reg pwm_lim"),
            ("CoolStep", "semin semax seup sedn seimin")
        ])
        self._sync_mode()

    def _page(self):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page = QWidget()
        page.setObjectName("form")
        area.setWidget(page)
        self.stack.addWidget(area)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 8, 4)
        layout.setSpacing(11)
        return layout

    def _motion(self):
        layout = self._page()
        self.speed = spin(.01, 3000, MOVE["rpm100"] / 100, 2)
        self.accel = spin(0, 6000, MOVE["accel"])
        self.accel.setSpecialValueText("无斜坡")
        self.pulses = spin(1, 2147483647, MOVE["pulses"])
        self.direction = selector([("正转", 1), ("反转", -1)])
        self.mode = selector([("定量脉冲", 1), ("连续运转", 0)])
        self.hold = selector([("释放电机", 0), ("保持励磁", 1)])
        fields = form()
        for name, w in [
            ("运行模式", self.mode), ("方向", self.direction),
            ("目标转速 / rpm", self.speed), ("加减速 / rpm/s", self.accel),
            ("脉冲数", self.pulses), ("到达目标后", self.hold)
        ]:
            fields.addRow(name, w)
            if isinstance(w, Combo):
                w.currentIndexChanged.connect(self._update)
            else:
                w.valueChanged.connect(self._update)
        layout.addLayout(fields)
        self.estimate = label("", "hint")
        self.estimate.setWordWrap(True)
        layout.addWidget(self.estimate)
        self.summary = label("", "dim")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.travel = label("", "dim")
        self.travel.setWordWrap(True)
        self.travel.setToolTip("本次位移从预热结束前的最后一个有效位置开始，按电机轴与编码器直连估算。")
        layout.addWidget(self.travel)
        layout.addStretch()

    def _driver(self, sections):
        layout = self._page()
        for title, names in sections:
            layout.addWidget(label(title, "group"))
            fields = form()
            for key in names.split():
                f = FIELDS[key]
                if f.choices or f.high == 1:
                    choices = f.choices or ("关闭", "开启")
                    w = selector([(v, v if isinstance(v, int) else i) for i, v in enumerate(choices)])
                    if key == "spreadcycle":
                        w.addItem("混动模式", HYBRID)
                    w.setCurrentIndex(w.findData(f.value))
                    changed = w.currentIndexChanged
                else:
                    w = spin(f.low, f.high, f.value)
                    changed = w.valueChanged
                if key in ("spreadcycle", "full_steps", "pwm_thrs"):
                    changed.connect(lambda _, source=key: self._sync_mode(source))
                else:
                    changed.connect(self._update)
                w.setToolTip(f"{key}   ·   {f.low} – {f.high}")
                fields.addRow(f.label, w)
                self.controls[key] = w
                if key == "spreadcycle":
                    w.setToolTip("混动模式按 STEP 频率自动切换，低速静音，高速使用 SpreadCycle。")
                    self.switch_rpm = spin(.01, 3000, DEFAULT_SWITCH_RPM, 2)
                    self.switch_rpm.setToolTip("输入加速时的切换目标。芯片有固定迟滞，减速回切转速略低。")
                    self.switch_rpm.valueChanged.connect(lambda: self._sync_mode("rpm"))
                    fields.addRow("加速切换 / rpm", self.switch_rpm)
                    self.switch_hint = label("", "hint")
                    self.switch_hint.setWordWrap(True)
                    self.switch_hint.setToolTip("按芯片典型 12 MHz 时钟估算，实际模式见电机状态。切换有冲击时请降低切换转速。")
                    fields.addRow(self.switch_hint)
            layout.addLayout(fields)
        layout.addStretch()
        self.controls["swap_uart"].setToolTip("TX 必须经过 1 kΩ 电阻接入 PDN。仅在更改物理接线后切换。")

    def _sync_mode(self, source=""):
        mode = self.controls["spreadcycle"]
        raw = self.controls["pwm_thrs"]
        steps = self.controls["full_steps"].value()
        self.hybrid_error = ""
        # Preserve exact imported register codes until the user changes the rpm
        # or full-step count. This also avoids recursive signals after rounding.
        with QSignalBlocker(mode), QSignalBlocker(raw), QSignalBlocker(self.switch_rpm):
            if source == "pwm_thrs" and raw.value() == 0:
                mode.setCurrentIndex(mode.findData(0))
            hybrid = mode.currentData() == HYBRID
            raw.setEnabled(hybrid)
            self.switch_rpm.setEnabled(hybrid)
            self.switch_hint.setVisible(hybrid)
            if not hybrid:
                raw.setValue(0)
            else:
                try:
                    if source not in ("pwm_thrs", "restore"):
                        raw.setValue(0)
                        raw.setValue(threshold_for(steps, self.switch_rpm.value()))
                    points = switch_points(steps, raw.value())
                    if source == "pwm_thrs":
                        self.switch_rpm.setValue(points.up)
                    if not .01 <= points.up <= 3000:
                        raise ValueError("原码对应的转速超出范围，请调整切换转速")
                except ValueError as exc:
                    self.hybrid_error = str(exc)
        self._update()

    @property
    def hybrid(self):
        return self.controls["spreadcycle"].currentData() == HYBRID

    def config(self):
        cfg = {k: w.currentData() if isinstance(w := self.controls[k], Combo) else w.value()
               for k in FIELDS}
        if self.hybrid:
            cfg["spreadcycle"] = 0
        return cfg

    def motion(self):
        finite = self.mode.currentData()
        return dict(rpm100=round(self.speed.value() * 100), direction=self.direction.currentData(),
                    pulses=self.pulses.value() if finite else 0, accel=self.accel.value(),
                    hold=self.hold.currentData() if finite else 0)

    def restore(self, cfg, move, hybrid_rpm=None):
        hybrid = not cfg["spreadcycle"] and cfg["pwm_thrs"] > 0
        rpm = DEFAULT_SWITCH_RPM
        if hybrid:
            rpm = switch_points(cfg["full_steps"], cfg["pwm_thrs"]).up
            if not .01 <= rpm <= 3000:
                raise ValueError("原码对应的转速超出范围，请调整切换转速")
            if hybrid_rpm is not None:
                if threshold_for(cfg["full_steps"], hybrid_rpm) != cfg["pwm_thrs"]:
                    raise ValueError("混动转速和 TPWMTHRS 不一致")
                rpm = hybrid_rpm
        with ExitStack() as stack:
            stack.enter_context(QSignalBlocker(self.switch_rpm))
            self.switch_rpm.setValue(rpm)
            for key, w in self.controls.items():
                stack.enter_context(QSignalBlocker(w))
                if isinstance(w, Combo):
                    val = HYBRID if key == "spreadcycle" and hybrid else cfg[key]
                    w.setCurrentIndex(w.findData(val))
                else:
                    w.setValue(cfg[key])
        self._sync_mode("restore")
        self.mode.setCurrentIndex(0 if move["pulses"] else 1)
        self.speed.setValue(move["rpm100"] / 100)
        self.direction.setCurrentIndex(int(move["direction"] < 0))
        self.pulses.setValue(move["pulses"] or cfg["microsteps"] * cfg["full_steps"])
        self.accel.setValue(move["accel"])
        self.hold.setCurrentIndex(move["hold"])
        self._update()

    def _update(self):
        self.pulses.setEnabled(bool(self.mode.currentData()))
        self.hold.setEnabled(bool(self.mode.currentData()))
        c, m = self.config(), self.motion()
        spr = c["full_steps"] * c["microsteps"]
        freq = m["rpm100"] * spr / 6000
        hz = f"{freq:,.2f} Hz" if .1 <= freq <= 30000 else "频率超限"
        travel = f'目标 {m["pulses"] / spr:.4f} 圈' if m["pulses"] else "连续运转"
        self.estimate.setText(f"{travel}    ·    {hz}\n每圈 {spr:,} 脉冲    ·    {c['microsteps']} 细分")
        mode_text = self.controls["spreadcycle"].currentText()
        if self.hybrid:
            if self.hybrid_error:
                info = self.hybrid_error
                mode_text += "  ·  阈值无效"
            else:
                up, down = switch_points(c["full_steps"], c["pwm_thrs"])
                info = (f"加速约 {up:.2f} rpm → SpreadCycle\n"
                        f"减速约 {down:.2f} rpm → StealthChop\n"
                        f"TPWMTHRS   {c['pwm_thrs']}")
                limit = min(3000, 1_800_000 / spr)
                if up > limit:
                    info += f"\n当前细分下最高 {limit:.2f} rpm，达不到切换点"
                mode_text += f"  ↑ {up:.2f}  ↓ {down:.2f} rpm"
                peak = peak_rpm(spr, m)
                if peak < up <= m["rpm100"] / 100:
                    mode_text += f"\n行程较短，预计峰值 {peak:.2f} rpm，无法切换"
            self.switch_hint.setText(info)
            self.switch_hint.setStyleSheet("background:#FFF1DC;color:#965B13;" if self.hybrid_error else "")
        try:
            ma = current_ma(c)
            text = f"设定 {c['run_ma']} mA RMS，量化约 {ma} mA"
        except ValueError as exc:
            text = str(exc)
        self.summary.setText(f"{mode_text}\n采样电阻 {c['rsense_mohm']} mΩ    ·    地址 {c['address']}\n{text}")
        self.changed.emit()
