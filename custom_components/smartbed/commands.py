"""A closed command catalogue derived from original app, with no raw writes."""
from datetime import datetime

MOTION = {
    "head_up": 1, "head_down": 2, "foot_up": 4, "foot_down": 8,
    "both_up": 5, "both_down": 10, "flat": 0x08000000,
    "zero_gravity": 0x1000, "anti_snore": 0x8000,
    "memory_1": 0x10000, "memory_2": 0x40000,
}
PRESETS = {"flat", "zero_gravity", "anti_snore", "memory_1", "memory_2"}
WAKE = {"massage": 8, "flat": 9, "zero_gravity": 1, "anti_snore": 4, "memory_1": 5, "memory_2": 6}
MASSAGE = {"massage_toggle": 0x100, **{f"massage_all_{i+1}": 0x80000 << i for i in range(3)}}
MASSAGE_VALUES = {
    **{f"massage_timer_{minutes}": (1, level) for level, minutes in enumerate((10, 20, 30), 1)},
    **{f"massage_{side}_{level}": (group, level) for side, group in (("head", 2), ("foot", 3)) for level in range(1, 4)},
    **{f"massage_wave_{level}": (4, level) for level in range(1, 5)},
}
MASSAGE_KEYS = frozenset(MASSAGE) | frozenset(MASSAGE_VALUES)
STOP = b"\x05\x02\x00\x00\x00\x00\x00"
ALARM_OFF = bytes((7, 5, 0, 0, 0, 0, 0, 0, 0))


def movement(mask):
    return b"\x05\x02" + mask.to_bytes(4, "big") + b"\x00"


def sync_clock(value):
    if not isinstance(value, datetime) or not 2000 <= value.year <= 2255:
        raise ValueError("Bad clock")
    return bytes((7, 4, value.year - 2000, value.month, value.day,
                  value.isoweekday() % 7, value.hour, value.minute, value.second))


def alarm_frame(hour, minute, days, wake):
    # All documented encodings retained for protocol testing; the HA guard rejects
    # any posture wake setting. No raw command endpoint exposes this encoder.
    if (
        any(type(x) is not int for x in (hour, minute, days))
        or not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= days <= 127)
        or wake not in WAKE
    ):
        raise ValueError("Invalid alarm")
    return bytes((7, 5, (days | 128) if days else 0, WAKE[wake], hour, minute, 0, 1, 0))


def encode_command(name):
    if name == "stop":
        return STOP
    if name in MOTION:
        return movement(MOTION[name])
    if name in MASSAGE:
        return movement(MASSAGE[name])
    if name in MASSAGE_VALUES:
        group, level = MASSAGE_VALUES[name]
        return bytes((3, 3, group, level, 0))
    if name == "alarm_off":
        return ALARM_OFF
    raise ValueError("Unknown command")
