"""Visual components for the pump console."""
from math import cos, sin, radians

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout,
    QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

STYLE = """
* {font-family:"Microsoft YaHei UI";font-size:13px;color:#20384D;}
QMainWindow, QWidget#base {background:#F0F5F7;}
QFrame#card, QFrame#header {background:#fff;border:1px solid #DCE6EB;border-radius:14px;}
QFrame#header {border:none;border-radius:0;border-bottom:1px solid #DCE6EB;}
QLabel {background:transparent;}
QLabel#brand {font-size:19px;font-weight:700;color:#133348;}
QLabel#title {font-size:16px;font-weight:700;color:#163447;}
QLabel#group {font-size:13px;font-weight:700;color:#007F79;padding-top:3px;}
QLabel#dim, QCheckBox {font-size:12px;color:#60778C;}
QLabel#number {font-family:"Segoe UI";font-size:28px;font-weight:600;color:#14354B;}
QLabel#hint {background:#EDF8F6;color:#13786F;border-radius:8px;padding:9px;font-size:12px;}
QLabel#pill {font-size:12px;font-weight:600;border-radius:12px;padding:4px 12px;}
QPushButton {background:#fff;color:#234459;border:1px solid #CEDCE3;border-radius:7px;
    font-weight:500;min-height:22px;padding:5px 12px;}
QPushButton:hover {background:#EEF7F7;color:#006F6C;border-color:#8DBFBB;}
QPushButton:pressed {background:#D7EBEB;}
QPushButton#primary, QPushButton#start {background:#007F79;color:white;border-color:#007F79;font-weight:600;}
QPushButton#primary:hover, QPushButton#start:hover {background:#006B65;}
QPushButton#stop {background:#FFF0EE;color:#BA3831;border-color:#F3C5C0;}
QPushButton#stop:hover {background:#FFDBD7;border-color:#D48079;}
QPushButton#start, QPushButton#stop {font-weight:700;font-size:15px;min-height:30px;}
QPushButton#compact {padding:3px 9px;font-size:12px;}
QPushButton#segment {background:#EEF3F6;color:#547084;border:0;padding:6px;}
QPushButton#segment:checked {background:#D7EFEB;color:#006F6B;font-weight:700;}
QPushButton:disabled, QPushButton#start:disabled, QPushButton#primary:disabled,
QPushButton#stop:disabled {background:#F0F4F6;border-color:#E5ECEF;color:#91A5B4;}
QComboBox, QAbstractSpinBox {background:#F9FBFC;border:1px solid #D5E1E7;
    border-radius:7px;min-height:24px;padding:3px 7px;selection-background-color:#007F79;}
QComboBox:focus, QAbstractSpinBox:focus {border-color:#007F79;background:#fff;}
QComboBox::drop-down {width:22px;border:none;background:transparent;}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    width:18px;border:none;background:transparent;}
QComboBox:disabled, QAbstractSpinBox:disabled {color:#748897;background:#F4F7F9;}
QComboBox QAbstractItemView {background:white;selection-background-color:#D7EFEB;selection-color:#006F6B;}
QScrollArea, QWidget#form {border:none;background:white;}
QScrollBar:vertical {background:#F5F8F9;width:7px;border-radius:3px;margin:0;}
QScrollBar::handle:vertical {background:#C7D6DC;min-height:24px;border-radius:3px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QFrame#separator {background:#E1EAEF;max-height:1px;}
QProgressBar {border:none;background:#E7F0F2;border-radius:3px;min-height:6px;max-height:6px;}
QProgressBar::chunk {background:#18A197;border-radius:3px;}
QToolTip {background:#17384A;color:white;border:none;padding:5px;}
"""


def logo():
    image = QPixmap(128, 128)
    image.fill(Qt.GlobalColor.transparent)
    with QPainter(image) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#007F79"))
        p.drawRoundedRect(QRectF(0, 0, 128, 128), 33, 33)
        p.setPen(QPen(QColor("#BEF0DC"), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(QRectF(21, 21, 86, 86), -35 * 16, 255 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("white"))
        for a in (-90, 30, 150):
            p.drawEllipse(QPointF(64 + 21 * cos(radians(a)), 64 + 21 * sin(radians(a))), 13, 13)
    return QIcon(image)


def label(text="", name=""):
    w = QLabel(text)
    w.setObjectName(name)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def pill(w, text, kind="idle"):
    bg, fg = {
        "idle": ("#EEF3F6", "#667E91"), "good": ("#DBF3EF", "#00786F"),
        "warn": ("#FFF1DC", "#965B13"), "bad": ("#FFEBE8", "#B83530")
    }[kind]
    if w.text() != text or w.property("tone") != kind:
        w.setProperty("tone", kind)
        w.setText(text)
        w.setStyleSheet(f"background:{bg};color:{fg};border-radius:9px;")


def button(text, slot, name=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.clicked.connect(slot)
    return b


def row(*items, gap=8):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    for item in items:
        if item is None:
            layout.addStretch()
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def card(margin=18, gap=12, name="card"):
    box = QFrame()
    box.setObjectName(name)
    layout = QVBoxLayout(box)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return box, layout


def line():
    w = QFrame()
    w.setObjectName("separator")
    w.setFixedHeight(1)
    return w


class _NoWheel:
    def wheelEvent(self, event):
        event.ignore()


class Combo(_NoWheel, QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor("#6B859A"), 1.5))
            p.translate(self.width() - 14, self.height() // 2)
            p.drawLine(-4, -2, 0, 2)
            p.drawLine(0, 2, 4, -2)


class _SpinButtons(_NoWheel):
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setPen(QPen(QColor("#6B859A"), 1))
            p.translate(self.width() - 11, self.height() // 2)
            p.drawLine(-3, -6, 3, -6)
            p.drawLine(0, -9, 0, -3)
            p.drawLine(-3, 6, 3, 6)


class Spin(_SpinButtons, QSpinBox):
    pass


class Real(_SpinButtons, QDoubleSpinBox):
    pass


def spin(low, high, value, decimals=0):
    w = Real() if decimals else Spin()
    if decimals:
        w.setDecimals(decimals)
    w.setRange(low, high)
    w.setValue(value)
    w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
    w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w.setKeyboardTracking(False)
    return w


class Dial(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(QSize(86, 86))
        self.angle = None

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(43, 43)
            box = QRectF(-34, -34, 68, 68)
            p.setPen(QPen(QColor("#E1ECEF"), 5))
            p.drawEllipse(box)
            if self.angle is not None:
                p.setPen(QPen(QColor("#00A697"), 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawArc(box, 90 * 16, -round(self.angle * 16))
            p.setPen(QPen(QColor("#9EB8C0"), 1.3))
            for _ in range(12):
                p.drawLine(0, -24, 0, -28)
                p.rotate(30)
            if self.angle is not None:
                p.rotate(self.angle)
                p.setPen(QPen(QColor("#007F79"), 3.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(0, 0, 0, -20)
                p.setBrush(QColor("white"))
                p.drawEllipse(QPointF(), 4, 4)
