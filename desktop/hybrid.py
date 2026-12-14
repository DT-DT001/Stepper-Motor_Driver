"""Translate a requested rising transition into TMC2209 protocol-v1 fields."""
from math import isqrt
from typing import NamedTuple


HYBRID = 2  # UI only. Never sent as the spreadcycle bit.
DEFAULT_SWITCH_RPM = 150.0
TSTEP_MAX = (1 << 20) - 1
STEALTH_BIT = 1 << 30
STANDSTILL_BIT = 1 << 31


class SwitchPoints(NamedTuple):
    up: float
    down: float


def tstep_scale(full_steps):
    # Rev 1.09, section 5.2. TSTEP always refers to a 1/256 microstep.
    return 60 * 12_000_000 / (256 * full_steps)


def switch_points(full_steps, threshold):
    """Estimated motor rpm for rising and falling speeds, including hysteresis."""
    if not 3 <= threshold <= TSTEP_MAX:
        raise ValueError("混动模式需要有效的 TPWMTHRS，最小值为 3")
    k = tstep_scale(full_steps)
    return SwitchPoints(k / (threshold * 15 / 16 - 1), k / threshold)


def threshold_for(full_steps, rpm):
    if type(rpm) not in (int, float) or not .01 <= rpm <= 3000:
        raise ValueError("加速切换转速应在 0.01 至 3000 rpm 之间")
    threshold = round((tstep_scale(full_steps) / rpm + 1) * 16 / 15)
    if threshold > TSTEP_MAX:
        raise ValueError("切换转速过低，超出 TPWMTHRS 范围，请提高转速")
    if threshold < 3:
        raise ValueError("切换转速过高，请降低转速")
    return threshold


def peak_rpm(spr, move):
    """Highest scheduled STEP rate for this move, matching motion.c's integer ramp."""
    target = move["rpm100"] / 100
    if not move["pulses"] or not move["accel"]:
        return target
    accel = (move["accel"] * spr + 59) // 60
    halfway = (move["pulses"] + 1) // 2
    return min(target, isqrt(2 * accel * halfway) * 60 / spr)


def chopper_name(sample):
    """Use the physical chopper reported in DRV_STATUS, not the target rpm."""
    if not sample.ready or sample.fault:
        return ""
    return "StealthChop" if sample.drv_status & STEALTH_BIT else "SpreadCycle"
