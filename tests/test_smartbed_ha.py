"""Offline synthetic tests; no HA installation, BLE or real household data."""
import asyncio
import json
from pathlib import Path
import unittest

from custom_components.smartbed.const import SERVICE_UUID, WRITE_UUID, NOTIFY_UUID
from custom_components.smartbed.protocol import (
    REPORT_ALARM, REPORT_MASSAGE, Status, matches_name, parse_report,
)
from custom_components.smartbed.transport import PollError, read_status


def report(kind, **fields):
    data = bytearray(17)
    data[0], data[1], data[2] = 0xA5, kind, 14
    for index, value in fields.items():
        data[int(index[1:])] = value
    return data


class ParserTest(unittest.TestCase):
    def test_name_match(self):
        self.assertTrue(matches_name("SmartBed-Synthetic"))
        self.assertFalse(matches_name("Unrelated"))
        self.assertFalse(matches_name(None))

    def test_strict_report(self):
        self.assertIsNone(parse_report(bytes(16)))
        self.assertIsNone(parse_report(report(0x99)))
        malformed = report(REPORT_MASSAGE)
        malformed[2] = 15
        self.assertIsNone(parse_report(malformed))
        self.assertIsNone(parse_report(report(REPORT_ALARM, i9=3)))

    def test_known_and_unknown_fields(self):
        kind, parsed = parse_report(report(REPORT_MASSAGE, i7=0, i8=9))
        self.assertEqual(kind, REPORT_MASSAGE)
        self.assertEqual(parsed, {"massage_head_code": 0, "massage_foot_code": None})
        self.assertEqual(parse_report(report(REPORT_ALARM, i6=7,i7=5,i9=1))[1],
                         {"alarm_enabled": True, "alarm_time": "07:05"})
        self.assertEqual(parse_report(report(REPORT_ALARM,i6=27,i9=1))[1]["alarm_time"], None)
        self.assertIsNone(parse_report(report(REPORT_ALARM,i9=0))[1]["alarm_time"])

    def test_manifest_and_translations(self):
        root = Path("custom_components/smartbed")
        manifest = json.loads((root / "manifest.json").read_text())
        self.assertEqual(manifest["domain"], "smartbed")
        self.assertTrue(manifest["config_flow"])
        self.assertTrue(all(m["connectable"] for m in manifest["bluetooth"]))
        for path in [root / "strings.json", *root.glob("translations/*.json")]:
            self.assertIn("confirm", json.loads(path.read_text())["config"]["step"])


class Characteristic:
    def __init__(self, properties):
        self.properties = properties


class FakeClient:
    def __init__(self, response_map, *, service=True, write_props=("write",)):
        self.response_map = response_map
        self.is_connected = True
        self.writes = []
        self.subscribed = False
        self.stopped = False
        self.disconnected = False
        self.has_service = service
        self.write = Characteristic(write_props)
        self.notify = Characteristic(("notify",))
        self.services = self

    def get_service(self, uuid):
        return self if self.has_service and uuid == SERVICE_UUID else None

    def get_characteristic(self, uuid):
        return self.write if uuid == WRITE_UUID else self.notify if uuid == NOTIFY_UUID else None

    async def start_notify(self, characteristic, callback):
        self.subscribed = True
        self.callback = callback

    async def write_gatt_char(self, characteristic, data, *, response):
        self.writes.append((bytes(data), response))
        payloads = self.response_map.get(bytes(data), ())
        for payload in payloads:
            self.callback(characteristic, payload)

    async def stop_notify(self, uuid):
        self.stopped = True

    async def disconnect(self):
        self.disconnected = True
        self.is_connected = False


class TransportTest(unittest.IsolatedAsyncioTestCase):
    async def test_only_allowlisted_status_queries(self):
        client = FakeClient({
            b"\x00\xb0": [report(REPORT_MASSAGE, i7=1, i8=3)],
            b"\x00\xc0": [report(REPORT_ALARM, i9=1, i6=7, i7=20)],
        })
        value = await read_status(client, query_timeout=0.02)
        self.assertEqual(value, Status(1, 3, True, "07:20"))
        self.assertEqual(client.writes, [(b"\x00\xb0", True),(b"\x00\xc0", True)])
        self.assertTrue(client.stopped and client.disconnected)

    async def test_partial_poll_is_not_previous_data(self):
        client = FakeClient({b"\x00\xc0": [report(REPORT_ALARM, i9=0)]},
                            write_props=("write-without-response",))
        value = await read_status(client, query_timeout=0.01)
        self.assertEqual(value, Status(alarm_enabled=False))
        self.assertTrue(all(not response for _, response in client.writes))
        self.assertTrue(client.disconnected)

    async def test_invalid_or_missing_frames_fail_and_disconnect(self):
        client = FakeClient({b"\x00\xb0": [bytes(17), report(REPORT_ALARM, i9=1)]})
        with self.assertRaises(PollError):
            await read_status(client, query_timeout=0.01)
        self.assertTrue(client.stopped and client.disconnected)

    async def test_service_mismatch_does_not_write(self):
        client = FakeClient({}, service=False)
        with self.assertRaises(PollError):
            await read_status(client, query_timeout=0.01)
        self.assertEqual(client.writes, [])
        self.assertTrue(client.disconnected)

    async def test_cancellation_releases_connection(self):
        client = FakeClient({})
        task = asyncio.create_task(read_status(client, query_timeout=5))
        await asyncio.sleep(0.02)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(client.stopped and client.disconnected)


if __name__ == "__main__":
    unittest.main()
