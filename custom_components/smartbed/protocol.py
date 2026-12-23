"""Conservative parsing of status-only Smartbed NUS replies."""
from dataclasses import dataclass
from typing import Optional

REPORT_MASSAGE = 0x0B
REPORT_ALARM = 0x0C
STATUS_QUERIES = ((REPORT_MASSAGE, bytes((0, 0xB0))), (REPORT_ALARM, bytes((0, 0xC0))))


def matches_name(name):
    """Only suggest Smartbed advertisements; name is not hardware authentication."""
    return isinstance(name, str) and name.lower().startswith("smartbed")


@dataclass(frozen=True)
class Status:
    """Observed controller fields, not validated hardware capability."""
    massage_head_code: Optional[int] = None
    massage_foot_code: Optional[int] = None
    alarm_enabled: Optional[bool] = None
    alarm_time: Optional[str] = None


def parse_report(data):
    """Parse only expected complete 17-byte reports.

    Unknown field encodings are unknown, not zeros. Return (type, values) or None.
    No checksum validation is claimed: the existing protocol notes only establish
    frame size, marker, type and payload length.
    """
    if len(data) != 17 or data[0] != 0xA5 or data[2] != 14:
        return None
    if data[1] == REPORT_MASSAGE:
        known = (0, 1, 3, 6)
        return (REPORT_MASSAGE, {
            "massage_head_code": data[7] if data[7] in known else None,
            "massage_foot_code": data[8] if data[8] in known else None,
        })
    if data[1] == REPORT_ALARM:
        enabled = data[9]
        if enabled not in (0, 1):
            return None
        valid_time = data[6] < 24 and data[7] < 60
        return (REPORT_ALARM, {
            "alarm_enabled": bool(enabled),
            "alarm_time": f"{data[6]:02d}:{data[7]:02d}" if enabled == 1 and valid_time else None,
        })
    return None
