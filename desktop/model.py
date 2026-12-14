"""Shared field order for UI, presets and protocol v1."""
from binascii import crc_hqx
from math import sqrt
from typing import NamedTuple

CPR = 1 << 21
STATES = ["已停止", "驱动预热", "运行中", "保持中"]
FAULTS = ["正常", "驱动通信异常", "驱动器故障", "编码器失去跟踪", "DIAG 触发", "心跳超时", "脉冲定时器异常"]
ERRORS = {
    "UART": "驱动器无有效应答，检查电源、地址和 PDN 接线",
    "DRIVER": "驱动异常，请检查 ENN、供电、温度和电机接线",
    "ENCODER": "编码器无效或失去跟踪，恢复后请重新置零",
    "DIAG": "DIAG 为高电平，已禁止启动",
    "RANGE": "参数超出固件限制",
    "TMC_RANGE": "驱动器参数组合不符合限制，请检查电流、斩波和 CoolStep",
    "RATE": "脉冲频率须在 0.1 Hz 至 30 kHz 之间",
    "BUSY": "设备正在使用，请先停止或断开其他连接",
    "SESSION": "连接已过期，请重新连接",
    "VERSION": "固件协议版本不匹配",
    "NOT_READY": "请先应用驱动参数",
    "DUPLICATE": "设备拒绝重复指令",
}

class Field(NamedTuple):
    label: str
    value: int
    low: int = 0
    high: int = 1
    choices: tuple = ()


# The key order is the SET packet order. Field order on screen is independent.
FIELDS = {
    "address": Field("UART 地址", 0, 0, 3),
    "swap_uart": Field("PDN 接线", 0, 0, 1, ("TX 11 · RX 12", "TX 12 · RX 11")),
    "rsense_mohm": Field("采样电阻 / mΩ", 110, 50, 500),
    "run_ma": Field("运行电流 / mA RMS", 400, 50, 2000),
    "hold_pct": Field("保持电流 / %", 50, 0, 100),
    "hold_delay": Field("电流衰减 IHOLDDELAY", 8, 0, 15),
    "powerdown": Field("待机延时 TPOWERDOWN", 20, 2, 255),
    "microsteps": Field("细分", 16, 1, 256, tuple(1 << i for i in range(9))),
    "interpolate": Field("256 细分插值", 1),
    "spreadcycle": Field("斩波模式", 1, 0, 1, ("StealthChop", "SpreadCycle")),
    "pwm_thrs": Field("模式切换 TPWMTHRS", 0, 0, 1048575),
    "cool_thrs": Field("负载阈值 TCOOLTHRS", 0, 0, 1048575),
    "sg_thrs": Field("堵转灵敏度 SGTHRS", 0, 0, 255),
    "multistep_filt": Field("STEP 脉冲滤波", 1),
    "index_otpw": Field("INDEX 功能", 0, 0, 1, ("索引脉冲", "过温预警")),
    "toff": Field("关断时间 TOFF", 3, 1, 15),
    "tbl": Field("消隐时间 TBL", 2, 0, 3),
    "hstrt": Field("滞环起始 HSTRT", 5, 0, 7),
    "hend": Field("滞环终止 HEND", 0, 0, 15),
    "pwm_ofs": Field("PWM_OFS", 36, 1, 255),
    "pwm_grad": Field("PWM_GRAD", 14, 0, 255),
    "pwm_freq": Field("PWM_FREQ", 1, 0, 3),
    "pwm_autograd": Field("自动调节 PWM 梯度", 1),
    "pwm_reg": Field("PWM_REG", 8, 1, 15),
    "pwm_lim": Field("PWM_LIM", 12, 0, 15),
    "freewheel": Field("零保持电流模式", 0, 0, 3, ("正常", "自由滑行", "下桥制动", "上桥制动")),
    "semin": Field("启用阈值 SEMIN", 0, 0, 15),
    "semax": Field("上限 SEMAX", 0, 0, 15),
    "seup": Field("增流步长 SEUP", 0, 0, 3),
    "sedn": Field("减流速度 SEDN", 0, 0, 3),
    "seimin": Field("最小电流 SEIMIN", 0, 0, 1, ("1 / 2", "1 / 4")),
    "full_steps": Field("每圈整步数", 200, 1, 1000),
    "reverse_dir": Field("反转 DIR 逻辑", 1),
    "need_sensor": Field("编码器失联停机", 1),
    "diag_stop": Field("DIAG 高电平停机", 1),
    "report_hz": Field("上报频率 / Hz", 50, 5, 100),
}
DEFAULTS = {k: v.value for k, v in FIELDS.items()}
MOVE = {"rpm100": 300, "direction": 1, "pulses": 160, "accel": 15, "hold": 0}


def current_ma(cfg):
    """Calculate the same nominal RMS value and current scale as the firmware."""
    scale = 32 * sqrt(2) * (cfg["rsense_mohm"] + 20) / 1000
    req = cfg["run_ma"] * scale
    if not 180 <= req <= 32 * 325:
        raise ValueError("电流超出采样电阻可设范围")
    a, b = min(32, int(req / 180)), int(req / 325)
    minimum = (21 if cfg["seimin"] else 11) if cfg["semin"] else (1 if cfg["spreadcycle"] else 9)
    if b < minimum:
        b = 0
    n, v = (a, 180) if a * 180 >= b * 325 else (b, 325)
    if not cfg["spreadcycle"] and n < 9:
        raise ValueError("StealthChop 需要 IRUN ≥ 8，请核对电流或使用 SpreadCycle")
    if cfg["semin"] and n < (21 if cfg["seimin"] else 11):
        raise ValueError("CoolStep 的最小电流设置与 IRUN 不匹配")
    return int(n * v / scale + 0.5)


def validate_config(c):
    if c.keys() != FIELDS.keys():
        raise ValueError("驱动配置字段与协议不匹配")
    for key, f in FIELDS.items():
        if type(c[key]) is not int or not f.low <= c[key] <= f.high:
            raise ValueError(f"{f.label} 超出范围 {f.low} – {f.high}")
    if c["microsteps"] not in FIELDS["microsteps"].choices:
        raise ValueError("细分必须为 2 的整数次幂")
    if c["toff"] == 1 and c["tbl"] < 2:
        raise ValueError("TOFF 为 1 时 TBL 至少为 2")
    if c["hend"] + c["hstrt"] > 18:
        raise ValueError("HEND 与 HSTRT 原始码之和不能超过 18")
    if c["freewheel"] and (c["hold_pct"] or c["spreadcycle"]):
        raise ValueError("滑行或制动需选择 StealthChop 且保持电流设为 0%")
    if c["semin"] and (c["spreadcycle"] or c["cool_thrs"] <= c["pwm_thrs"]):
        raise ValueError("CoolStep 需 StealthChop 且 TCOOLTHRS > TPWMTHRS")
    current_ma(c)


def validate_move(c, m):
    if (m.keys() != MOVE.keys() or any(type(v) is not int for v in m.values())
            or m["direction"] not in (-1, 1) or m["hold"] not in (0, 1)
            or not 0 <= m["pulses"] <= 2147483647 or not 0 <= m["accel"] <= 6000
            or not 1 <= m["rpm100"] <= 300000):
        raise ValueError("运动参数格式或范围有误")
    mhz = (m["rpm100"] * c["full_steps"] * c["microsteps"] + 3) // 6
    if not 100 <= mhz <= 30000000:
        raise ValueError(ERRORS["RATE"])


class Sample(NamedTuple):
    us: int
    state: int
    fault: int
    ready: int
    emitted: int
    goal: int
    rate_mhz: int
    diag: int
    index: int
    raw: int
    counts: int
    rpm1000: int
    valid: int
    tracking: int
    status: int
    crc_errors: int
    errors: int
    drv_status: int
    gstat: int
    tstep: int
    sg: int
    mscnt: int
    actual_ma: int
    ifcnt: int

    @property
    def degrees(self):
        return self.raw * 360 / CPR

    @property
    def position(self):
        return self.counts * 360 / CPR if self.tracking else float("nan")


def frame(*parts):
    payload = ",".join(map(str, parts)).encode("ascii")
    return b"@" + payload + b"*%04X\n" % crc_hqx(payload, 0xffff)


def decode(line):
    """Skip boot chatter and resynchronize at the last @ in a line."""
    try:
        _, start, data = line.rstrip(b"\r\n").rpartition(b"@")
        body, mark, check = data.rpartition(b"*")
        if not start or not mark or len(check) != 4 or crc_hqx(body, 0xffff) != int(check, 16):
            return
        parts = body.decode("ascii").split(",")
        if parts[0] == "T" and len(parts) == 25:
            s = Sample(*map(int, parts[1:]))
            if (0 <= s.state < len(STATES) and 0 <= s.fault < len(FAULTS) and
                    0 <= s.raw < CPR and min(s.us, s.emitted, s.goal, s.rate_mhz, s.index,
                                          s.crc_errors, s.errors) >= 0 and
                    all(v in (0, 1) for v in (s.ready, s.valid, s.tracking, s.diag))):
                return s
        if parts[0] == "A" and len(parts) == 4 and parts[2] in ("OK", "ERR"):
            return int(parts[1]), parts[2] == "OK", parts[3]
        if parts[0] == "D" and len(parts) == 5:
            return {"spi": parts[1], "reg": parts[2], "size": int(parts[3]), "bus": parts[4]}
    except (UnicodeError, ValueError):
        return
