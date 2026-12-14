"""A scrolling encoder plot using only Qt. All times are device seconds."""

from bisect import bisect_left
from collections import deque
from math import ceil, floor, isfinite, log10
from operator import attrgetter
from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


class _Sample(NamedTuple):
    t: float
    angle: float
    position: float
    rpm: float
    raw: int
    valid: bool
    chopper: str = ""

    def usable(self, index):
        # An uncertain turn count does not invalidate the single-turn reading.
        return self.valid and isfinite(self[index])


_CHANNELS = {
    "angle": (1, "°", 360),
    "position": (2, "°", None),
    "rpm": (3, " rpm", None),
    "raw": (4, "", 1 << 21),
}
_TIME = attrgetter("t")
_MAX_GAP = 0.32  # Allow jitter at 5 Hz, but leave a gap on a serial outage.
_TEAL = QColor("#007F79")
_TEXT = QColor("#64788B")
_GRID = QColor("#E4ECEF")
_CENTER = Qt.AlignmentFlag.AlignCenter


def _ticks(samples, index, period, height):
    if period:
        return [0, 90, 180, 270, 360] if index == 1 else [
            0, 524288, 1048576, 1572864, 2097151
        ]

    values = [s[index] for s in samples if s.usable(index)]
    if not values:
        return [-2, -1, 0, 1, 2]
    low, high = min(values), max(values)
    # A stationary encoder should not show a screenful of amplified noise.
    span = max(1.0, high - low)
    count = max(3, min(7, height / 40))
    scale = 10 ** floor(log10(span / count))
    step = next(n * scale for n in (1, 2, 2.5, 5, 10) if n * scale >= span / count)
    pad = (span - (high - low)) / 2
    first = floor((low - pad) / step)
    last = ceil((high + pad) / step)
    return [i * step for i in range(first, last + 1)]


class Waveform(QWidget):
    """Render the last 2–60 s. Feed samples on the Qt GUI thread."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._samples = deque(maxlen=24000)
        self._frozen = None
        self._channel = "angle"
        self._window = 10.0
        self._cursor = None
        self.setMouseTracking(True)
        self.setMinimumHeight(160)
        # Coalesce serial bursts into at most one scheduled repaint per frame.
        self._frame = QTimer(self)
        self._frame.setInterval(32)
        self._frame.setSingleShot(True)
        self._frame.timeout.connect(self.update)

    def sizeHint(self):
        return QSize(600, 265)

    def append_sample(self, t_s: float, angle_deg: float, position_deg: float,
                      rpm: float, raw: int, valid: bool = True, chopper: str = ""):
        if not isfinite(t_s):
            return
        data = self._samples
        if data and t_s < data[-1].t:
            data.clear()  # Device reboot
        elif data and t_s == data[-1].t:
            data.pop()
        data.append(_Sample(t_s, angle_deg, position_deg, rpm, raw, valid, chopper))
        while len(data) > 1 and data[1].t < t_s - 60.0:
            data.popleft()
        if self._frozen is None and not self._frame.isActive():
            self._frame.start()

    def clear(self):
        self._samples.clear()
        if self._frozen is not None:
            self._frozen = ()
        self.update()

    def set_window(self, seconds: float):
        if not 2 <= seconds <= 60:
            raise ValueError("时间窗口须在 2 到 60 秒之间")
        self._window = float(seconds)
        self.update()

    def set_channel(self, channel: str):
        if channel not in _CHANNELS:
            raise ValueError(f"未知波形通道 {channel}")
        self._channel = channel
        self.update()

    def set_paused(self, paused: bool):
        if paused != (self._frozen is not None):
            self._frozen = tuple(self._samples) if paused else None
            self.update()

    def mouseMoveEvent(self, event):
        self._cursor = event.position()
        self.update()

    def leaveEvent(self, event):
        self._cursor = None
        self.update()

    def paintEvent(self, event):
        data = self._frozen if self._frozen is not None else tuple(self._samples)
        end = data[-1].t if data else 0.0
        start = end - self._window
        i = bisect_left(data, start, key=_TIME)
        visible = data[i:]
        index, unit, period = _CHANNELS[self._channel]
        with QPainter(self) as p:
            p.fillRect(self.rect(), Qt.GlobalColor.white)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = self.font()
            font.setPixelSize(12)
            p.setFont(font)
            ticks = _ticks(visible, index, period, self.height() - 42)
            labels = [f"{v:,.2f}".rstrip("0").rstrip(".") + unit for v in ticks]
            left = max(p.fontMetrics().horizontalAdvance(s) for s in labels) + 13
            show_modes = self._channel == "rpm" and any(s.chopper for s in visible)
            top = 32 if show_modes else 12
            box = QRectF(left, top, self.width() - left - 21, self.height() - top - 32)
            if box.width() <= 0:
                return
            sx = box.width() / self._window
            sy = box.height() / (ticks[-1] - ticks[0])

            def x(t):
                return box.left() + (t - start) * sx

            def y(value):
                return box.bottom() - (value - ticks[0]) * sy

            for value, label in zip(ticks, labels):
                yy = y(value)
                p.setPen(_GRID)
                p.drawLine(QPointF(box.left(), yy), QPointF(box.right(), yy))
                p.setPen(_TEXT)
                p.drawText(QRectF(0, yy - 10, left - 10, 20),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
            columns = {2: 4, 30: 6, 60: 6}.get(self._window, 5)
            if box.width() < columns * 48:
                columns = max(1, columns // 2)
            for j in range(columns + 1):
                xx = box.right() - j * box.width() / columns
                p.setPen(QPen(_GRID, 1, Qt.PenStyle.DashLine))
                p.drawLine(QPointF(xx, box.top()), QPointF(xx, box.bottom()))
                label = f"−{self._window * j / columns:g} s" if j else "0 s"
                p.setPen(_TEXT)
                p.drawText(QRectF(xx - 30, box.bottom() + 8, 60, 20), _CENTER, label)

            if not any(s.usable(index) for s in visible):
                msg = "暂无有效采样" if visible else "等待编码器数据"
                rect = QRectF(0, 0, 130, 32)
                rect.moveCenter(box.center())
                p.fillRect(rect, Qt.GlobalColor.white)
                p.setPen(_TEXT)
                p.drawText(rect, _CENTER, msg)
                return

            self._trace(p, data[max(0, i - 1):], index, period, box, x, y)
            if show_modes:
                self._mode_marks(p, visible, box, x)
            if self._cursor is not None and box.contains(self._cursor):
                target = start + (self._cursor.x() - box.left()) / sx
                j = bisect_left(visible, target, key=_TIME)
                s = min(visible[max(0, j - 1):j + 1], key=lambda item: abs(item.t - target))
                if abs(s.t - target) <= _MAX_GAP / 2:
                    self._tooltip(p, s, end, index, unit, box, x, y)

    @staticmethod
    def _mode_marks(p, samples, box, x):
        """Mark the first report after a change, with no inference across gaps."""
        p.save()
        prev = None
        last_edge = box.left() - 10
        last_label = box.left()
        for s in samples:
            changed = (prev and prev.chopper and s.chopper and prev.chopper != s.chopper
                       and s.t - prev.t <= _MAX_GAP)
            prev = s
            if not changed:
                continue
            xx = x(s.t)
            if xx - last_edge < 6:
                continue
            last_edge = xx
            color = QColor("#9F621B" if s.chopper == "SpreadCycle" else "#007F79")
            p.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(xx, box.top()), QPointF(xx, box.bottom()))
            width = p.fontMetrics().horizontalAdvance(s.chopper) + 14
            left = min(xx + 3, box.right() - width)
            if left >= last_label:
                rect = QRectF(left, box.top() - 26, width, 20)
                p.fillRect(rect, QColor("#FDF3E6" if s.chopper == "SpreadCycle" else "#E3F6F3"))
                p.setPen(color)
                p.drawText(rect, _CENTER, s.chopper)
                last_label = rect.right() + 4
        p.restore()

    @staticmethod
    def _trace(p, samples, index, period, box, x, y):
        line = QPainterPath()
        dots = QPolygonF()
        prev = None
        single = False
        distance = 0.0
        for s in samples:
            # Keep gaps at invalid samples, wrap boundaries and lost packets.
            valid = s.usable(index)
            connected = (prev and valid and s.t - prev.t <= _MAX_GAP and
                         (not period or abs(s[index] - prev[index]) <= period / 2))
            if single and not connected:
                dots.append(line.currentPosition())
            if valid:
                if connected:
                    line.lineTo(x(s.t), y(s[index]))
                    distance += abs(y(s[index]) - y(prev[index]))
                else:
                    line.moveTo(x(s.t), y(s[index]))
            prev = s if valid else None
            single = valid and not connected

        p.save()
        p.setClipRect(box.adjusted(0, -2, 2, 2))
        dense = len(samples) > 3 * box.width() or distance > 15 * box.height()
        if not dense:
            # Close each uninterrupted run separately so gaps stay white.
            fill = QPainterPath()
            for run in line.toSubpathPolygons():
                if len(run) > 1:
                    run.append(QPointF(run.last().x(), box.bottom()))
                    run.append(QPointF(run.first().x(), box.bottom()))
                    fill.addPolygon(run)
            gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
            gradient.setColorAt(0, QColor(0, 150, 140, 40))
            gradient.setColorAt(1, QColor(0, 150, 140, 4))
            p.fillPath(fill, gradient)
        # Qt's one-pixel rasterizer also handles thousands of steep edges.
        pen = QPen(_TEAL, 1 if dense else 2)
        pen.setCosmetic(dense)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawPath(line)
        if dots:
            p.drawPoints(dots)
        p.restore()
        if prev:
            point = QPointF(x(prev.t), y(prev[index]))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 127, 121, 35))
            p.drawEllipse(point, 8, 8)
            p.setBrush(_TEAL)
            p.setPen(QPen(Qt.GlobalColor.white, 1.5))
            p.drawEllipse(point, 4.5, 4.5)

    def _tooltip(self, p, s, end, index, unit, box, x, y):
        xx = x(s.t)
        p.setPen(QPen(QColor("#7FA9AA"), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(xx, box.top()), QPointF(xx, box.bottom()))
        text = "采样无效"
        if s.usable(index):
            point = QPointF(xx, y(s[index]))
            p.drawLine(QPointF(box.left(), point.y()), point)
            p.setPen(QPen(Qt.GlobalColor.white, 1.5))
            p.setBrush(_TEAL)
            p.drawEllipse(point, 4, 4)
            text = f"{s.raw:,}" if index == 4 else f"{s[index]:,.3f}{unit}"
        text = f"{s.t - end:.3f} s    {text}"
        if s.chopper:
            text += f"    {s.chopper}"
        w = p.fontMetrics().horizontalAdvance(text) + 24
        tx = xx + 12 if xx + 12 + w < self.width() else xx - 12 - w
        ty = box.top() + 6 if self._cursor.y() > box.center().y() else box.bottom() - 36
        rect = QRectF(max(0, tx), ty, w, 30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#18324A"))
        p.drawRoundedRect(rect, 6, 6)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(rect, _CENTER, text)
